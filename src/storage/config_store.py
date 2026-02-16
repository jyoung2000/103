"""Persistent configuration storage at /app/data/config/config.json."""
import json
from pathlib import Path
from copy import deepcopy
from src.utils.logging import logger

CONFIG_PATH = Path("/app/data/config/config.json")


class ConfigStore:
    """Thread-safe JSON config that persists to /app/data/config/config.json."""

    def __init__(self):
        self._config = self._defaults()
        self._load()

    def _defaults(self) -> dict:
        return {
            "baserow": {
                "api_url": "",
                "api_token": "",
                "table_id": 810,
            },
            "scraper": {
                "request_delay_seconds": 2,
                "max_concurrent_downloads": 3,
                "max_pages_per_site": 50,
                "page_load_timeout_seconds": 30,
            },
            "resolution": {
                "min_width": 1920,
                "min_height": 1080,
                "target_aspect_ratios": ["16:9", "9:16", "21:9", "4:3", "3:2", "1:1"],
            },
            "compression": {
                "quality": 85,
            },
            "deduplication": {
                "enabled": True,
                "hamming_distance_threshold": 8,
                "check_baserow": True,
            },
        }

    def _load(self) -> None:
        """Load config from disk, merging with defaults."""
        try:
            if CONFIG_PATH.exists():
                with open(CONFIG_PATH, "r") as f:
                    saved = json.load(f)
                self._deep_merge(self._config, saved)
                logger.info(f"Config loaded from {CONFIG_PATH}")
            else:
                logger.info("No existing config — using defaults")
        except Exception as e:
            logger.warning(f"Could not load config: {e} — using defaults")

    def _deep_merge(self, base: dict, override: dict) -> None:
        """Merge override into base recursively."""
        for key, value in override.items():
            if key in base and isinstance(base[key], dict) and isinstance(value, dict):
                self._deep_merge(base[key], value)
            else:
                base[key] = value

    def save(self) -> None:
        """Persist config to disk."""
        try:
            CONFIG_PATH.parent.mkdir(parents=True, exist_ok=True)
            with open(CONFIG_PATH, "w") as f:
                json.dump(self._config, f, indent=2)
            logger.info(f"Config saved to {CONFIG_PATH}")
        except Exception as e:
            logger.error(f"Could not save config: {e}")

    def get(self, section: str | None = None) -> dict:
        """Get config section or full config (returns a copy)."""
        if section:
            return deepcopy(self._config.get(section, {}))
        return deepcopy(self._config)

    def update(self, section: str, values: dict) -> None:
        """Update a config section and save."""
        if section not in self._config:
            self._config[section] = {}
        self._deep_merge(self._config[section], values)
        self.save()

    def get_flat(self) -> dict:
        """Get the full config as a flat dict (for API responses)."""
        return deepcopy(self._config)

    def update_full(self, data: dict) -> None:
        """Replace the full config (keeps defaults for missing keys)."""
        self._deep_merge(self._config, data)
        self.save()
