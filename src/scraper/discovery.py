"""Image link detection and scoring for wallpaper discovery."""
import re
from urllib.parse import urljoin, urlparse
from dataclasses import dataclass, field
from bs4 import BeautifulSoup, Tag
from src.utils.logging import logger


@dataclass
class ImageCandidate:
    """A potential wallpaper image found on a page."""
    url: str
    score: float = 0.0
    width: int = 0
    height: int = 0
    alt: str = ""
    source_tag: str = ""
    context: str = ""

    def __hash__(self):
        return hash(self.url)

    def __eq__(self, other):
        return isinstance(other, ImageCandidate) and self.url == other.url


# Patterns that indicate high-res images
HIGH_RES_PATTERNS = [
    r"original", r"full[_-]?size", r"download", r"large",
    r"[_-]4k", r"[_-]uhd", r"[_-]hd", r"2160", r"1440",
    r"1920x1080", r"2560x1440", r"3840x2160",
    r"wallpaper", r"wall[_-]?paper",
    r"/w/", r"/full/", r"/raw/",
]

# Patterns that indicate non-wallpaper images (icons, logos, etc.)
REJECT_PATTERNS = [
    r"logo", r"icon", r"favicon", r"avatar", r"thumb(?:nail)?s?/",
    r"sprite", r"placeholder", r"loading", r"spinner",
    r"ad[_-]?banner", r"tracking", r"pixel",
    r"badge", r"button", r"arrow", r"close",
    r"emoji", r"smiley", r"flag",
    r"\.gif$", r"\.svg$",
    r"1x1", r"spacer", r"blank",
    r"data:image",
    r"captcha",
    r"recaptcha",
    r"google\.com/ads",
    r"facebook\.com",
    r"twitter\.com/.*\.png",
]

# Image extensions we care about
IMAGE_EXTENSIONS = {".jpg", ".jpeg", ".png", ".webp", ".bmp", ".tiff"}


def is_image_url(url: str) -> bool:
    """Check if a URL points to an image file."""
    parsed = urlparse(url.lower().split("?")[0])
    path = parsed.path
    return any(path.endswith(ext) for ext in IMAGE_EXTENSIONS)


def should_reject(url: str) -> bool:
    """Check if URL matches rejection patterns."""
    url_lower = url.lower()
    return any(re.search(pattern, url_lower) for pattern in REJECT_PATTERNS)


def score_candidate(candidate: ImageCandidate, page_url: str) -> float:
    """Score an image candidate — higher = more likely a wallpaper."""
    score = 0.0
    url_lower = candidate.url.lower()

    # Dimension bonus
    if candidate.width > 0 and candidate.height > 0:
        pixels = candidate.width * candidate.height
        if pixels >= 3840 * 2160:
            score += 50  # 4K+
        elif pixels >= 2560 * 1440:
            score += 40  # 1440p
        elif pixels >= 1920 * 1080:
            score += 30  # 1080p
        elif pixels >= 1280 * 720:
            score += 15  # 720p
        else:
            score -= 10  # Too small

    # High-res URL pattern bonus
    for pattern in HIGH_RES_PATTERNS:
        if re.search(pattern, url_lower):
            score += 10
            break

    # Extension bonus
    if any(url_lower.endswith(ext) for ext in (".jpg", ".jpeg", ".png")):
        score += 5
    if url_lower.endswith(".webp"):
        score += 3

    # Same domain bonus (more likely to be content, not CDN ad)
    page_domain = urlparse(page_url).netloc
    img_domain = urlparse(candidate.url).netloc
    if page_domain and img_domain:
        if page_domain == img_domain or img_domain.endswith("." + page_domain):
            score += 5

    # Alt text with wallpaper-related words
    alt_lower = candidate.alt.lower()
    for word in ["wallpaper", "background", "desktop", "hd", "4k", "landscape", "nature"]:
        if word in alt_lower:
            score += 3

    # Penalize tiny dimensions from attributes
    if 0 < candidate.width < 200 or 0 < candidate.height < 200:
        score -= 30

    return score


def discover_images(html: str, page_url: str) -> list[ImageCandidate]:
    """Find all potential wallpaper images on a page.

    Returns candidates sorted by score (highest first).
    """
    soup = BeautifulSoup(html, "lxml")
    candidates: dict[str, ImageCandidate] = {}

    # 1. <img> tags
    for img in soup.find_all("img"):
        urls = _extract_img_urls(img, page_url)
        for url in urls:
            if not should_reject(url):
                c = ImageCandidate(
                    url=url,
                    width=_parse_int(img.get("width", "0")),
                    height=_parse_int(img.get("height", "0")),
                    alt=img.get("alt", ""),
                    source_tag="img",
                )
                candidates[url] = c

    # 2. <a> tags linking to images
    for a in soup.find_all("a", href=True):
        href = urljoin(page_url, a["href"])
        if is_image_url(href) and not should_reject(href):
            c = ImageCandidate(
                url=href,
                alt=a.get_text(strip=True)[:200],
                source_tag="a",
                context=a.get("title", ""),
            )
            # Links to images are often full-res
            c.score += 15
            if url not in candidates:
                candidates[href] = c
            else:
                candidates[href].score += 15

    # 3. <picture> / <source> tags
    for source in soup.find_all("source"):
        srcset = source.get("srcset", "")
        if srcset:
            url = _parse_srcset_best(srcset, page_url)
            if url and not should_reject(url):
                c = ImageCandidate(url=url, source_tag="source")
                candidates.setdefault(url, c)

    # 4. Open Graph / Twitter Card images
    for meta in soup.find_all("meta"):
        prop = meta.get("property", "") or meta.get("name", "")
        if prop in ("og:image", "twitter:image", "twitter:image:src"):
            content = meta.get("content", "")
            if content:
                url = urljoin(page_url, content)
                if not should_reject(url):
                    c = ImageCandidate(url=url, source_tag="meta-og")
                    c.score += 8  # OG images are usually decent
                    candidates.setdefault(url, c)

    # 5. Background images in style attributes
    for elem in soup.find_all(style=True):
        style = elem.get("style", "")
        bg_urls = re.findall(r'url\(["\']?(.*?)["\']?\)', style)
        for bg_url in bg_urls:
            url = urljoin(page_url, bg_url)
            if is_image_url(url) and not should_reject(url):
                c = ImageCandidate(url=url, source_tag="css-bg")
                candidates.setdefault(url, c)

    # 6. data-src, data-original, data-full (lazy loading)
    for img in soup.find_all(True):
        for attr in ("data-src", "data-original", "data-full", "data-lazy",
                      "data-srcset", "data-bg", "data-image"):
            val = img.get(attr, "")
            if val:
                if "srcset" in attr.lower():
                    url = _parse_srcset_best(val, page_url)
                else:
                    url = urljoin(page_url, val)
                if url and is_image_url(url) and not should_reject(url):
                    c = ImageCandidate(
                        url=url,
                        alt=img.get("alt", ""),
                        source_tag=f"data-{attr}",
                    )
                    candidates.setdefault(url, c)

    # Score all candidates
    for url, c in candidates.items():
        c.score += score_candidate(c, page_url)

    # Sort by score descending
    result = sorted(candidates.values(), key=lambda x: x.score, reverse=True)
    logger.info(f"Discovered {len(result)} image candidates on {page_url}")
    return result


def find_pagination_links(html: str, page_url: str) -> list[str]:
    """Find pagination links (next page, load more, etc.)."""
    soup = BeautifulSoup(html, "lxml")
    pagination_urls = []

    # Look for "next" links
    next_selectors = [
        'a[rel="next"]',
        'a.next',
        'a.next-page',
        '.pagination a.next',
        '.pagination .next a',
        'a[aria-label="Next"]',
        'a[aria-label="Next page"]',
    ]

    for selector in next_selectors:
        try:
            elem = soup.select_one(selector)
            if elem and elem.get("href"):
                url = urljoin(page_url, elem["href"])
                pagination_urls.append(url)
        except Exception:
            continue

    # Look for numbered pagination
    for a in soup.select(".pagination a, .pager a, nav[aria-label='pagination'] a"):
        href = a.get("href", "")
        if href:
            url = urljoin(page_url, href)
            if url not in pagination_urls:
                pagination_urls.append(url)

    # URL pattern-based pagination (e.g., ?page=2)
    parsed = urlparse(page_url)
    if "page=" in parsed.query:
        page_match = re.search(r"page=(\d+)", parsed.query)
        if page_match:
            current_page = int(page_match.group(1))
            next_url = re.sub(r"page=\d+", f"page={current_page + 1}", page_url)
            if next_url not in pagination_urls:
                pagination_urls.append(next_url)

    return pagination_urls


def _extract_img_urls(img: Tag, page_url: str) -> list[str]:
    """Extract all possible image URLs from an <img> tag."""
    urls = []

    # Standard src
    src = img.get("src", "")
    if src and not src.startswith("data:"):
        urls.append(urljoin(page_url, src))

    # srcset — pick the largest
    srcset = img.get("srcset", "")
    if srcset:
        best = _parse_srcset_best(srcset, page_url)
        if best:
            urls.append(best)

    # Lazy loading attributes
    for attr in ("data-src", "data-original", "data-full", "data-lazy"):
        val = img.get(attr, "")
        if val and not val.startswith("data:"):
            urls.append(urljoin(page_url, val))

    return urls


def _parse_srcset_best(srcset: str, base_url: str) -> str | None:
    """Parse srcset attribute and return the highest resolution URL."""
    if not srcset:
        return None

    best_url = None
    best_width = 0

    for entry in srcset.split(","):
        entry = entry.strip()
        if not entry:
            continue
        parts = entry.split()
        if not parts:
            continue
        url = parts[0]
        width = 0
        if len(parts) > 1:
            descriptor = parts[-1]
            w_match = re.match(r"(\d+)w", descriptor)
            x_match = re.match(r"(\d+)x", descriptor)
            if w_match:
                width = int(w_match.group(1))
            elif x_match:
                width = int(x_match.group(1)) * 1000  # rough estimate

        if width > best_width or best_url is None:
            best_url = url
            best_width = width

    if best_url:
        return urljoin(base_url, best_url)
    return None


def _parse_int(value: str) -> int:
    """Safely parse an integer from a string."""
    try:
        return int(re.sub(r"[^\d]", "", str(value)))
    except (ValueError, TypeError):
        return 0
