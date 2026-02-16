"""Perceptual hash-based deduplication."""
from pathlib import Path

import imagehash
from PIL import Image

from src.utils.logging import logger


class DedupChecker:
    """Deduplication using perceptual hashing."""

    def __init__(self, hamming_threshold: int = 8):
        self.threshold = hamming_threshold
        self._session_hashes: set[str] = set()

    def compute_hash(self, image_path: Path) -> str:
        """Compute the perceptual hash of an image."""
        img = Image.open(image_path)
        phash = imagehash.phash(img)
        return str(phash)

    def is_duplicate_in_session(self, img_hash: str) -> bool:
        """Check if this hash has been seen in the current session."""
        for existing in self._session_hashes:
            try:
                h1 = imagehash.hex_to_hash(img_hash)
                h2 = imagehash.hex_to_hash(existing)
                distance = h1 - h2
                if distance <= self.threshold:
                    logger.info(
                        f"Duplicate found in session (distance={distance}): "
                        f"{img_hash} ~ {existing}"
                    )
                    return True
            except Exception:
                if img_hash == existing:
                    return True
        return False

    def add_hash(self, img_hash: str) -> None:
        """Register a hash as seen in this session."""
        self._session_hashes.add(img_hash)

    def clear(self) -> None:
        """Clear the session hash set."""
        self._session_hashes.clear()
