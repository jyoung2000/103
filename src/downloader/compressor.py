"""JPEG compression for wallpapers."""
import io
from pathlib import Path

from PIL import Image

from src.utils.logging import logger


def compress_to_jpeg(
    image_path: Path,
    quality: int = 85,
) -> tuple[bytes, int, int]:
    """Compress an image to JPEG format.

    Args:
        image_path: Path to the source image
        quality: JPEG quality (1-100)

    Returns:
        (jpeg_bytes, original_width, original_height)
    """
    img = Image.open(image_path)

    # Record original dimensions before any processing
    original_width, original_height = img.size

    # Convert to RGB if needed (handles RGBA, P, LA, etc.)
    if img.mode in ("RGBA", "LA"):
        # Composite on black background
        background = Image.new("RGB", img.size, (0, 0, 0))
        if img.mode == "RGBA":
            background.paste(img, mask=img.split()[3])
        else:
            background.paste(img, mask=img.split()[1])
        img = background
    elif img.mode == "P":
        img = img.convert("RGBA")
        background = Image.new("RGB", img.size, (0, 0, 0))
        background.paste(img, mask=img.split()[3])
        img = background
    elif img.mode != "RGB":
        img = img.convert("RGB")

    # Compress to JPEG
    buffer = io.BytesIO()
    img.save(
        buffer,
        format="JPEG",
        quality=quality,
        optimize=True,
        subsampling=0,  # 4:4:4 chroma
    )
    jpeg_bytes = buffer.getvalue()

    logger.info(
        f"Compressed {image_path.name}: "
        f"{original_width}x{original_height}, "
        f"{len(jpeg_bytes) / 1024:.0f} KB JPEG"
    )

    return jpeg_bytes, original_width, original_height
