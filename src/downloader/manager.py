"""Async download manager with concurrency control."""
import asyncio
from pathlib import Path
from urllib.parse import urlparse

import httpx
from tenacity import retry, stop_after_attempt, wait_exponential, retry_if_exception_type

from src.utils.logging import logger

TEMP_DIR = Path("/app/data/temp")


class DownloadManager:
    """Manages concurrent image downloads with rate limiting."""

    def __init__(self, max_concurrent: int = 3):
        self._semaphore = asyncio.Semaphore(max_concurrent)
        self._client: httpx.AsyncClient | None = None

    async def _get_client(self) -> httpx.AsyncClient:
        """Lazily create the HTTP client."""
        if self._client is None or self._client.is_closed:
            self._client = httpx.AsyncClient(
                http2=True,
                follow_redirects=True,
                timeout=httpx.Timeout(60.0, connect=15.0),
                limits=httpx.Limits(
                    max_connections=10,
                    max_keepalive_connections=5,
                ),
                headers={
                    "User-Agent": (
                        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                        "AppleWebKit/537.36 (KHTML, like Gecko) "
                        "Chrome/122.0.0.0 Safari/537.36"
                    ),
                    "Accept": "image/*,*/*;q=0.8",
                    "Accept-Language": "en-US,en;q=0.9",
                },
            )
        return self._client

    async def download(self, url: str, filename: str | None = None) -> Path | None:
        """Download an image to the temp directory.

        Returns the file path on success, None on failure.
        """
        async with self._semaphore:
            return await self._download_with_retry(url, filename)

    @retry(
        stop=stop_after_attempt(3),
        wait=wait_exponential(multiplier=1, min=2, max=10),
        retry=retry_if_exception_type((httpx.HTTPError, httpx.StreamError)),
        reraise=True,
    )
    async def _download_with_retry(self, url: str, filename: str | None = None) -> Path | None:
        """Download with retry logic."""
        client = await self._get_client()

        if not filename:
            parsed = urlparse(url)
            filename = Path(parsed.path).name or "download"
            # Clean up filename
            filename = filename.split("?")[0]
            if not filename or filename == "/":
                filename = "download.jpg"

        dest = TEMP_DIR / filename
        TEMP_DIR.mkdir(parents=True, exist_ok=True)

        try:
            # Stream download to disk
            async with client.stream("GET", url) as response:
                # Check Content-Type
                content_type = response.headers.get("content-type", "")
                if not (
                    content_type.startswith("image/")
                    or content_type == "application/octet-stream"
                    or "octet-stream" in content_type
                ):
                    logger.warning(f"Unexpected content-type for {url}: {content_type}")
                    # Still try — some servers send wrong content-type

                response.raise_for_status()

                # Stream to file
                total = 0
                with open(dest, "wb") as f:
                    async for chunk in response.aiter_bytes(chunk_size=65536):
                        f.write(chunk)
                        total += len(chunk)
                        # Safety: max 100 MB per image
                        if total > 100 * 1024 * 1024:
                            logger.warning(f"Image too large (>100MB): {url}")
                            dest.unlink(missing_ok=True)
                            return None

            logger.info(f"Downloaded {total / 1024:.0f} KB: {dest.name}")
            return dest

        except Exception as e:
            logger.warning(f"Download failed for {url}: {e}")
            dest.unlink(missing_ok=True)
            raise

    async def close(self) -> None:
        """Close the HTTP client."""
        if self._client and not self._client.is_closed:
            await self._client.aclose()
