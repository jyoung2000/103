"""FastAPI application — serves GUI + API on port 1629."""
import asyncio
from contextlib import asynccontextmanager
from copy import deepcopy

from fastapi import FastAPI
from fastapi.staticfiles import StaticFiles
from fastapi.responses import FileResponse

from src.api.routes import router as api_router
from src.api.jobs import JobQueue
from src.storage.config_store import ConfigStore
from src.storage.baserow import BaserowClient
from src.scraper.browser import BrowserManager
from src.scraper.engine import ScraperEngine
from src.utils.logging import logger


@asynccontextmanager
async def lifespan(app: FastAPI):
    """Application lifespan — non-fatal init for all components."""

    # Load config from /app/data/config/config.json (may not exist on first launch)
    try:
        app.state.config_store = ConfigStore()
    except Exception as e:
        logger.error(f"Config store failed: {e} — using defaults")
        app.state.config_store = ConfigStore()

    # Load AI model (should always work — model is baked into image)
    try:
        from src.ai.captioner import WallpaperCaptioner
        app.state.captioner = WallpaperCaptioner()
        logger.info("AI model loaded")
    except Exception as e:
        logger.error(f"AI model failed to load: {e}")
        app.state.captioner = None

    # Start browser (may fail — non-fatal)
    try:
        app.state.browser = await BrowserManager.create()
        logger.info("Browser ready")
    except Exception as e:
        logger.warning(f"Browser failed to start: {e}")
        app.state.browser = None

    # Baserow — just check if configured, don't connect yet
    baserow_config = app.state.config_store.get("baserow")
    app.state.baserow_configured = bool(
        baserow_config.get("api_url") and baserow_config.get("api_token")
    )

    # Start job queue
    app.state.job_queue = JobQueue()
    app.state.job_queue.start_worker(lambda job: _run_scrape_job(app, job))

    logger.info("Application started — GUI available at http://localhost:1629")

    yield

    # Cleanup
    logger.info("Shutting down...")
    if app.state.browser:
        try:
            await app.state.browser.close()
        except Exception:
            pass


async def _run_scrape_job(app: FastAPI, job):
    """Execute a scraping job — creates engine lazily."""
    state = app.state

    # Get config with overrides
    config = state.config_store.get_flat()
    if job.config_overrides:
        for section, overrides in job.config_overrides.items():
            if section in config:
                config[section].update(overrides)
            else:
                config[section] = overrides

    # Create Baserow client
    baserow_cfg = config.get("baserow", {})
    baserow = BaserowClient(
        api_url=baserow_cfg.get("api_url", ""),
        api_token=baserow_cfg.get("api_token", ""),
        table_id=baserow_cfg.get("table_id", 810),
    )

    try:
        # Create engine lazily (not at startup — avoids crash loop)
        engine = ScraperEngine(
            browser=state.browser,
            captioner=state.captioner,
            baserow=baserow,
            config=config,
        )

        async def progress_callback(current, total, message):
            job.progress = current
            job.total = total
            job.message = message

        # Process each URL
        for url in job.urls:
            if job.cancel_event.is_set():
                break

            job.message = f"Scraping {url}..."
            stats = await engine.scrape_url(
                url,
                progress_callback=progress_callback,
                cancel_event=job.cancel_event,
            )

            # Accumulate stats
            for key, value in stats.items():
                job.stats[key] = job.stats.get(key, 0) + value

    finally:
        await baserow.close()


# Create the app
app = FastAPI(
    title="Wallpaper Scraper",
    description="Universal wallpaper scraping with AI captioning",
    version="1.0.0",
    lifespan=lifespan,
)

# Mount API routes
app.include_router(api_router)

# Serve static files
app.mount("/static", StaticFiles(directory="src/web/static"), name="static")


@app.get("/")
async def root():
    """Serve the main GUI."""
    return FileResponse("src/web/static/index.html")
