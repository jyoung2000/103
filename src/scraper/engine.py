"""Pipeline orchestrator — wires discovery → download → compress → AI → dedup → upload."""
import asyncio
from datetime import date
from pathlib import Path
from urllib.parse import urlparse

from src.scraper.browser import BrowserManager
from src.scraper.adapters.generic import GenericAdapter
from src.downloader.manager import DownloadManager
from src.downloader.compressor import compress_to_jpeg
from src.downloader.validator import validate_image
from src.downloader.dedup import DedupChecker
from src.ai.captioner import WallpaperCaptioner
from src.storage.baserow import BaserowClient
from src.metadata.schemas import WallpaperRow
from src.utils.logging import logger
from src.utils.rate_limiter import RateLimiter

TEMP_DIR = Path("/app/data/temp")


class ScraperEngine:
    """Full wallpaper scraping pipeline."""

    def __init__(
        self,
        browser: BrowserManager,
        captioner: WallpaperCaptioner | None,
        baserow: BaserowClient,
        config: dict,
    ):
        self.browser = browser
        self.captioner = captioner
        self.baserow = baserow
        self.config = config

        scraper_cfg = config.get("scraper", {})
        self.rate_limiter = RateLimiter(
            delay_seconds=scraper_cfg.get("request_delay_seconds", 2)
        )
        self.download_manager = DownloadManager(
            max_concurrent=scraper_cfg.get("max_concurrent_downloads", 3)
        )
        self.dedup = DedupChecker(
            hamming_threshold=config.get("deduplication", {}).get(
                "hamming_distance_threshold", 8
            )
        )
        self.adapter = GenericAdapter(browser, self.rate_limiter)

        # Stats
        self.stats = {
            "discovered": 0,
            "downloaded": 0,
            "validated": 0,
            "duplicates_skipped": 0,
            "uploaded": 0,
            "errors": 0,
        }

    async def scrape_url(
        self,
        url: str,
        progress_callback=None,
        cancel_event: asyncio.Event | None = None,
    ) -> dict:
        """Execute the full scraping pipeline for a URL.

        Args:
            url: Starting URL to scrape
            progress_callback: Optional async callback(current, total, message)
            cancel_event: Optional event to signal cancellation

        Returns:
            Stats dict with counts
        """
        self.stats = {
            "discovered": 0, "downloaded": 0, "validated": 0,
            "duplicates_skipped": 0, "uploaded": 0, "errors": 0,
        }

        try:
            # Phase 1: Discover images
            max_pages = self.config.get("scraper", {}).get("max_pages_per_site", 50)
            if progress_callback:
                await progress_callback(0, 0, f"Discovering images on {url}...")

            images = await self.adapter.discover(url, max_pages=max_pages)
            self.stats["discovered"] = len(images)

            if not images:
                logger.warning(f"No images found on {url}")
                if progress_callback:
                    await progress_callback(0, 0, "No images found")
                return self.stats

            total = len(images)
            logger.info(f"Found {total} images to process")

            if progress_callback:
                await progress_callback(0, total, f"Processing {total} images...")

            # Phase 2-7: Process each image
            for i, scraped_image in enumerate(images):
                if cancel_event and cancel_event.is_set():
                    logger.info("Scrape cancelled by user")
                    break

                try:
                    await self._process_image(scraped_image)
                except Exception as e:
                    self.stats["errors"] += 1
                    logger.error(f"Error processing {scraped_image.url}: {e}")

                if progress_callback:
                    await progress_callback(
                        i + 1, total,
                        f"Processed {i + 1}/{total} — "
                        f"{self.stats['uploaded']} uploaded, "
                        f"{self.stats['duplicates_skipped']} dupes"
                    )

        except Exception as e:
            logger.error(f"Scrape pipeline error: {e}")
            self.stats["errors"] += 1
        finally:
            await self.download_manager.close()

        return self.stats

    async def _process_image(self, scraped_image) -> None:
        """Process a single image through the full pipeline."""
        url = scraped_image.url
        site_name = urlparse(url).netloc.replace("www.", "").split(".")[0]

        # Step 1: Download
        filename = f"{site_name}_{hash(url) & 0xFFFFFFFF:08x}.tmp"
        file_path = await self.download_manager.download(url, filename)
        if not file_path or not file_path.exists():
            self.stats["errors"] += 1
            return
        self.stats["downloaded"] += 1

        try:
            # Step 2: Validate
            res_cfg = self.config.get("resolution", {})
            validation = validate_image(
                file_path,
                min_width=res_cfg.get("min_width", 1920),
                min_height=res_cfg.get("min_height", 1080),
                allowed_ratios=res_cfg.get("target_aspect_ratios"),
            )

            if not validation.valid:
                logger.info(f"Rejected: {validation.rejection_reason}")
                return
            self.stats["validated"] += 1

            # Step 3: Dedup — compute hash
            img_hash = self.dedup.compute_hash(file_path)

            # Check session duplicates
            if self.dedup.is_duplicate_in_session(img_hash):
                self.stats["duplicates_skipped"] += 1
                logger.info(f"Duplicate (session): {url}")
                return

            # Check Baserow duplicates
            dedup_cfg = self.config.get("deduplication", {})
            if dedup_cfg.get("enabled", True) and dedup_cfg.get("check_baserow", True):
                try:
                    if await self.baserow.check_hash_exists(img_hash):
                        self.stats["duplicates_skipped"] += 1
                        self.dedup.add_hash(img_hash)
                        logger.info(f"Duplicate (Baserow): {url}")
                        return
                except Exception as e:
                    logger.warning(f"Baserow dedup check failed: {e}")

            self.dedup.add_hash(img_hash)

            # Step 4: Compress to JPEG
            comp_cfg = self.config.get("compression", {})
            jpeg_bytes, orig_w, orig_h = compress_to_jpeg(
                file_path,
                quality=comp_cfg.get("quality", 85),
            )

            # Step 5: AI Caption
            ai_data = {"title": "Untitled Wallpaper", "alt_text": "A wallpaper image.", "tags": "wallpaper, background, hd"}
            if self.captioner:
                try:
                    ai_data = await asyncio.wait_for(
                        self.captioner.process_image(
                            file_path,
                            existing_tags=scraped_image.existing_tags,
                        ),
                        timeout=30.0,
                    )
                except asyncio.TimeoutError:
                    logger.warning(f"AI caption timed out for {url}")
                except Exception as e:
                    logger.warning(f"AI caption failed for {url}: {e}")

            # Step 6: Upload to Baserow
            jpeg_filename = f"{site_name}_{img_hash}_{orig_w}x{orig_h}.jpg"

            # Upload file
            file_info = await self.baserow.upload_file(jpeg_bytes, jpeg_filename)
            baserow_filename = file_info.get("name", jpeg_filename)

            # Create row
            upload_date = scraped_image.upload_date or date.today().isoformat()
            row = WallpaperRow(
                wallpaperTitle=ai_data.get("title", "Untitled Wallpaper"),
                Width=orig_w,
                Height=orig_h,
                imgUrl=url,
                Alt_Text=ai_data.get("alt_text", "A wallpaper image."),
                Artist_text=scraped_image.artist_name or "",
                Artist_link=scraped_image.artist_link or "",
                IsMobile=validation.is_mobile,
                IsReported=False,
                IsVip=False,
                OrgUploadDate=upload_date,
                CategoryTags=ai_data.get("tags", "wallpaper"),
                imageFile=[{"name": baserow_filename}],
                imgHash=img_hash,
            )

            await self.baserow.create_row(row.to_baserow_dict())
            self.stats["uploaded"] += 1
            logger.info(f"Uploaded: {ai_data.get('title', 'unknown')} ({orig_w}x{orig_h})")

        finally:
            # Step 7: Cleanup temp file
            try:
                if file_path.exists():
                    file_path.unlink()
            except Exception:
                pass
