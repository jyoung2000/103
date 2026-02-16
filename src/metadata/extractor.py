"""Extract metadata from web pages — artist info, dates, tags."""
import re
from datetime import date
from bs4 import BeautifulSoup
from src.utils.logging import logger


def extract_artist_info(soup: BeautifulSoup) -> tuple[str, str]:
    """Try to extract artist name and profile link from the page.

    Returns (artist_name, artist_link) — both empty strings if not found.
    """
    artist_name = ""
    artist_link = ""

    # Common patterns for artist attribution
    artist_selectors = [
        # Explicit artist/author links
        'a[rel="author"]',
        'a.author',
        'a.artist',
        '.author a',
        '.artist a',
        '.photographer a',
        '.uploader a',
        '[itemprop="author"] a',
        '[data-author]',
        # User profile links
        '.user-info a',
        '.user-name a',
        '.username a',
        '.profile-link',
    ]

    for selector in artist_selectors:
        try:
            elem = soup.select_one(selector)
            if elem:
                name = elem.get_text(strip=True)
                link = elem.get("href", "")
                if name and len(name) < 100:
                    artist_name = name
                    artist_link = link if link.startswith("http") else ""
                    break
        except Exception:
            continue

    # Fallback: check meta tags
    if not artist_name:
        for meta_name in ["author", "artist", "creator"]:
            meta = soup.find("meta", attrs={"name": meta_name})
            if meta and meta.get("content"):
                artist_name = meta["content"].strip()
                break

    return artist_name, artist_link


def extract_upload_date(soup: BeautifulSoup) -> str:
    """Try to extract the upload/publish date from the page.

    Returns 'YYYY-MM-DD' string, or today's date if not found.
    """
    today = date.today().isoformat()

    # Check meta tags first
    date_meta_names = [
        ("meta", {"property": "article:published_time"}),
        ("meta", {"name": "date"}),
        ("meta", {"name": "publish_date"}),
        ("meta", {"property": "og:updated_time"}),
        ("time", {}),
    ]

    for tag_name, attrs in date_meta_names:
        try:
            elem = soup.find(tag_name, attrs=attrs)
            if elem:
                date_str = elem.get("content") or elem.get("datetime") or elem.get_text(strip=True)
                if date_str:
                    parsed = _parse_date(date_str)
                    if parsed:
                        return parsed
        except Exception:
            continue

    # Look for date patterns in text
    date_selectors = [".date", ".upload-date", ".published", ".time", "[datetime]"]
    for selector in date_selectors:
        try:
            elem = soup.select_one(selector)
            if elem:
                text = elem.get("datetime") or elem.get_text(strip=True)
                parsed = _parse_date(text)
                if parsed:
                    return parsed
        except Exception:
            continue

    return today


def _parse_date(text: str) -> str | None:
    """Try to parse a date string into YYYY-MM-DD format."""
    if not text:
        return None

    # ISO format: 2024-01-15T12:00:00Z
    iso_match = re.match(r"(\d{4}-\d{2}-\d{2})", text)
    if iso_match:
        return iso_match.group(1)

    # US format: January 15, 2024 or Jan 15, 2024
    us_match = re.match(
        r"(\w+)\s+(\d{1,2}),?\s+(\d{4})", text
    )
    if us_match:
        months = {
            "january": "01", "february": "02", "march": "03", "april": "04",
            "may": "05", "june": "06", "july": "07", "august": "08",
            "september": "09", "october": "10", "november": "11", "december": "12",
            "jan": "01", "feb": "02", "mar": "03", "apr": "04",
            "jun": "06", "jul": "07", "aug": "08", "sep": "09",
            "oct": "10", "nov": "11", "dec": "12",
        }
        month_str = us_match.group(1).lower()
        if month_str in months:
            return f"{us_match.group(3)}-{months[month_str]}-{int(us_match.group(2)):02d}"

    # DD/MM/YYYY or MM/DD/YYYY — assume MM/DD/YYYY
    slash_match = re.match(r"(\d{1,2})/(\d{1,2})/(\d{4})", text)
    if slash_match:
        return f"{slash_match.group(3)}-{int(slash_match.group(1)):02d}-{int(slash_match.group(2)):02d}"

    return None


def extract_existing_tags(soup: BeautifulSoup) -> list[str]:
    """Extract any existing tags from the page."""
    tags = []

    # Check meta keywords
    meta_kw = soup.find("meta", attrs={"name": "keywords"})
    if meta_kw and meta_kw.get("content"):
        tags.extend([t.strip() for t in meta_kw["content"].split(",") if t.strip()])

    # Check tag links
    tag_selectors = [
        'a[rel="tag"]',
        ".tag a",
        ".tags a",
        ".tag-list a",
        ".taglist a",
        "[data-tag]",
    ]

    for selector in tag_selectors:
        try:
            for elem in soup.select(selector)[:20]:
                text = elem.get_text(strip=True).lower()
                if text and len(text) < 50:
                    tags.append(text)
        except Exception:
            continue

    return list(dict.fromkeys(tags))  # deduplicate preserving order
