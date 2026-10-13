"""Web search for anything that isn't about the road (news, scores, weather, facts), via Firecrawl."""
from typing import Any

import httpx

SEARCH_URL = "https://api.firecrawl.dev/v2/search"
SNIPPET_CHARS = 300


class WebSearch:
    def __init__(self, http: httpx.AsyncClient, api_key: str):
        self._http, self._key = http, api_key

    async def search(self, query: str) -> dict[str, Any]:
        response = await self._http.post(
            SEARCH_URL, headers={"Authorization": f"Bearer {self._key}"}, timeout=10.0,
            json={"query": query, "limit": 3, "country": "IN", "sources": ["news", "web"]})
        response.raise_for_status()
        data = response.json().get("data") or {}
        results = []
        for item in data.get("news", []):
            result = {"title": item.get("title", ""), "snippet": (item.get("snippet") or "")[:SNIPPET_CHARS]}
            if item.get("date"):
                result["when"] = item["date"]
            results.append(result)
        for item in data.get("web", []):
            results.append({"title": item.get("title", ""), "snippet": (item.get("description") or "")[:SNIPPET_CHARS]})
        return {"results": results}
