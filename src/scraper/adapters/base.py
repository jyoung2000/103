"""Abstract base adapter for wallpaper scraping."""
from abc import ABC, abstractmethod
from dataclasses import dataclass


@dataclass
class ScrapedImage:
    """Represents a discovered wallpaper image."""
    url: str
    page_url: str
    artist_name: str = ""
    artist_link: str = ""
    upload_date: str = ""
    existing_tags: list[str] | None = None


class BaseAdapter(ABC):
    """Base class for site-specific and generic adapters."""

    @abstractmethod
    async def discover(self, url: str, max_pages: int = 50) -> list[ScrapedImage]:
        """Discover wallpaper images starting from the given URL.

        Returns a list of ScrapedImage objects with URLs and metadata.
        """
        ...

    @abstractmethod
    async def get_full_res_url(self, page_url: str, thumbnail_url: str) -> str:
        """Given a thumbnail URL, find the full-resolution download URL.

        May need to visit the page to find download links.
        """
        ...
