"""Teaching Sam one person's "Hey Sam": recordings in, a trained personal check out (trained by a separate script)."""
import asyncio
import base64
import json
import sys
import time
import wave

import pytest
from fastapi.testclient import TestClient

from sam.wake import PersonalWake

FAKE_TRAINER = """
import json, sys, pathlib
d = pathlib.Path(sys.argv[1])
assert len(list(d.glob("pos_*.wav"))) == 6 and (d / "neg_1.wav").exists()
assert len(list(d.glob("neg_near_*.wav"))) in (0, 2)
pathlib.Path(sys.argv[2]).write_text(json.dumps({"threshold": 0.8, "coef": [0.1], "stats": {"clips": 6}}))
"""


def pcm(seconds):
    return b"\x10\x00" * int(16000 * seconds)


def wake(tmp_path, trainer=FAKE_TRAINER):
    script = tmp_path / "trainer.py"
    script.write_text(trainer)
    return PersonalWake(tmp_path / "wake", python=sys.executable, script=script, workdir=tmp_path)


async def finished(w, user):
    for _ in range(200):
        state, _ = w.status(user)
        if state != "training":
            return state
        await asyncio.sleep(0.02)
    raise AssertionError("still training")


async def test_recordings_are_saved_as_wav_and_the_model_is_trained(tmp_path):
    w = wake(tmp_path)
    assert w.status("rajvansh")[0] == "none"
    await w.enroll("rajvansh", [pcm(1.2)] * 6, pcm(30), near=[pcm(0.8)] * 2)
    assert w.status("rajvansh")[0] == "training"
    assert (tmp_path / "wake" / "rajvansh" / "neg_near_2.wav").exists()
    assert await finished(w, "rajvansh") == "ready"
    assert w.status("rajvansh")[1]["threshold"] == 0.8
    with wave.open(str(tmp_path / "wake" / "rajvansh" / "pos_1.wav")) as f:
        assert (f.getframerate(), f.getnchannels(), f.getsampwidth(), f.getnframes()) == (16000, 1, 2, 19200)


async def test_a_failed_training_is_reported(tmp_path):
    w = wake(tmp_path, trainer="raise SystemExit('need at least 5')")
    await w.enroll("rajvansh", [pcm(1)] * 6, pcm(30))
    assert await finished(w, "rajvansh") == "failed"


async def test_bad_recordings_are_refused_and_users_are_kept_apart(tmp_path):
    w = wake(tmp_path)
    with pytest.raises(ValueError):
        await w.enroll("rajvansh", [pcm(1)] * 3, pcm(30))          # too few
    with pytest.raises(ValueError):
        await w.enroll("rajvansh", [pcm(6)] * 6, pcm(30))          # not a short phrase
    await w.enroll("../../etc", [pcm(1)] * 6, pcm(30))
    assert (tmp_path / "wake" / "etc").exists() and w.status("rajvansh")[0] == "none"
    await finished(w, "etc")
    w.forget("etc")
    assert w.status("etc")[0] == "none"


def test_the_endpoints_need_the_access_token(tmp_path):
    from sam.adapters.fake import EchoLlm, FakeStt, FakeTts
    from sam.app import Deps, create_app
    from sam.store import MemoryTripStore
    from test_ws import NoMaps
    deps = Deps(stt=FakeStt(), llm=EchoLlm(), tts=FakeTts(), store=MemoryTripStore(), routes=NoMaps(),
                places=NoMaps(), access_token="secret", wake=wake(tmp_path))
    with TestClient(create_app(deps=deps)) as client:
        body = {"user_id": "rajvansh", "positives": [base64.b64encode(pcm(1)).decode()] * 6,
                "talk": base64.b64encode(pcm(30)).decode()}
        assert client.post("/wake/enroll", json=body).status_code == 401
        auth = {"Authorization": f"Bearer {deps.access_token}"}
        assert client.post("/wake/enroll", json=body, headers=auth).status_code == 202
        for _ in range(200):
            r = client.get("/wake/personal", params={"user_id": "rajvansh"}, headers=auth)
            if r.status_code != 202:
                break
            time.sleep(0.05)
        assert r.status_code == 200 and r.json()["threshold"] == 0.8
        assert client.get("/wake/personal", params={"user_id": "rajvansh"}).status_code == 401
        assert client.delete("/wake/personal", params={"user_id": "rajvansh"}, headers=auth).status_code == 204
        assert client.get("/wake/personal", params={"user_id": "rajvansh"}, headers=auth).status_code == 404


@pytest.mark.skipif(not __import__("shutil").which("node"), reason="needs node")
def test_the_page_scores_the_personal_check_exactly_like_python():
    import numpy as np
    import subprocess
    from pathlib import Path
    rng = np.random.default_rng(1)
    m = {"threshold": 0.7, "bias": -0.3, "mean": rng.normal(0, 1, 1536).tolist(),
         "scale": rng.uniform(0.5, 2, 1536).tolist(), "coef": rng.normal(0, 0.05, 1536).tolist()}
    feats = rng.normal(0, 1, (3, 16, 96))
    z = ((feats.reshape(3, -1) - m["mean"]) / m["scale"]) @ np.array(m["coef"]) + m["bias"]
    want = 1 / (1 + np.exp(-z))
    oww = (Path(__file__).resolve().parents[1] / "sam/web/oww.js").as_uri()
    script = f"""
import {{ PersonalWake }} from "{oww}";
const [m, feats] = JSON.parse(process.argv[1]);
const p = new PersonalWake(m);
console.log(JSON.stringify(feats.map((f) => p.prob(f))));
console.log(JSON.stringify([p.score(0.2, feats[0]), p.score(0.9, feats[0]), p.score(0.2, [])]));
"""
    out = subprocess.run(["node", "--input-type=module", "-e", script, json.dumps([m, feats.tolist()])],
                         capture_output=True, text=True)
    assert out.returncode == 0, out.stderr
    got, scores = (json.loads(line) for line in out.stdout.split())
    assert np.allclose(got, want, atol=1e-5)
    p0 = want[0]
    w = 0.4                                          # the page's wake threshold: the personal one lands on it
    expected = max(0.2, w * p0 / 0.7 if p0 < 0.7 else w + (1 - w) * (p0 - 0.7) / 0.3)
    assert scores[0] == pytest.approx(expected, abs=1e-5) and scores[1] == pytest.approx(max(0.9, expected), abs=1e-5)
    assert scores[2] == 0.2


def test_only_a_clip_that_says_hey_sam_counts():
    # all 10 of one user's enrolled "Hey Sam"s were bits of a conversation (2026-10-18)
    from sam.wake import sounds_like_hey_sam
    for heard in ["hey sam", "Hey, Sam!", "he sam", "हे सैम", "sam", "hey saam"]:
        assert sounds_like_hey_sam(heard), heard
    for heard in ["toh sam is like you know", "matlab beech mein", "march", "", "hey shyam", "sameer", "hey same day"]:
        assert not sounds_like_hey_sam(heard), heard
