import os
import httpx
import logging
from typing import List

logger = logging.getLogger(__name__)

EMBEDDING_MODEL = os.getenv("EMBEDDING_MODEL", "text-embedding-3-small")
LLM_API_KEY = os.getenv("LLM_API_KEY", "")
EMBEDDING_DIM = 1536  # text-embedding-3-small


class Embedder:
    _client: httpx.AsyncClient = None

    @classmethod
    async def init(cls):
        cls._client = httpx.AsyncClient(
            base_url="https://api.openai.com/v1",
            headers={"Authorization": f"Bearer {LLM_API_KEY}"},
            timeout=30.0,
        )
        logger.info(f"Embedder initialised — model: {EMBEDDING_MODEL}")

    @classmethod
    async def embed(cls, text: str) -> List[float]:
        """Embed a single string and return the vector."""
        response = await cls._client.post(
            "/embeddings",
            json={"input": text, "model": EMBEDDING_MODEL},
        )
        response.raise_for_status()
        return response.json()["data"][0]["embedding"]

    @classmethod
    async def embed_batch(cls, texts: List[str]) -> List[List[float]]:
        """Embed multiple strings in one API call (more efficient)."""
        response = await cls._client.post(
            "/embeddings",
            json={"input": texts, "model": EMBEDDING_MODEL},
        )
        response.raise_for_status()
        data = response.json()["data"]
        # API returns results sorted by index
        return [item["embedding"] for item in sorted(data, key=lambda x: x["index"])]
