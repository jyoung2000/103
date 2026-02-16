"""Image validation — dimensions, aspect ratio, integrity."""
from pathlib import Path
from dataclasses import dataclass

from PIL import Image

from src.utils.aspect_ratio import (
    classify_aspect_ratio,
    is_mobile,
    meets_minimum_resolution,
)
from src.utils.logging import logger


@dataclass
class ValidationResult:
    """Result of image validation."""
    valid: bool
    width: int = 0
    height: int = 0
    aspect_ratio: str = "other"
    is_mobile: bool = False
    rejection_reason: str = ""


def validate_image(
    image_path: Path,
    min_width: int = 1920,
    min_height: int = 1080,
    allowed_ratios: list[str] | None = None,
) -> ValidationResult:
    """Validate an image file for wallpaper suitability.

    Checks:
    - File is a valid image
    - Meets minimum resolution
    - Has an acceptable aspect ratio (if specified)
    """
    try:
        img = Image.open(image_path)
        img.verify()  # Verify it's not corrupted
        # Re-open after verify (verify closes the file)
        img = Image.open(image_path)
        width, height = img.size
    except Exception as e:
        return ValidationResult(
            valid=False,
            rejection_reason=f"Invalid image: {e}",
        )

    # Check resolution
    if not meets_minimum_resolution(width, height, min_width, min_height):
        # Also check if rotated dimensions meet requirements (for mobile)
        if not meets_minimum_resolution(height, width, min_width, min_height):
            return ValidationResult(
                valid=False,
                width=width,
                height=height,
                rejection_reason=f"Below minimum resolution: {width}x{height} < {min_width}x{min_height}",
            )

    # Classify aspect ratio
    ratio = classify_aspect_ratio(width, height)

    # Check against allowed ratios
    if allowed_ratios and ratio != "other" and ratio not in allowed_ratios:
        return ValidationResult(
            valid=False,
            width=width,
            height=height,
            aspect_ratio=ratio,
            rejection_reason=f"Aspect ratio {ratio} not in allowed list",
        )

    return ValidationResult(
        valid=True,
        width=width,
        height=height,
        aspect_ratio=ratio,
        is_mobile=is_mobile(width, height),
    )
