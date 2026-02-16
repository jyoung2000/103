"""Aspect ratio utilities for wallpaper classification."""
from math import gcd

# Known aspect ratios with minimum resolutions
KNOWN_RATIOS = {
    (16, 9): {"min_w": 1920, "min_h": 1080, "label": "16:9"},
    (9, 16): {"min_w": 1080, "min_h": 1920, "label": "9:16"},
    (21, 9): {"min_w": 2560, "min_h": 1080, "label": "21:9"},
    (4, 3): {"min_w": 1600, "min_h": 1200, "label": "4:3"},
    (3, 2): {"min_w": 1920, "min_h": 1280, "label": "3:2"},
    (1, 1): {"min_w": 1080, "min_h": 1080, "label": "1:1"},
    (32, 9): {"min_w": 3840, "min_h": 1080, "label": "32:9"},
    (3, 4): {"min_w": 1200, "min_h": 1600, "label": "3:4"},
    (2, 3): {"min_w": 1280, "min_h": 1920, "label": "2:3"},
}

TOLERANCE = 0.02  # 2% tolerance for ratio matching


def calculate_aspect_ratio(width: int, height: int) -> tuple[int, int]:
    """Calculate the simplified aspect ratio using GCD."""
    if width <= 0 or height <= 0:
        return (0, 0)
    divisor = gcd(width, height)
    return (width // divisor, height // divisor)


def classify_aspect_ratio(width: int, height: int) -> str:
    """Classify image into a known aspect ratio with ±2% tolerance.

    Returns the ratio label (e.g., '16:9') or 'other'.
    """
    if width <= 0 or height <= 0:
        return "other"

    actual_ratio = width / height

    for (rw, rh), info in KNOWN_RATIOS.items():
        target_ratio = rw / rh
        if abs(actual_ratio - target_ratio) / target_ratio <= TOLERANCE:
            return info["label"]

    return "other"


def is_mobile(width: int, height: int) -> bool:
    """True if the image is portrait orientation (height > width)."""
    return height > width


def meets_minimum_resolution(width: int, height: int, min_w: int = 1920, min_h: int = 1080) -> bool:
    """Check if image meets minimum resolution requirements."""
    return width >= min_w and height >= min_h


def get_minimum_for_ratio(ratio_label: str) -> tuple[int, int]:
    """Get minimum resolution for a known ratio label."""
    for (_rw, _rh), info in KNOWN_RATIOS.items():
        if info["label"] == ratio_label:
            return (info["min_w"], info["min_h"])
    return (1920, 1080)  # default
