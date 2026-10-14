"""Has the user finished, or paused mid-thought ("…delhi ja raha hoon toh")?

The word rule (sounds_unfinished) holds a request that ends on toh / aur / jahan…; a fine-tuned MuRIL classifier
(ONNX, full precision: every int8 version moved scores by up to 0.8) adds the holds it is sure about: "mujhe ek", "kya tum mujhe".
Measured on 80 Latin-script Hinglish requests (2026-10-14): rule 38/40 finished answered, 31/40 unfinished held;
rule OR model<0.1 38/40 and 36/40; that plus a sure model (>0.85) overruling weak endings 40/40 and 36/40. Without the model files the rule decides alone.
"""
import asyncio
import logging
import re
from collections.abc import Callable
from pathlib import Path

from sam.turn import sounds_unfinished

log = logging.getLogger(__name__)
HOLD_BELOW = 0.1
# "…shimla mein?" is a whole question; "…toh" never ends one. A sure model may overrule the rule on these only.
WEAK_ENDINGS = frozenset({"mein", "ko", "se", "ke", "ka", "ki", "hum", "kya", "woh", "wala", "na", "the", "a", "my", "for",
                          "with", "of", "an", "sa", "ek", "mujhe"})
OVERRULE_ABOVE = 0.85
MAX_TOKENS = 64


def _norm(text: str) -> str:            # as the classifier was trained: lowercase, no punctuation
    return " ".join(re.sub(r"[^\w\s']", " ", text.lower()).split())


class TurnEnd:
    def __init__(self, model_dir: Path | None, scorer: Callable[[str], float] | None = None):
        self._scorer = scorer
        if scorer is None and model_dir and (Path(model_dir) / "model.onnx").exists():
            self._scorer = _OnnxScorer(Path(model_dir))
            log.info("end-of-turn model loaded from %s", model_dir)

    def p_finished(self, text: str) -> float:
        assert self._scorer is not None
        return self._scorer(_norm(text))

    async def unfinished(self, text: str) -> bool:
        rule = sounds_unfinished(text)
        if self._scorer is None:
            return rule
        try:
            p = await asyncio.to_thread(self.p_finished, text)
        except Exception:
            log.exception("end-of-turn model failed; the word rule decides")
            return rule
        words = _norm(text).split()
        if rule and words and words[-1] in WEAK_ENDINGS and p > OVERRULE_ABOVE:
            return False
        return rule or p < HOLD_BELOW


class _OnnxScorer:
    def __init__(self, model_dir: Path):
        import numpy as np
        import onnxruntime as ort
        from tokenizers import Tokenizer

        self._np = np
        self._tok = Tokenizer.from_file(str(model_dir / "tokenizer.json"))
        self._tok.enable_truncation(MAX_TOKENS)
        opts = ort.SessionOptions()
        opts.intra_op_num_threads = 2
        self._session = ort.InferenceSession(str(model_dir / "model.onnx"), opts, providers=["CPUExecutionProvider"])

    def __call__(self, text: str) -> float:
        np = self._np
        enc = self._tok.encode(text)
        feed = {"input_ids": np.array([enc.ids], dtype=np.int64),
                "attention_mask": np.array([enc.attention_mask], dtype=np.int64),
                "token_type_ids": np.array([enc.type_ids], dtype=np.int64)}
        logits = self._session.run(None, feed)[0][0]
        e = np.exp(logits - logits.max())
        return float(e[1] / e.sum())
