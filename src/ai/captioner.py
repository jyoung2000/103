"""BLIP-base AI captioner for wallpaper images — CPU-only."""
import asyncio
import re
from pathlib import Path

import torch
from PIL import Image
from transformers import BlipProcessor, BlipForConditionalGeneration

from src.utils.logging import logger


class WallpaperCaptioner:
    """Generates titles, alt text, and tags using BLIP-base."""

    def __init__(self):
        logger.info("Loading BLIP-base model (CPU, float32)...")
        self.processor = BlipProcessor.from_pretrained(
            "Salesforce/blip-image-captioning-base"
        )
        self.model = BlipForConditionalGeneration.from_pretrained(
            "Salesforce/blip-image-captioning-base",
            torch_dtype=torch.float32,
        )
        self.model.eval()
        param_count = sum(p.numel() for p in self.model.parameters()) / 1e6
        logger.info(f"BLIP-base loaded: {param_count:.0f}M parameters")

    def _generate_caption(
        self,
        image: Image.Image,
        prompt: str = "",
        max_tokens: int = 50,
    ) -> str:
        """Generate a caption for an image."""
        # Resize to BLIP's native input size
        image_384 = image.resize((384, 384), Image.LANCZOS)

        if prompt:
            inputs = self.processor(image_384, text=prompt, return_tensors="pt")
        else:
            inputs = self.processor(image_384, return_tensors="pt")

        with torch.no_grad():
            out = self.model.generate(**inputs, max_new_tokens=max_tokens)

        caption = self.processor.decode(out[0], skip_special_tokens=True)
        return caption.strip()

    def generate_title(self, image_path: Path) -> str:
        """Generate a creative wallpaper title (3-8 words, title case)."""
        try:
            img = Image.open(image_path).convert("RGB")
            caption = self._generate_caption(img, prompt="a wallpaper of")

            # Clean up and format
            title = self._clean_title(caption)
            return title
        except Exception as e:
            logger.warning(f"Title generation failed: {e}")
            return "Untitled Wallpaper"

    def generate_alt_text(self, image_path: Path) -> str:
        """Generate accessibility alt text (1-2 sentences)."""
        try:
            img = Image.open(image_path).convert("RGB")
            caption = self._generate_caption(img, max_tokens=80)

            # Clean up
            alt = caption.strip()
            if alt and not alt.endswith("."):
                alt += "."
            # Capitalize first letter
            if alt:
                alt = alt[0].upper() + alt[1:]
            return alt
        except Exception as e:
            logger.warning(f"Alt text generation failed: {e}")
            return "A wallpaper image."

    def generate_tags(self, image_path: Path, existing_tags: list[str] | None = None) -> str:
        """Generate 10-20 comma-separated tags, Instagram/Tumblr style."""
        try:
            img = Image.open(image_path).convert("RGB")

            # Get main caption
            caption = self._generate_caption(img, max_tokens=60)

            # Get a more descriptive caption
            detailed = self._generate_caption(
                img, prompt="this image contains", max_tokens=60
            )

            # Extract tags from captions
            tags = self._extract_tags_from_caption(caption)
            tags.extend(self._extract_tags_from_caption(detailed))

            # Add existing tags if provided
            if existing_tags:
                tags.extend([t.lower().strip() for t in existing_tags])

            # Add generic wallpaper tags
            tags.extend(["wallpaper", "background", "aesthetic"])

            # Color-based tags from the image
            color_tags = self._get_color_tags(img)
            tags.extend(color_tags)

            # Aspect ratio tag
            w, h = img.size
            if w > h:
                tags.append("landscape")
                tags.append("desktop")
            elif h > w:
                tags.append("portrait")
                tags.append("mobile")
            else:
                tags.append("square")

            if w >= 3840:
                tags.append("4k")
            elif w >= 2560:
                tags.append("2k")
            tags.append("hd")

            # Deduplicate and limit
            seen = set()
            unique_tags = []
            for tag in tags:
                tag = tag.strip().lower()
                if tag and tag not in seen and len(tag) > 1:
                    seen.add(tag)
                    unique_tags.append(tag)
                if len(unique_tags) >= 20:
                    break

            # Pad to at least 10 if needed
            filler = ["photography", "art", "inspiration", "creative", "visual",
                       "beautiful", "stunning", "high quality", "download", "free"]
            for f in filler:
                if len(unique_tags) >= 10:
                    break
                if f not in seen:
                    unique_tags.append(f)
                    seen.add(f)

            return ", ".join(unique_tags)

        except Exception as e:
            logger.warning(f"Tag generation failed: {e}")
            return self._fallback_tags(image_path)

    def _clean_title(self, caption: str) -> str:
        """Clean up a caption into a proper title."""
        # Remove common prefixes from BLIP
        prefixes = [
            "a wallpaper of ", "a photo of ", "a picture of ",
            "an image of ", "a painting of ", "a photograph of ",
            "a view of ", "a close up of ", "a large ",
        ]
        title = caption.lower()
        for prefix in prefixes:
            if title.startswith(prefix):
                title = title[len(prefix):]
                break

        # Remove trailing punctuation
        title = title.rstrip(".,;:")

        # Title case
        words = title.split()
        if len(words) > 8:
            words = words[:8]
        if len(words) < 2:
            words.append("wallpaper")

        title = " ".join(words).title()
        return title

    def _extract_tags_from_caption(self, caption: str) -> list[str]:
        """Extract individual keywords from a caption."""
        # Remove common stop words
        stop_words = {
            "a", "an", "the", "is", "are", "was", "were", "of", "in",
            "on", "at", "to", "for", "with", "and", "or", "but", "it",
            "its", "this", "that", "from", "by", "as", "be", "has",
            "have", "had", "do", "does", "did", "will", "would",
            "could", "should", "may", "might", "can", "into",
            "there", "their", "they", "them", "than", "then",
            "very", "just", "also", "some", "any", "all", "each",
        }

        words = re.findall(r"[a-z]+", caption.lower())
        return [w for w in words if w not in stop_words and len(w) > 2]

    def _get_color_tags(self, image: Image.Image) -> list[str]:
        """Extract dominant color tags from image."""
        tags = []
        try:
            # Resize small for color analysis
            small = image.resize((50, 50), Image.LANCZOS)
            colors = small.getcolors(maxcolors=2500)
            if not colors:
                return tags

            # Sort by frequency
            colors.sort(key=lambda x: x[0], reverse=True)
            top_colors = colors[:5]

            for _count, rgb in top_colors:
                if len(rgb) < 3:
                    continue
                r, g, b = rgb[0], rgb[1], rgb[2]
                brightness = (r + g + b) / 3

                if brightness < 50:
                    tags.append("dark")
                elif brightness > 200:
                    tags.append("bright")

                # Dominant hue
                if r > 150 and g < 100 and b < 100:
                    tags.append("red")
                elif r < 100 and g > 150 and b < 100:
                    tags.append("green")
                elif r < 100 and g < 100 and b > 150:
                    tags.append("blue")
                elif r > 150 and g > 150 and b < 100:
                    tags.append("yellow")
                elif r > 150 and g > 100 and b < 80:
                    tags.append("orange")
                elif r > 100 and g < 80 and b > 100:
                    tags.append("purple")

        except Exception:
            pass

        return list(set(tags))

    def _fallback_tags(self, image_path: Path) -> str:
        """Generate basic tags when AI fails — uses color palette + aspect ratio."""
        tags = ["wallpaper", "background", "aesthetic", "hd"]
        try:
            img = Image.open(image_path).convert("RGB")
            w, h = img.size
            if w > h:
                tags.extend(["landscape", "desktop", "widescreen"])
            else:
                tags.extend(["portrait", "mobile", "phone"])
            color_tags = self._get_color_tags(img)
            tags.extend(color_tags)
        except Exception:
            pass

        # Pad to 10
        filler = ["photography", "art", "inspiration", "creative", "visual",
                   "beautiful", "stunning", "download"]
        for f in filler:
            if len(tags) >= 10:
                break
            if f not in tags:
                tags.append(f)

        return ", ".join(tags[:15])

    async def process_image(self, image_path: Path, existing_tags: list[str] | None = None) -> dict:
        """Generate all AI metadata for an image. Runs in executor to avoid blocking."""
        loop = asyncio.get_event_loop()

        title = await loop.run_in_executor(None, self.generate_title, image_path)
        alt_text = await loop.run_in_executor(None, self.generate_alt_text, image_path)
        tags = await loop.run_in_executor(
            None, self.generate_tags, image_path, existing_tags
        )

        return {
            "title": title,
            "alt_text": alt_text,
            "tags": tags,
        }
