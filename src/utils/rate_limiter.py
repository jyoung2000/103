"""Simple async rate limiter for respectful scraping."""
import asyncio
import time


class RateLimiter:
    """Token bucket rate limiter for async operations."""

    def __init__(self, delay_seconds: float = 2.0):
        self._delay = delay_seconds
        self._last_request = 0.0
        self._lock = asyncio.Lock()

    @property
    def delay(self) -> float:
        return self._delay

    @delay.setter
    def delay(self, value: float) -> None:
        self._delay = max(0.0, value)

    async def acquire(self) -> None:
        """Wait until we can make the next request."""
        async with self._lock:
            now = time.monotonic()
            elapsed = now - self._last_request
            if elapsed < self._delay:
                await asyncio.sleep(self._delay - elapsed)
            self._last_request = time.monotonic()
