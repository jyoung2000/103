"""Baserow API client for uploading wallpapers and managing rows."""
import httpx
from src.utils.logging import logger


class BaserowClient:
    """Async client for the Baserow REST API."""

    def __init__(self, api_url: str, api_token: str, table_id: int = 810):
        self.api_url = api_url.rstrip("/")
        self.token = api_token
        self.table_id = table_id
        self.client = httpx.AsyncClient(
            headers={"Authorization": f"Token {api_token}"},
            timeout=60.0,
        )

    async def upload_file(self, jpeg_bytes: bytes, filename: str) -> dict:
        """Upload a JPEG file to Baserow file storage.

        Returns the file info dict including 'name' for row creation.
        """
        response = await self.client.post(
            f"{self.api_url}/api/user-files/upload-file/",
            files={"file": (filename, jpeg_bytes, "image/jpeg")},
        )
        response.raise_for_status()
        result = response.json()
        logger.info(f"Uploaded file to Baserow: {result.get('name', 'unknown')}")
        return result

    async def create_row(self, row_data: dict) -> dict:
        """Create a row in the Baserow table."""
        response = await self.client.post(
            f"{self.api_url}/api/database/rows/table/{self.table_id}/?user_field_names=true",
            json=row_data,
        )
        response.raise_for_status()
        result = response.json()
        logger.info(f"Created Baserow row: {result.get('id', 'unknown')}")
        return result

    async def check_hash_exists(self, img_hash: str) -> bool:
        """Check if a perceptual hash already exists in the table."""
        try:
            response = await self.client.get(
                f"{self.api_url}/api/database/rows/table/{self.table_id}/",
                params={
                    "user_field_names": "true",
                    "filter__imgHash__equal": img_hash,
                },
            )
            response.raise_for_status()
            return response.json().get("count", 0) > 0
        except Exception as e:
            logger.warning(f"Dedup check failed: {e} — treating as not duplicate")
            return False

    async def test_connection(self) -> dict:
        """Test Baserow connectivity. Returns success status and row count."""
        try:
            response = await self.client.get(
                f"{self.api_url}/api/database/rows/table/{self.table_id}/",
                params={"user_field_names": "true", "page": 1, "size": 1},
            )
            response.raise_for_status()
            data = response.json()
            return {"success": True, "row_count": data.get("count", 0)}
        except Exception as e:
            return {"success": False, "error": str(e)}

    async def close(self) -> None:
        """Close the HTTP client."""
        await self.client.aclose()
