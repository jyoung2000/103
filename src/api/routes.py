"""REST API endpoints for the wallpaper scraper."""
import time
from urllib.parse import urlparse

from fastapi import APIRouter, HTTPException, Request

from src.api.models import (
    ScrapeRequest,
    ScrapeResponse,
    SettingsUpdate,
    BaserowConfig,
    BaserowTestResult,
    HealthResponse,
    StatsResponse,
)
from src.storage.baserow import BaserowClient
from src.scraper.engine import ScraperEngine
from src.utils.logging import logger

router = APIRouter(prefix="/api")

# Module-level reference to app start time
_start_time = time.time()


def _get_app_state(request: Request):
    """Helper to access app state."""
    return request.app.state


@router.post("/scrape", response_model=ScrapeResponse)
async def start_scrape(req: ScrapeRequest, request: Request):
    """Submit URLs for scraping."""
    state = _get_app_state(request)

    # Check if Baserow is configured
    baserow_cfg = state.config_store.get("baserow")
    if not baserow_cfg.get("api_url") or not baserow_cfg.get("api_token"):
        raise HTTPException(
            status_code=400,
            detail="Baserow not configured. Go to the Baserow tab to set up your connection.",
        )

    # Check browser
    if not state.browser or not state.browser.ready:
        raise HTTPException(
            status_code=503,
            detail="Browser not ready. Check container logs.",
        )

    # Validate URLs
    valid_urls = []
    for url in req.urls:
        url = url.strip()
        if not url:
            continue
        parsed = urlparse(url)
        if parsed.scheme in ("http", "https") and parsed.netloc:
            valid_urls.append(url)

    if not valid_urls:
        raise HTTPException(status_code=400, detail="No valid URLs provided")

    # Build config overrides
    config_overrides = {}
    if req.max_pages:
        config_overrides.setdefault("scraper", {})["max_pages_per_site"] = req.max_pages
    if req.aspect_ratios:
        config_overrides.setdefault("resolution", {})["target_aspect_ratios"] = req.aspect_ratios
    if req.min_width:
        config_overrides.setdefault("resolution", {})["min_width"] = req.min_width
    if req.min_height:
        config_overrides.setdefault("resolution", {})["min_height"] = req.min_height

    # Submit job
    job = state.job_queue.submit(valid_urls, config_overrides)

    return ScrapeResponse(
        job_id=job.id,
        status="queued",
        message=f"Job {job.id} queued — {len(valid_urls)} URL(s) to scrape",
    )


@router.get("/jobs")
async def list_jobs(request: Request):
    """List all jobs."""
    state = _get_app_state(request)
    return state.job_queue.list_jobs()


@router.get("/jobs/{job_id}")
async def get_job(job_id: str, request: Request):
    """Get job details."""
    state = _get_app_state(request)
    job = state.job_queue.get_job(job_id)
    if not job:
        raise HTTPException(status_code=404, detail="Job not found")
    return job.to_dict()


@router.delete("/jobs/{job_id}")
async def cancel_job(job_id: str, request: Request):
    """Cancel a job."""
    state = _get_app_state(request)
    if state.job_queue.cancel_job(job_id):
        return {"message": f"Job {job_id} cancelled"}
    raise HTTPException(status_code=404, detail="Job not found or already completed")


@router.get("/settings")
async def get_settings(request: Request):
    """Get current settings (token masked)."""
    state = _get_app_state(request)
    config = state.config_store.get_flat()

    # Mask the API token
    if "baserow" in config and config["baserow"].get("api_token"):
        token = config["baserow"]["api_token"]
        if len(token) > 3:
            config["baserow"]["api_token"] = "***" + token[-3:]
        else:
            config["baserow"]["api_token"] = "***"

    return config


@router.put("/settings")
async def update_settings(update: SettingsUpdate, request: Request):
    """Update settings."""
    state = _get_app_state(request)

    if update.scraper:
        state.config_store.update("scraper", update.scraper)
    if update.resolution:
        state.config_store.update("resolution", update.resolution)
    if update.compression:
        state.config_store.update("compression", update.compression)
    if update.deduplication:
        state.config_store.update("deduplication", update.deduplication)

    return {"message": "Settings saved", "timestamp": time.time()}


@router.get("/baserow/status")
async def baserow_status(request: Request):
    """Get Baserow connection status."""
    state = _get_app_state(request)
    baserow_cfg = state.config_store.get("baserow")

    configured = bool(baserow_cfg.get("api_url") and baserow_cfg.get("api_token"))
    if not configured:
        return {"configured": False, "connected": False, "row_count": 0}

    # Test connection
    client = BaserowClient(
        api_url=baserow_cfg["api_url"],
        api_token=baserow_cfg["api_token"],
        table_id=baserow_cfg.get("table_id", 810),
    )
    try:
        result = await client.test_connection()
        return {
            "configured": True,
            "connected": result["success"],
            "row_count": result.get("row_count", 0),
            "error": result.get("error", ""),
        }
    finally:
        await client.close()


@router.put("/baserow/config")
async def update_baserow_config(config: BaserowConfig, request: Request):
    """Update Baserow connection config."""
    state = _get_app_state(request)

    state.config_store.update("baserow", {
        "api_url": config.api_url,
        "api_token": config.api_token,
        "table_id": config.table_id,
    })

    # Update configured flag
    state.baserow_configured = bool(config.api_url and config.api_token)

    return {"message": "Baserow config saved"}


@router.post("/baserow/test", response_model=BaserowTestResult)
async def test_baserow(request: Request):
    """Test Baserow connection with current config."""
    state = _get_app_state(request)
    baserow_cfg = state.config_store.get("baserow")

    if not baserow_cfg.get("api_url") or not baserow_cfg.get("api_token"):
        return BaserowTestResult(
            success=False,
            message="Baserow not configured",
        )

    client = BaserowClient(
        api_url=baserow_cfg["api_url"],
        api_token=baserow_cfg["api_token"],
        table_id=baserow_cfg.get("table_id", 810),
    )
    try:
        result = await client.test_connection()
        if result["success"]:
            return BaserowTestResult(
                success=True,
                message=f"Connected! {result.get('row_count', 0)} rows in table.",
                row_count=result.get("row_count", 0),
            )
        else:
            return BaserowTestResult(
                success=False,
                message=f"Connection failed: {result.get('error', 'Unknown error')}",
            )
    except Exception as e:
        return BaserowTestResult(
            success=False,
            message=f"Error: {str(e)}",
        )
    finally:
        await client.close()


@router.get("/health", response_model=HealthResponse)
async def health_check(request: Request):
    """System health check."""
    state = _get_app_state(request)

    browser_ready = bool(state.browser and state.browser.ready)
    ai_ready = state.captioner is not None

    baserow_cfg = state.config_store.get("baserow")
    baserow_configured = bool(
        baserow_cfg.get("api_url") and baserow_cfg.get("api_token")
    )

    return HealthResponse(
        status="ok",
        components={
            "browser": browser_ready,
            "ai_model": ai_ready,
            "config_store": True,
            "job_queue": True,
        },
        baserow_configured=baserow_configured,
        uptime_seconds=time.time() - _start_time,
    )


@router.get("/stats", response_model=StatsResponse)
async def get_stats(request: Request):
    """Get scraping statistics."""
    state = _get_app_state(request)
    cumulative = state.job_queue.get_stats()

    return StatsResponse(
        total_scraped=cumulative.get("discovered", 0),
        total_uploaded=cumulative.get("uploaded", 0),
        total_duplicates=cumulative.get("duplicates_skipped", 0),
        total_errors=cumulative.get("errors", 0),
        ai_model="Salesforce/blip-image-captioning-base",
        browser_ready=bool(state.browser and state.browser.ready),
        ai_ready=state.captioner is not None,
    )
