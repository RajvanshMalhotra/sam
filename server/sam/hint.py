"""A quick first read of a request by Laya (infra/hpc/laya), handed to Evon as a hint, never an order.

Laya fine-tuned on ~2,500 topic-labelled requests picks the right first tool 53% of the time on its own, well
below Evon (81%), but Evon with Laya's guess as a hint got 88% on real transcripts: about what the keyword overrides
gave (90%), without taking the decision away from the model (2026-10-14). No hint if the service is slow or down.
"""
import logging

import httpx

log = logging.getLogger(__name__)
TOOL_FOR = {"nav": "start_navigation", "places": "find_places_ahead", "food": "find_food", "sights": "find_places_to_visit",
            "add": "add_stop", "remind": "remind_before_stop", "recall": "what_i_remember", "forget": "forget_memory",
            "status": "trip_status", "mode": "set_mode", "web": "web_search", "none": "none"}


def hint_note(tool: str) -> str:
    what = "answering without a tool" if tool == "none" else f"the {tool} tool"
    return f"A quick first read of this request suggests {what}; use your own judgement."


class ToolHint:
    def __init__(self, http: httpx.AsyncClient | None, url: str, timeout_s: float = 0.3):
        self._http, self._url, self._timeout = http, url.rstrip("/"), timeout_s

    async def guess(self, text: str) -> str | None:
        if not (self._http and self._url):
            return None
        try:
            r = await self._http.post(f"{self._url}/hint", json={"text": text}, timeout=self._timeout)
            r.raise_for_status()
            return TOOL_FOR.get(r.json().get("choice"))
        except (httpx.HTTPError, ValueError) as e:
            log.info("no tool hint: %s", e.__class__.__name__)
            return None
