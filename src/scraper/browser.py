"""Playwright browser manager — single context, non-fatal init."""
import random
from playwright.async_api import async_playwright, Browser, BrowserContext, Page
from src.utils.logging import logger

USER_AGENTS = [
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/122.0.0.0 Safari/537.36",
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/121.0.0.0 Safari/537.36",
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/122.0.0.0 Safari/537.36",
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/17.3 Safari/605.1.15",
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64; rv:123.0) Gecko/20100101 Firefox/123.0",
    "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/122.0.0.0 Safari/537.36",
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36",
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36",
    "Mozilla/5.0 (X11; Linux x86_64; rv:123.0) Gecko/20100101 Firefox/123.0",
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/119.0.0.0 Safari/537.36",
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/17.2 Safari/605.1.15",
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/118.0.0.0 Safari/537.36",
    "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/121.0.0.0 Safari/537.36",
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64; rv:122.0) Gecko/20100101 Firefox/122.0",
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/119.0.0.0 Safari/537.36",
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/117.0.0.0 Safari/537.36",
    "Mozilla/5.0 (X11; Ubuntu; Linux x86_64; rv:123.0) Gecko/20100101 Firefox/123.0",
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_14_6) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/122.0.0.0 Safari/537.36",
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/116.0.0.0 Safari/537.36",
    "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/118.0.0.0 Safari/537.36",
]

# Routes to block for performance
BLOCKED_RESOURCE_TYPES = {"font", "media"}
BLOCKED_URL_PATTERNS = [
    "google-analytics.com",
    "googletagmanager.com",
    "facebook.net",
    "doubleclick.net",
    "adservice.google",
    "analytics.",
    "tracking.",
]

# Cookie popup selectors to auto-dismiss
COOKIE_SELECTORS = [
    'button[id*="cookie" i][id*="accept" i]',
    'button[class*="cookie" i][class*="accept" i]',
    'button[id*="consent" i][id*="accept" i]',
    'a[id*="cookie" i][id*="accept" i]',
    '[data-testid*="cookie" i] button',
    ".cookie-banner button",
    ".cookie-consent button",
    "#onetrust-accept-btn-handler",
    ".cc-btn.cc-dismiss",
    'button:has-text("Accept")',
    'button:has-text("Accept All")',
    'button:has-text("Accept Cookies")',
    'button:has-text("I Agree")',
    'button:has-text("Got it")',
    'button:has-text("OK")',
]


class BrowserManager:
    """Manages a single Playwright browser context for scraping."""

    def __init__(self):
        self._playwright = None
        self._browser: Browser | None = None
        self._context: BrowserContext | None = None
        self.ready = False

    @classmethod
    async def create(cls) -> "BrowserManager":
        """Factory method — creates and initializes the browser."""
        manager = cls()
        await manager._init()
        return manager

    async def _init(self) -> None:
        """Initialize Playwright and launch Chromium."""
        self._playwright = await async_playwright().start()
        self._browser = await self._playwright.chromium.launch(
            headless=True,
            args=[
                "--no-sandbox",
                "--disable-dev-shm-usage",
                "--disable-gpu",
                "--disable-software-rasterizer",
                "--disable-extensions",
                "--disable-background-timer-throttling",
                "--disable-backgrounding-occluded-windows",
                "--disable-renderer-backgrounding",
                "--single-process",
            ],
        )
        self._context = await self._browser.new_context(
            user_agent=random.choice(USER_AGENTS),
            viewport={"width": 1920, "height": 1080},
            java_script_enabled=True,
            ignore_https_errors=True,
        )

        # Block unnecessary resources
        await self._context.route(
            "**/*",
            self._route_handler,
        )

        self.ready = True
        logger.info("Browser initialized successfully")

    async def _route_handler(self, route):
        """Block fonts, tracking scripts, and media for performance."""
        request = route.request
        if request.resource_type in BLOCKED_RESOURCE_TYPES:
            await route.abort()
            return
        url = request.url.lower()
        for pattern in BLOCKED_URL_PATTERNS:
            if pattern in url:
                await route.abort()
                return
        await route.continue_()

    async def new_page(self) -> Page:
        """Get a new page in the shared context with a rotated user agent."""
        if not self._context:
            raise RuntimeError("Browser not initialized")
        page = await self._context.new_page()
        # Rotate user agent per page
        await page.set_extra_http_headers({
            "User-Agent": random.choice(USER_AGENTS),
        })
        return page

    async def load_page(self, url: str, timeout: int = 30000) -> Page:
        """Load a URL in a new page, wait for network idle, dismiss cookies."""
        page = await self.new_page()
        try:
            await page.goto(url, wait_until="networkidle", timeout=timeout)
        except Exception:
            # Fallback: at least wait for DOM
            try:
                await page.goto(url, wait_until="domcontentloaded", timeout=timeout)
            except Exception as e:
                await page.close()
                raise e

        # Try to dismiss cookie popups
        await self._dismiss_cookies(page)

        return page

    async def _dismiss_cookies(self, page: Page) -> None:
        """Attempt to dismiss cookie consent popups."""
        for selector in COOKIE_SELECTORS:
            try:
                elem = page.locator(selector).first
                if await elem.is_visible(timeout=500):
                    await elem.click(timeout=1000)
                    logger.debug(f"Dismissed cookie popup: {selector}")
                    return
            except Exception:
                continue

    async def close(self) -> None:
        """Clean up browser resources."""
        try:
            if self._context:
                await self._context.close()
            if self._browser:
                await self._browser.close()
            if self._playwright:
                await self._playwright.stop()
            self.ready = False
            logger.info("Browser closed")
        except Exception as e:
            logger.warning(f"Error closing browser: {e}")
