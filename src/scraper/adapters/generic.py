"""Universal wallpaper adapter — works on ANY wallpaper website."""
import asyncio
import random
import re
from urllib.parse import urljoin, urlparse

from bs4 import BeautifulSoup

from src.scraper.adapters.base import BaseAdapter, ScrapedImage
from src.scraper.browser import BrowserManager
from src.scraper.discovery import (
    discover_images,
    find_pagination_links,
    ImageCandidate,
    is_image_url,
    should_reject,
)
from src.metadata.extractor import extract_artist_info, extract_upload_date, extract_existing_tags
from src.utils.logging import logger
from src.utils.rate_limiter import RateLimiter


# Minimum score to consider a candidate
MIN_SCORE_THRESHOLD = 5.0

# Patterns in URLs that indicate a detail/single-image page
DETAIL_PAGE_PATTERNS = [
    r"/wallpaper/", r"/photo/", r"/image/", r"/view/",
    r"/w/\w+", r"/id/\d+", r"/p/\w+",
    r"/download/", r"/full/",
]

# Patterns for download buttons/links
DOWNLOAD_LINK_PATTERNS = [
    r"download", r"full[_\s-]?size", r"original",
    r"high[_\s-]?res", r"full[_\s-]?resolution",
]


class GenericAdapter(BaseAdapter):
    """Universal adapter that works on any wallpaper website.

    Strategy:
    1. Load page with Playwright
    2. Scroll to trigger lazy loading
    3. Discover all image candidates
    4. Score and filter candidates
    5. For each candidate, try to find full-res version
    6. Follow pagination links
    """

    def __init__(self, browser: BrowserManager, rate_limiter: RateLimiter | None = None):
        self.browser = browser
        self.rate_limiter = rate_limiter or RateLimiter(delay_seconds=2.0)
        self._visited_urls: set[str] = set()

    async def discover(self, url: str, max_pages: int = 50) -> list[ScrapedImage]:
        """Discover wallpaper images starting from the given URL."""
        all_images: list[ScrapedImage] = []
        urls_to_visit = [url]
        pages_visited = 0

        while urls_to_visit and pages_visited < max_pages:
            current_url = urls_to_visit.pop(0)

            if current_url in self._visited_urls:
                continue

            self._visited_urls.add(current_url)
            pages_visited += 1

            logger.info(f"Scraping page {pages_visited}/{max_pages}: {current_url}")

            try:
                await self.rate_limiter.acquire()
                page_images, next_urls = await self._scrape_page(current_url)
                all_images.extend(page_images)

                # Add pagination URLs
                for next_url in next_urls:
                    if next_url not in self._visited_urls:
                        urls_to_visit.append(next_url)

                logger.info(
                    f"Found {len(page_images)} images on page {pages_visited} "
                    f"(total: {len(all_images)})"
                )
            except Exception as e:
                logger.warning(f"Error scraping {current_url}: {e}")
                continue

        logger.info(f"Discovery complete: {len(all_images)} images from {pages_visited} pages")
        return all_images

    async def _scrape_page(self, url: str) -> tuple[list[ScrapedImage], list[str]]:
        """Scrape a single page for images and pagination links."""
        page = await self.browser.load_page(url)
        try:
            # Scroll to trigger lazy loading
            await self._progressive_scroll(page)

            # Get page content
            html = await page.content()
            soup = BeautifulSoup(html, "lxml")

            # Discover image candidates
            candidates = discover_images(html, url)

            # Extract page-level metadata
            artist_name, artist_link = extract_artist_info(soup)
            upload_date = extract_upload_date(soup)
            existing_tags = extract_existing_tags(soup)

            # Determine if this is a listing page or detail page
            is_detail = self._is_detail_page(url, soup)

            images: list[ScrapedImage] = []

            if is_detail:
                # On a detail page, find the best image(s)
                best_candidates = [c for c in candidates if c.score >= MIN_SCORE_THRESHOLD][:5]
                for candidate in best_candidates:
                    full_url = await self._try_find_full_res(page, candidate, url)
                    images.append(ScrapedImage(
                        url=full_url,
                        page_url=url,
                        artist_name=artist_name,
                        artist_link=artist_link,
                        upload_date=upload_date,
                        existing_tags=existing_tags,
                    ))
            else:
                # On a listing page, find detail page links or direct images
                detail_links = self._find_detail_links(soup, url)

                if detail_links:
                    # Visit each detail page to get full-res images
                    for detail_url in detail_links[:20]:  # Limit per page
                        if detail_url not in self._visited_urls:
                            try:
                                await self.rate_limiter.acquire()
                                detail_images, _ = await self._scrape_page(detail_url)
                                images.extend(detail_images)
                                self._visited_urls.add(detail_url)
                            except Exception as e:
                                logger.warning(f"Error on detail page {detail_url}: {e}")
                else:
                    # Direct image links on listing page
                    good_candidates = [c for c in candidates if c.score >= MIN_SCORE_THRESHOLD]
                    for candidate in good_candidates[:30]:
                        images.append(ScrapedImage(
                            url=candidate.url,
                            page_url=url,
                            artist_name=artist_name,
                            artist_link=artist_link,
                            upload_date=upload_date,
                            existing_tags=existing_tags,
                        ))

            # Find pagination
            pagination = find_pagination_links(html, url)

            return images, pagination

        finally:
            await page.close()

    async def _progressive_scroll(self, page) -> None:
        """Scroll the page progressively to trigger lazy loading."""
        try:
            for i in range(5):
                await page.evaluate(f"window.scrollTo(0, document.body.scrollHeight * {(i + 1) / 5})")
                await asyncio.sleep(0.5 + random.random() * 0.5)

            # Scroll back to top
            await page.evaluate("window.scrollTo(0, 0)")
            await asyncio.sleep(0.3)
        except Exception:
            pass  # Non-critical

    def _is_detail_page(self, url: str, soup: BeautifulSoup) -> bool:
        """Detect if we're on a single-image detail page vs a listing."""
        url_lower = url.lower()

        # Check URL patterns
        for pattern in DETAIL_PAGE_PATTERNS:
            if re.search(pattern, url_lower):
                return True

        # Check for download buttons
        for pattern in DOWNLOAD_LINK_PATTERNS:
            if soup.find("a", string=re.compile(pattern, re.I)):
                return True
            if soup.find("button", string=re.compile(pattern, re.I)):
                return True

        # Heuristic: if there's exactly 1 large image, it's a detail page
        main_images = soup.find_all("img")
        large_images = []
        for img in main_images:
            w = _safe_int(img.get("width", "0"))
            h = _safe_int(img.get("height", "0"))
            if w > 500 or h > 500:
                large_images.append(img)

        if len(large_images) == 1:
            return True

        return False

    def _find_detail_links(self, soup: BeautifulSoup, page_url: str) -> list[str]:
        """Find links to individual wallpaper detail pages."""
        links = []
        seen = set()

        # Links wrapping images (common gallery pattern)
        for a in soup.find_all("a", href=True):
            href = a.get("href", "")
            if not href or href.startswith("#") or href.startswith("javascript:"):
                continue

            full_url = urljoin(page_url, href)

            # Skip if same page or already seen
            if full_url in seen or full_url == page_url:
                continue

            # Check if this link wraps an image or looks like a detail page
            has_img = a.find("img") is not None
            url_lower = full_url.lower()
            looks_like_detail = any(
                re.search(p, url_lower) for p in DETAIL_PAGE_PATTERNS
            )

            if has_img or looks_like_detail:
                # Make sure it's on the same domain
                page_domain = urlparse(page_url).netloc
                link_domain = urlparse(full_url).netloc
                if page_domain == link_domain:
                    links.append(full_url)
                    seen.add(full_url)

        return links

    async def _try_find_full_res(self, page, candidate: ImageCandidate, page_url: str) -> str:
        """Try to find a full-resolution version of the image."""
        # Check if there's a download link nearby
        try:
            html = await page.content()
            soup = BeautifulSoup(html, "lxml")

            # Look for download links
            for a in soup.find_all("a", href=True):
                text = (a.get_text(strip=True) + " " + (a.get("title", ""))).lower()
                href = a.get("href", "")

                for pattern in DOWNLOAD_LINK_PATTERNS:
                    if re.search(pattern, text) and href:
                        full_url = urljoin(page_url, href)
                        if is_image_url(full_url) and not should_reject(full_url):
                            return full_url
        except Exception:
            pass

        return candidate.url

    async def get_full_res_url(self, page_url: str, thumbnail_url: str) -> str:
        """Visit page to find full-res download URL."""
        try:
            page = await self.browser.load_page(page_url)
            try:
                html = await page.content()
                soup = BeautifulSoup(html, "lxml")

                # Look for download links
                for a in soup.find_all("a", href=True):
                    text = (a.get_text(strip=True) + " " + (a.get("title", ""))).lower()
                    href = a.get("href", "")
                    for pattern in DOWNLOAD_LINK_PATTERNS:
                        if re.search(pattern, text) and href:
                            full_url = urljoin(page_url, href)
                            if is_image_url(full_url):
                                return full_url
            finally:
                await page.close()
        except Exception as e:
            logger.warning(f"Could not find full-res URL: {e}")

        return thumbnail_url


def _safe_int(val: str) -> int:
    """Safely parse an int from attribute value."""
    try:
        return int(re.sub(r"[^\d]", "", str(val)))
    except (ValueError, TypeError):
        return 0
