"""Does the request leave out what kind of thing they want ("kahin chalein", "bore ho raha hoon")? Then Sam asks.

Evon can't tell this without thinking: asked yes/no it said yes to all or none, and scored vague and clear lines the
same (0.98 vs 0.99); a prompt rule or a worked example got it to ask on 11-17% of vague requests (2026-10-16). A fine-tuned
MuRIL classifier (the end-of-turn model's recipe, ~7k Hinglish lines, the open ones hand-picked) runs in ~15 ms on CPU,
beside the hint, and only a sure "open" makes Sam ask; Evon still writes the question, with what it notices in view.
"""
import asyncio
import logging
from collections.abc import Callable
from pathlib import Path

from sam.endpointing import _OnnxScorer, _norm

log = logging.getLogger(__name__)
ASK_ABOVE = 0.8


class OpenRequest:
    """Two classifiers trained on different data must both be sure: alone, each asked on 3-4% of clear requests
    ("chai kahan milegi", "ghar le chalo", English questions), each a different 3-4%; together about 1.5%, still
    catching 33 of 40 open ones (2026-10-16). model_dirs is a comma-separated list."""

    def __init__(self, model_dirs: str | None, scorer: Callable[[str], float] | None = None, threshold: float = ASK_ABOVE):
        self._scorer, self._threshold = scorer, threshold
        if scorer is None and model_dirs:
            dirs = [Path(d.strip()) for d in model_dirs.split(",") if d.strip()]
            scorers = [_OnnxScorer(d) for d in dirs if (d / "model.onnx").exists()]
            if scorers and len(scorers) == len(dirs):
                self._scorer = lambda text: min(score(text) for score in scorers)
                log.info("open-request models loaded from %s", model_dirs)

    async def is_open(self, text: str) -> bool:
        if self._scorer is None:
            return False
        try:
            p = await asyncio.to_thread(self._scorer, _norm(text))
        except Exception:
            log.exception("open-request model failed; Evon decides alone")
            return False
        return p >= self._threshold
