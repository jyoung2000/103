"""Pydantic models for wallpaper metadata and Baserow field mapping."""
from pydantic import BaseModel, Field


class WallpaperRow(BaseModel):
    """Represents a single wallpaper row in the Baserow table.

    Field names use underscores internally but to_baserow_dict() maps them
    to the exact Baserow field names (which include spaces).
    """
    wallpaperTitle: str = ""
    Width: int = 0
    Height: int = 0
    imgUrl: str = ""
    Alt_Text: str = ""
    Artist_text: str = ""
    Artist_link: str = ""
    IsMobile: bool = False
    IsReported: bool = False
    IsVip: bool = False
    OrgUploadDate: str = ""
    CategoryTags: str = ""
    imageFile: list = Field(default_factory=list)
    imgHash: str = ""

    def to_baserow_dict(self) -> dict:
        """Convert to Baserow API format with exact field names."""
        return {
            "wallpaperTitle": self.wallpaperTitle,
            "Width": self.Width,
            "Height": self.Height,
            "imgUrl": self.imgUrl,
            "Alt Text": self.Alt_Text,
            "Artist text": self.Artist_text,
            "Artist link": self.Artist_link,
            "IsMobile": self.IsMobile,
            "IsReported": self.IsReported,
            "IsVip": self.IsVip,
            "OrgUploadDate": self.OrgUploadDate,
            "CategoryTags": self.CategoryTags,
            "imageFile": self.imageFile,
            "imgHash": self.imgHash,
        }
