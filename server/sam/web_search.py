"""Web search for anything that isn't about the road (news, scores, weather, facts), via Tavily."""
from typing import Any

import httpx

TAVILY_URL = "https://api.tavily.com/search"
SNIPPET_CHARS = 300


class WebSearch:
    def __init__(self, http: httpx.AsyncClient, api_key: str):
        self._http, self._key = http, api_key

    async def search(self, query: str) -> dict[str, Any]:
        response = await self._http.post(
            TAVILY_URL, headers={"Authorization": f"Bearer {self._key}"}, timeout=8.0,
            json={"query": query, "search_depth": "basic", "max_results": 3, "include_answer": True})
        response.raise_for_status()
        data = response.json()
        return {"answer": data.get("answer") or "",
                "results": [{"title": r.get("title", ""), "snippet": (r.get("content") or "")[:SNIPPET_CHARS]}
                            for r in data.get("results", [])]}
