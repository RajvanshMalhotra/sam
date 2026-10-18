"""A personal "Hey Sam": the test page records the user saying it ~10 times plus 30 s of ordinary talk, and
infra/hpc/oww/personal.py (openWakeWord's venv, on the HPC) trains a small check on their voice. The page then
wakes on the shared model (anyone) or the personal check (them). Recordings stay in var/wake/<user>/ so it can
be retrained; forget() deletes them and the model.
"""
import asyncio
import json
import logging
import re
import shutil
import wave
from pathlib import Path

log = logging.getLogger(__name__)
MIN_CLIPS, MAX_CLIPS = 5, 20
MAX_CLIP_S, MAX_TALK_S = 4.0, 60.0
TRAIN_TIMEOUT_S = 900


def _user_dir_name(user_id: str) -> str:
    return re.sub(r"[^a-z0-9_-]", "", user_id.lower())[:40] or "driver"


def _write_wav(path: Path, pcm: bytes) -> None:
    with wave.open(str(path), "wb") as f:
        f.setnchannels(1), f.setsampwidth(2), f.setframerate(16000)
        f.writeframes(pcm)


class PersonalWake:
    def __init__(self, root: Path, *, python: str, script: Path, workdir: Path, extra_negatives: Path | None = None):
        self._root, self._python, self._script, self._workdir = Path(root), python, Path(script), Path(workdir)
        self._extra = extra_negatives
        self._tasks: dict[str, asyncio.Task] = {}

    def _dir(self, user_id: str) -> Path:
        return self._root / _user_dir_name(user_id)

    def status(self, user_id: str) -> tuple[str, dict | None]:
        d = self._dir(user_id)
        task = self._tasks.get(d.name)
        if task and not task.done():
            return "training", None
        if (d / "personal.json").exists():
            return "ready", json.loads((d / "personal.json").read_text())
        if (d / "failed.txt").exists():
            return "failed", {"error": (d / "failed.txt").read_text()[-500:]}
        return "none", None

    async def enroll(self, user_id: str, positives: list[bytes], talk: bytes, near: list[bytes] = ()) -> None:
        if not MIN_CLIPS <= len(positives) <= MAX_CLIPS:
            raise ValueError(f"need {MIN_CLIPS}-{MAX_CLIPS} recordings of 'Hey Sam'")
        if any(not 0 < len(p) <= MAX_CLIP_S * 32000 for p in [*positives, *near]) or not 0 < len(talk) <= MAX_TALK_S * 32000:
            raise ValueError("recordings too long or empty")
        d = self._dir(user_id)
        if d.name in self._tasks and not self._tasks[d.name].done():
            raise ValueError("already training")
        shutil.rmtree(d, ignore_errors=True)
        d.mkdir(parents=True)
        for i, p in enumerate(positives, 1):
            _write_wav(d / f"pos_{i}.wav", p[: len(p) // 2 * 2])
        _write_wav(d / "neg_1.wav", talk[: len(talk) // 2 * 2])
        for i, p in enumerate(near[:10], 1):            # "Hey Shyam", "Sameer"... in their voice: must not wake Sam
            _write_wav(d / f"neg_near_{i}.wav", p[: len(p) // 2 * 2])
        self._tasks[d.name] = asyncio.create_task(self._train(d))

    async def _train(self, d: Path) -> None:
        args = [self._python, str(self._script), str(d.resolve()), str((d / "personal.json.tmp").resolve())]
        if self._extra and self._extra.is_dir():
            args += ["--extra-neg", str(self._extra.resolve())]
        proc = await asyncio.create_subprocess_exec(*args, cwd=self._workdir, stdout=asyncio.subprocess.PIPE,
                                                    stderr=asyncio.subprocess.STDOUT)
        try:
            out, _ = await asyncio.wait_for(proc.communicate(), TRAIN_TIMEOUT_S)
        except TimeoutError:
            proc.kill()
            out = b"training took too long"
        text = out.decode(errors="replace")
        if proc.returncode == 0 and (d / "personal.json.tmp").exists():
            (d / "personal.json.tmp").replace(d / "personal.json")
            log.info("personal wake model trained for %s", d.name)
        else:
            (d / "failed.txt").write_text(text)
            log.warning("personal wake training failed for %s: %s", d.name, text[-300:])

    def forget(self, user_id: str) -> None:
        shutil.rmtree(self._dir(user_id), ignore_errors=True)


# "Teach Sam your voice" kept whatever was said between pauses: all 10 of one user's "Hey Sam"s were bits of a
# conversation ("toh sam is like you know", "matlab beech mein"), and the voice check learned that (2026-10-18).
_HEY_SAM = re.compile(r"^\W*(?:(?:hey|he|hay|hi|hai|ay|a|e|हे|है|ऐ)\W*)?(?:sam|saam|sem|सैम|साम|सेम)\W*$", re.I)


def sounds_like_hey_sam(heard: str) -> bool:
    """What speech-to-text made of a clip meant to be "Hey Sam": "hey sam", "he sam", "हे सैम", "sam"."""
    return bool(_HEY_SAM.match(" ".join(heard.split())))
