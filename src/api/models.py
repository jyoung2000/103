"""Pydantic request/response models for the REST API."""
from pydantic import BaseModel, Field
from typing import Any


class ScrapeRequest(BaseModel):
    """Request to start a scraping job."""
    urls: list[str] = Field(..., min_length=1, description="List of URLs to scrape")
    max_pages: int = Field(default=50, ge=1, le=200)
    aspect_ratios: list[str] | None = None
    min_width: int = Field(default=1920, ge=100)
    min_height: int = Field(default=1080, ge=100)


class ScrapeResponse(BaseModel):
    """Response after submitting a scrape job."""
    job_id: str
    status: str
    message: str


class JobStatus(BaseModel):
    """Status of a scrape job."""
    id: str
    status: str  # queued, running, completed, failed, cancelled
    urls: list[str]
    progress: int = 0
    total: int = 0
    message: str = ""
    stats: dict[str, int] = Field(default_factory=dict)
    created_at: str = ""
    started_at: str = ""
    completed_at: str = ""
    errors: list[str] = Field(default_factory=list)


class SettingsUpdate(BaseModel):
    """Request to update settings."""
    scraper: dict[str, Any] | None = None
    resolution: dict[str, Any] | None = None
    compression: dict[str, Any] | None = None
    deduplication: dict[str, Any] | None = None


class BaserowConfig(BaseModel):
    """Baserow connection configuration."""
    api_url: str = ""
    api_token: str = ""
    table_id: int = 810


class BaserowTestResult(BaseModel):
    """Result of testing Baserow connection."""
    success: bool
    message: str = ""
    row_count: int = 0


class HealthResponse(BaseModel):
    """Health check response."""
    status: str
    components: dict[str, bool]
    baserow_configured: bool
    uptime_seconds: float = 0


class StatsResponse(BaseModel):
    """Scraping statistics."""
    total_scraped: int = 0
    total_uploaded: int = 0
    total_duplicates: int = 0
    total_errors: int = 0
    aspect_ratio_breakdown: dict[str, int] = Field(default_factory=dict)
    site_breakdown: dict[str, int] = Field(default_factory=dict)
    ai_model: str = "BLIP-base"
    avg_inference_time_ms: float = 0
    browser_ready: bool = False
    ai_ready: bool = False
