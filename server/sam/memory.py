"""Long-term memory across trips: people, preferences and past stops ("Rohan vegetarian hai").

Mem0 (Apache 2.0), self-hosted: Evon extracts facts after each exchange, a local embedding model
indexes them in an on-disk Qdrant store, and the most relevant few come back before each turn. Nothing
leaves our server; Mem0's telemetry is switched off; card numbers, OTPs, Aadhaar numbers and passwords
are never stored. Memory can only help: a slow or failed lookup is skipped, never waited on.
"""
import asyncio
import logging
import os
import re
from pathlib import Path
from typing import Any, Protocol

os.environ.setdefault("MEM0_TELEMETRY", "false")  # Mem0 reads this at import time and reports usage otherwise

log = logging.getLogger(__name__)

_SENSITIVE = re.compile(
    r"\b(?:\d[ -]?){13,19}\b"                      # card numbers
    r"|\b\d{4}\s?\d{4}\s?\d{4}\b"                  # Aadhaar
    r"|\b(?:otp|cvv|pin|password|passcode|pass\s*word)\b"
    r"|पासवर्ड|ओटीपी",
    re.IGNORECASE)


def is_sensitive(text: str) -> bool:
    return bool(_SENSITIVE.search(text))


class Memory(Protocol):
    async def recall(self, user_id: str, query: str) -> list[str]: ...
    async def remember(self, user_id: str, user_text: str, sam_text: str) -> None: ...


class NoMemory:
    async def recall(self, user_id: str, query: str) -> list[str]:
        return []

    async def remember(self, user_id: str, user_text: str, sam_text: str) -> None:
        return None


class Mem0Memory:
    def __init__(self, mem0: Any, timeout_s: float = 0.5, limit: int = 5):
        self._mem0, self._timeout, self._limit = mem0, timeout_s, limit

    @classmethod
    def create(cls, *, llm_base_url: str, llm_api_key: str, llm_model: str, embed_base_url: str,
               embed_model: str, embed_dims: int, path: str) -> "Mem0Memory":
        from mem0 import AsyncMemory  # imported late: telemetry must be off first

        Path(path).mkdir(parents=True, exist_ok=True)
        return cls(AsyncMemory.from_config({
            "llm": {"provider": "openai", "config": {
                "model": llm_model, "openai_base_url": llm_base_url, "api_key": llm_api_key,
                "temperature": 0.1, "max_tokens": 800}},
            "embedder": {"provider": "openai", "config": {
                "model": embed_model, "openai_base_url": embed_base_url, "api_key": "not-needed",
                "embedding_dims": embed_dims}},
            "vector_store": {"provider": "qdrant", "config": {
                "path": path, "on_disk": True, "collection_name": "sam", "embedding_model_dims": embed_dims}},
            "history_db_path": str(Path(path) / "history.db"),
        }))

    async def recall(self, user_id: str, query: str) -> list[str]:
        try:
            async with asyncio.timeout(self._timeout):
                found = await self._mem0.search(query, top_k=self._limit, filters={"user_id": user_id})
        except Exception as e:
            log.warning("memory recall skipped: %s", e.__class__.__name__)
            return []
        return [m["memory"] for m in found.get("results", []) if m.get("memory")]

    async def remember(self, user_id: str, user_text: str, sam_text: str) -> None:
        if is_sensitive(user_text):
            log.info("memory: not storing an exchange with sensitive data")
            return
        try:
            await self._mem0.add([{"role": "user", "content": user_text},
                                  {"role": "assistant", "content": sam_text}], user_id=user_id)
        except Exception:
            log.exception("memory: could not store an exchange")
