# Sam: Setup + Voice Core + Navigator + Modes — Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** A Python server and Android app where "Hey Sam, how far's the next petrol pump?" goes phone → server → Evon (+ Google Places tools) → spoken reply over the car speakers, with destination hand-off to Google Maps and Simple/Trip/Date modes.

**Architecture:** Thin Android client (Kotlin) streams 16 kHz PCM after an on-device "Hey Sam" wake word over one WebSocket per trip to a stateless FastAPI server. The server runs STT → Evon LLM with tools (Navigator, modes) → TTS, streaming sentence by sentence, and stores trips in Postgres. Gnani speech (Prisma/Timbre) sits behind adapters; until the API key arrives, fakes stand in and the phone can send typed text (`debug.text`). Evon v3.3 is self-hosted on the HPC's H100 with vLLM (OpenAI-compatible API).

**Tech Stack:** Python 3.12, FastAPI, uvicorn, pydantic v2, httpx, openai (client for vLLM), asyncpg, pytest/pytest-asyncio/respx · Kotlin 2.0.21, AGP 8.7.3, Gradle 8.11.1, OkHttp 4.12, kotlinx-serialization 1.7.3, Porcupine Android · Postgres 16 (Podman) · vLLM ≥ 0.12 serving `gnani/gnani-evon-v3.3-30B-A3B` · Google Routes API + Places API (New).

**Spec:** `docs/specs/2026-10-10-sam-design.md`

## Global Constraints

- Gnani models for all speech and LLM reasoning: Prisma (STT), Timbre (TTS), Evon v3.3 (LLM). Fakes are dev stand-ins only, never in a demo.
- Median end-of-speech → first Sam audio target: under ~1 s. Evon runs with `enable_thinking: false` for chat turns.
- Audio on the wire: PCM signed 16-bit little-endian, 16 000 Hz, mono, 512-sample (1 024-byte) frames (matches Prisma streaming spec).
- Replies are spoken while driving: 1–2 short sentences, key fact first, no lists/markdown/emojis.
- Sam never invents places or distances: road facts come only from tools.
- `add_stop` only after the user has said yes.
- No raw audio is stored anywhere (server or phone).
- Server holds no state between connections beyond Postgres; a trip resumes from Postgres on reconnect.
- All network access to the server requires `SAM_ACCESS_TOKEN` (the server is reachable through a public tunnel).
- Android: minSdk 29, targetSdk/compileSdk 35, package `ai.sam.app`.
- Work split: edit code on the Mac (git source of truth, tiny), run/build everything on the HPC (`fcse_shwetasharma@172.16.0.77`, project at `~/research_1/sam-co-passenger`). Large files (SDKs, caches, model weights, venvs) live under `$SAM_LARGE`.

## Review Focus

1. **No GPS fix yet** (trip just started, tunnel/garage): `find_places_ahead`/`start_navigation` must return a clear `no_gps_fix` result that Sam says plainly, not crash the turn. → tests in Tasks 7 and 8.
2. **Destination not found** ("Hubli" misheard as gibberish): Routes returns no route → Sam says it couldn't find it; no `navigate` action sent. → tests in Tasks 6 and 8.
3. **Malformed tool-call JSON from Evon**: the turn continues with an error tool result instead of raising. → tests in Tasks 9 and 11.
4. **Phone reconnects mid-trip** (tunnel drop): `trip.start` with the same user resumes the open trip (same id, destination kept) and the route is rebuilt on the next GPS fix. → tests in Tasks 12 and 13; client reconnect in Task 17.
5. **Expired utterance** reaching the phone late (after a reconnect): phone drops it instead of playing stale audio. → test in Task 15.

---

## File Map

```
scripts/
  hpc.env.example          # HPC host/user/key/paths (copy to hpc.env, gitignored)
  sync-hpc.sh              # rsync Mac → HPC (code only)
  hpc.sh                   # run a command in the HPC project dir with env loaded
  install-apk.sh           # copy debug APK HPC → Mac, adb install to phone
infra/hpc/
  env.sh                   # exports SAM_LARGE, JAVA_HOME, ANDROID_HOME, GRADLE_USER_HOME, PATH
  bootstrap.sh             # one-time: uv, JDK 17, Android SDK, Gradle, Postgres container
  evon.sbatch              # SLURM job: vLLM serving Evon on the H100
server/
  pyproject.toml
  sam/
    __init__.py
    config.py              # Settings (env SAM_*)
    modes.py               # Mode, ModeFeatures, parse_mode
    protocol.py            # WebSocket message models (phone ↔ server)
    geo.py                 # haversine, polyline encode/decode, route slicing
    adapters/
      __init__.py
      base.py              # SttAdapter, LlmAdapter, TtsAdapter, ToolCall, LlmEvent
      fake.py              # FakeStt, FakeLlm, EchoLlm, FakeTts
      openai_compat.py     # OpenAICompatLlm (Evon via vLLM)
    google_routes.py       # RoutesClient, Route, RouteNotFound
    google_places.py       # PlacesClient, Place, CATEGORY_QUERIES
    navigator.py           # Navigator (route, corridor prefetch, places ahead, stops, status)
    tools.py               # TOOLS specs, ToolBox, ToolOutcome
    persona.py             # system_prompt()
    speech.py              # SentenceSplitter, TurnTimer
    turn.py                # TurnSink, TurnRunner, trim_history
    store.py               # Trip, TripStore, MemoryTripStore, PgTripStore
    schema.sql
    session.py             # Session (one per WebSocket)
    app.py                 # FastAPI app, /health, /ws, Deps
  scripts/bench_llm.py     # Evon latency benchmark
  tests/ ...               # one test file per module
android/
  settings.gradle.kts, build.gradle.kts, gradle.properties, gradle/wrapper/*
  app/build.gradle.kts
  app/src/main/AndroidManifest.xml
  app/src/main/assets/hey-sam_en_android.ppn      # from Picovoice Console (user step)
  app/src/main/res/layout/activity_main.xml
  app/src/main/java/ai/sam/app/
    net/Protocol.kt  net/SamSocket.kt
    audio/EndpointDetector.kt  audio/MicLoop.kt  audio/Player.kt  audio/UtteranceGate.kt
    wake/WakeWord.kt
    core/ListenController.kt  core/SamState.kt
    nav/MapsLauncher.kt
    SamService.kt  MainActivity.kt
  app/src/test/java/ai/sam/app/ ...                # JVM unit tests
```

---

### Task 1: Dev workflow, HPC bootstrap and server skeleton

**Files:**
- Create: `.gitignore`, `scripts/hpc.env.example`, `scripts/sync-hpc.sh`, `scripts/hpc.sh`, `infra/hpc/env.sh`, `infra/hpc/bootstrap.sh`
- Create: `server/pyproject.toml`, `server/sam/__init__.py`, `server/sam/config.py`, `server/sam/app.py`
- Test: `server/tests/test_health.py`

**Interfaces:**
- Produces: `sam.config.Settings` (fields below), `sam.app.create_app(deps: Deps | None = None) -> FastAPI` (Deps added in Task 11; here `create_app()` takes no args), module-level `sam.app.app`.
- Produces: `scripts/hpc.sh "<cmd>"` runs `<cmd>` in `~/research_1/sam-co-passenger` on the HPC with `infra/hpc/env.sh` sourced.

- [ ] **Step 1: Write `.gitignore`**

```gitignore
scripts/hpc.env
.env
server/.venv/
**/__pycache__/
.pytest_cache/
android/.gradle/
android/local.properties
**/build/
*.apk
```

- [ ] **Step 2: Write `scripts/hpc.env.example`, then copy it to `scripts/hpc.env`**

```bash
HPC_USER=fcse_shwetasharma
HPC_HOST=172.16.0.77
HPC_KEY=~/.ssh/hpc_nopass
HPC_DIR=research_1/sam-co-passenger
```

Run: `cp scripts/hpc.env.example scripts/hpc.env`

- [ ] **Step 3: Write `scripts/sync-hpc.sh` and `scripts/hpc.sh`**

```bash
#!/usr/bin/env bash
# scripts/sync-hpc.sh — push code from the Mac (source of truth) to the HPC mirror.
set -euo pipefail
cd "$(dirname "$0")/.."
source scripts/hpc.env
rsync -a --delete \
  --exclude '.git' --exclude 'scripts/hpc.env' --exclude '.env' \
  --exclude 'server/.venv' --exclude 'android/.gradle' --exclude 'build/' \
  --exclude 'android/local.properties' \
  -e "ssh -i $HPC_KEY -o BatchMode=yes" \
  ./ "$HPC_USER@$HPC_HOST:$HPC_DIR/"
```

```bash
#!/usr/bin/env bash
# scripts/hpc.sh — run a command in the HPC project dir with the HPC env loaded.
set -euo pipefail
cd "$(dirname "$0")/.."
source scripts/hpc.env
ssh -i "$HPC_KEY" -o BatchMode=yes "$HPC_USER@$HPC_HOST" \
  "cd ~/$HPC_DIR && source infra/hpc/env.sh && $*" 2> >(grep -v '^\*\*' >&2)
```

Run: `chmod +x scripts/*.sh`

- [ ] **Step 4: Write `infra/hpc/env.sh`**

```bash
# Sourced on the HPC. SAM_LARGE holds everything big (SDKs, caches, venvs, model weights).
# /home is 99% full and shared; /data/research_1 is used once the admin creates it.
if [ -d /data/research_1 ] && [ -w /data/research_1 ]; then
  export SAM_LARGE=/data/research_1
else
  export SAM_LARGE=/tmp/research_1
fi
export JAVA_HOME="$SAM_LARGE/jdk-17"
export ANDROID_HOME="$SAM_LARGE/android-sdk"
export GRADLE_USER_HOME="$SAM_LARGE/gradle-home"
export UV_CACHE_DIR="$SAM_LARGE/uv-cache"
export HF_HOME="$SAM_LARGE/hf"
export PATH="$HOME/.local/bin:$JAVA_HOME/bin:$ANDROID_HOME/platform-tools:$PATH"
```

- [ ] **Step 5: Write `infra/hpc/bootstrap.sh`** (idempotent; safe to re-run)

```bash
#!/usr/bin/env bash
# One-time HPC setup. Re-running skips anything already installed.
set -euo pipefail
source "$(dirname "$0")/env.sh"
mkdir -p "$SAM_LARGE" && chmod 700 "$SAM_LARGE"
cd "$SAM_LARGE"

# uv (user-local)
command -v uv >/dev/null || curl -LsSf https://astral.sh/uv/install.sh | sh

# JDK 17 (the system java has no javac)
if [ ! -x "$JAVA_HOME/bin/javac" ]; then
  curl -L -o jdk17.tar.gz "https://api.adoptium.net/v3/binary/latest/17/ga/linux/x64/jdk/hotspot/normal/eclipse"
  mkdir -p jdk-17 && tar -xzf jdk17.tar.gz -C jdk-17 --strip-components=1 && rm jdk17.tar.gz
fi

# Android SDK (command-line only)
if [ ! -d "$ANDROID_HOME/platforms/android-35" ]; then
  mkdir -p "$ANDROID_HOME/cmdline-tools"
  curl -L -o clt.zip "https://dl.google.com/android/repository/commandlinetools-linux-11076708_latest.zip"
  unzip -q -o clt.zip -d "$ANDROID_HOME/cmdline-tools" && rm clt.zip
  mv "$ANDROID_HOME/cmdline-tools/cmdline-tools" "$ANDROID_HOME/cmdline-tools/latest"
  yes | "$ANDROID_HOME/cmdline-tools/latest/bin/sdkmanager" --sdk_root="$ANDROID_HOME" --licenses >/dev/null
  "$ANDROID_HOME/cmdline-tools/latest/bin/sdkmanager" --sdk_root="$ANDROID_HOME" \
    "platform-tools" "platforms;android-35" "build-tools;35.0.0"
fi

# Gradle distribution (only used once to generate the wrapper)
if [ ! -x "$SAM_LARGE/gradle-8.11.1/bin/gradle" ]; then
  curl -L -o gradle.zip "https://services.gradle.org/distributions/gradle-8.11.1-bin.zip"
  unzip -q -o gradle.zip -d "$SAM_LARGE" && rm gradle.zip
fi

# Postgres 16 in rootless Podman, bound to localhost only
if ! podman container exists sam-pg; then
  podman run -d --name sam-pg \
    -e POSTGRES_USER=sam -e POSTGRES_PASSWORD=sam -e POSTGRES_DB=sam \
    -p 127.0.0.1:5433:5432 -v sam-pg-data:/var/lib/postgresql/data \
    docker.io/library/postgres:16
fi
podman start sam-pg >/dev/null
echo "bootstrap ok: SAM_LARGE=$SAM_LARGE"
```

Run: `chmod +x infra/hpc/bootstrap.sh`

- [ ] **Step 6: Write `server/pyproject.toml`**

```toml
[project]
name = "sam"
version = "0.1.0"
requires-python = ">=3.12"
dependencies = [
  "fastapi>=0.115",
  "uvicorn[standard]>=0.30",
  "pydantic>=2.8",
  "pydantic-settings>=2.4",
  "httpx>=0.27",
  "openai>=1.50",
  "asyncpg>=0.29",
]

[dependency-groups]
dev = ["pytest>=8", "pytest-asyncio>=0.24", "respx>=0.21"]

[build-system]
requires = ["hatchling"]
build-backend = "hatchling.build"

[tool.hatch.build.targets.wheel]
packages = ["sam"]

[tool.pytest.ini_options]
asyncio_mode = "auto"
markers = [
  "pg: needs the sam-pg Postgres container (run with -m pg)",
  "live: calls real external APIs (run with -m live)",
]
addopts = "-m 'not pg and not live'"
```

- [ ] **Step 7: Write the failing test `server/tests/test_health.py`**

```python
from fastapi.testclient import TestClient

from sam.app import create_app


def test_health_reports_ok():
    client = TestClient(create_app())
    response = client.get("/health")
    assert response.status_code == 200
    assert response.json() == {"ok": True}
```

- [ ] **Step 8: Write `server/sam/__init__.py` (empty), `server/sam/config.py`, `server/sam/app.py`**

```python
# server/sam/config.py
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="SAM_", env_file=".env", extra="ignore")

    access_token: str = "dev-token"
    database_url: str = ""  # empty → in-memory trip store (dev/tests)
    google_maps_api_key: str = ""
    llm_base_url: str = "http://localhost:8000/v1"
    llm_api_key: str = "not-needed"
    llm_model: str = "model"
    use_echo_llm: bool = False
    fake_transcript: str = ""  # dev only: what FakeStt "hears" until Prisma is wired
    corridor_km: float = 50.0
```

```python
# server/sam/app.py
from fastapi import FastAPI


def create_app() -> FastAPI:
    app = FastAPI(title="Sam")

    @app.get("/health")
    async def health() -> dict:
        return {"ok": True}

    return app


app = create_app()
```

- [ ] **Step 9: Bootstrap the HPC, sync, and run the test there**

Run (from the Mac, repo root):
```bash
scripts/hpc.sh "rm -rf .git"          # HPC is a mirror; git lives on the Mac only
scripts/sync-hpc.sh
scripts/hpc.sh "bash infra/hpc/bootstrap.sh"
scripts/hpc.sh "cd server && uv sync && uv run pytest -v"
```
Expected: `bootstrap ok: SAM_LARGE=/tmp/research_1` (or `/data/research_1`), then `test_health_reports_ok PASSED`.

- [ ] **Step 10: Commit**

```bash
git add .gitignore scripts/ infra/ server/
git commit -m "feat: HPC dev workflow and server skeleton"
```

---

### Task 2: Modes

**Files:**
- Create: `server/sam/modes.py`
- Test: `server/tests/test_modes.py`

**Interfaces:**
- Produces: `Mode` (StrEnum: `simple`, `trip`, `date`), `ModeFeatures(trigger_phrases: bool, proactive_suggestions: bool, commentary: bool, persona_hint: str)`, `features(mode: Mode) -> ModeFeatures`, `parse_mode(text: str) -> Mode | None`.

- [ ] **Step 1: Write the failing test**

```python
from sam.modes import Mode, features, parse_mode


def test_simple_mode_is_wake_word_only():
    f = features(Mode.SIMPLE)
    assert (f.trigger_phrases, f.proactive_suggestions, f.commentary) == (False, False, False)


def test_trip_mode_enables_everything():
    f = features(Mode.TRIP)
    assert (f.trigger_phrases, f.proactive_suggestions, f.commentary) == (True, True, True)


def test_date_mode_listens_but_stays_quiet():
    f = features(Mode.DATE)
    assert (f.trigger_phrases, f.proactive_suggestions, f.commentary) == (True, False, False)


def test_every_mode_has_a_persona_hint():
    assert all(features(m).persona_hint for m in Mode)


def test_parse_mode_accepts_names_and_aliases():
    assert parse_mode(" Trip ") is Mode.TRIP
    assert parse_mode("family") is Mode.TRIP
    assert parse_mode("romantic") is Mode.DATE
    assert parse_mode("normal") is Mode.SIMPLE
    assert parse_mode("turbo") is None
```

- [ ] **Step 2: Run to verify failure**

Run: `scripts/sync-hpc.sh && scripts/hpc.sh "cd server && uv run pytest tests/test_modes.py -v"`
Expected: FAIL — `ModuleNotFoundError: No module named 'sam.modes'`

- [ ] **Step 3: Implement `server/sam/modes.py`**

```python
from dataclasses import dataclass
from enum import StrEnum


class Mode(StrEnum):
    SIMPLE = "simple"
    TRIP = "trip"
    DATE = "date"


@dataclass(frozen=True)
class ModeFeatures:
    trigger_phrases: bool
    proactive_suggestions: bool
    commentary: bool
    persona_hint: str


_FEATURES: dict[Mode, ModeFeatures] = {
    Mode.SIMPLE: ModeFeatures(
        False, False, False,
        "Simple mode: answer only what is asked, in one or two short sentences.",
    ),
    Mode.TRIP: ModeFeatures(
        True, True, True,
        "Trip mode: be a warm, friendly co-passenger for everyone in the car, still brief.",
    ),
    Mode.DATE: ModeFeatures(
        True, False, False,
        "Date mode: be nearly invisible. Reply in as few words as possible and never start a conversation.",
    ),
}

_ALIASES: dict[str, Mode] = {
    "simple": Mode.SIMPLE, "normal": Mode.SIMPLE, "quiet": Mode.SIMPLE,
    "trip": Mode.TRIP, "family": Mode.TRIP, "friends": Mode.TRIP,
    "date": Mode.DATE, "romantic": Mode.DATE,
}


def features(mode: Mode) -> ModeFeatures:
    return _FEATURES[mode]


def parse_mode(text: str) -> Mode | None:
    return _ALIASES.get(text.strip().lower())
```

- [ ] **Step 4: Run to verify pass**

Run: `scripts/sync-hpc.sh && scripts/hpc.sh "cd server && uv run pytest tests/test_modes.py -v"`
Expected: 5 passed

- [ ] **Step 5: Commit**

```bash
git add server/sam/modes.py server/tests/test_modes.py
git commit -m "feat: Simple/Trip/Date modes"
```

---

### Task 3: WebSocket protocol models

**Files:**
- Create: `server/sam/protocol.py`
- Test: `server/tests/test_protocol.py`

**Interfaces:**
- Consumes: `Mode` (Task 2).
- Produces (phone → server, JSON text frames, discriminated by `type`): `TripStart(user_id: str, mode: Mode = SIMPLE, destination: str | None)`, `TripEnd`, `Wake` (`event.wake`), `AudioEnd` (`audio.end`), `Context(lat, lng, speed_kmh, heading=0.0, is_parked=False)`, `DebugText(text)`, `SetMode(mode)` (`mode.set`); `parse_phone_message(raw: str) -> PhoneMessage` (raises `pydantic.ValidationError` on bad input). Binary frames phone → server = mic PCM.
- Produces (server → phone): `Priority` (StrEnum `safety|answer|suggestion|commentary`), `NavPoint(lat, lng, label)`, `UtteranceStart(id, priority, expires_at: float | None, text, sample_rate)` (`utterance.start`), `UtteranceEnd(id)` (`utterance.end`), `Navigate(destination: NavPoint, waypoints: list[NavPoint])` (`navigate`), `ModeChanged(mode)` (`mode.changed`), `ErrorMsg(message)` (`error`), `Latency(stages: dict[str, int])` (`debug.latency`). Binary frames between `utterance.start` and `utterance.end` = that utterance's PCM.

- [ ] **Step 1: Write the failing test**

```python
import pytest
from pydantic import ValidationError

from sam.modes import Mode
from sam.protocol import (
    Context, DebugText, Navigate, NavPoint, Priority, TripStart, UtteranceStart,
    parse_phone_message,
)


def test_parses_trip_start_with_defaults():
    msg = parse_phone_message('{"type": "trip.start", "user_id": "u1"}')
    assert isinstance(msg, TripStart)
    assert msg.mode is Mode.SIMPLE and msg.destination is None


def test_parses_context():
    msg = parse_phone_message(
        '{"type": "context", "lat": 12.97, "lng": 77.59, "speed_kmh": 42.5}'
    )
    assert isinstance(msg, Context)
    assert msg.is_parked is False


def test_parses_debug_text_with_hindi():
    msg = parse_phone_message('{"type": "debug.text", "text": "पेट्रोल पंप कितना दूर है"}')
    assert isinstance(msg, DebugText) and msg.text.startswith("पेट्रोल")


def test_rejects_unknown_type():
    with pytest.raises(ValidationError):
        parse_phone_message('{"type": "launch.rockets"}')


def test_rejects_bad_mode():
    with pytest.raises(ValidationError):
        parse_phone_message('{"type": "mode.set", "mode": "turbo"}')


def test_server_messages_serialise_with_type():
    start = UtteranceStart(id="a1", priority=Priority.ANSWER, expires_at=None,
                           text="6 km.", sample_rate=16000)
    assert '"type":"utterance.start"' in start.model_dump_json()
    nav = Navigate(destination=NavPoint(lat=15.36, lng=75.12, label="Hubli"), waypoints=[])
    assert nav.model_dump()["type"] == "navigate"
```

- [ ] **Step 2: Run to verify failure**

Run: `scripts/sync-hpc.sh && scripts/hpc.sh "cd server && uv run pytest tests/test_protocol.py -v"`
Expected: FAIL — `No module named 'sam.protocol'`

- [ ] **Step 3: Implement `server/sam/protocol.py`**

```python
from enum import StrEnum
from typing import Annotated, Literal, Union

from pydantic import BaseModel, Field, TypeAdapter

from sam.modes import Mode


# ---- phone → server -------------------------------------------------------

class TripStart(BaseModel):
    type: Literal["trip.start"] = "trip.start"
    user_id: str = Field(min_length=1, max_length=64)
    mode: Mode = Mode.SIMPLE
    destination: str | None = None


class TripEnd(BaseModel):
    type: Literal["trip.end"] = "trip.end"


class Wake(BaseModel):
    type: Literal["event.wake"] = "event.wake"


class AudioEnd(BaseModel):
    type: Literal["audio.end"] = "audio.end"


class Context(BaseModel):
    type: Literal["context"] = "context"
    lat: float = Field(ge=-90, le=90)
    lng: float = Field(ge=-180, le=180)
    speed_kmh: float = Field(ge=0)
    heading: float = 0.0
    is_parked: bool = False


class DebugText(BaseModel):
    type: Literal["debug.text"] = "debug.text"
    text: str = Field(min_length=1, max_length=500)


class SetMode(BaseModel):
    type: Literal["mode.set"] = "mode.set"
    mode: Mode


PhoneMessage = Annotated[
    Union[TripStart, TripEnd, Wake, AudioEnd, Context, DebugText, SetMode],
    Field(discriminator="type"),
]
_phone_adapter: TypeAdapter[PhoneMessage] = TypeAdapter(PhoneMessage)


def parse_phone_message(raw: str) -> PhoneMessage:
    return _phone_adapter.validate_json(raw)


# ---- server → phone -------------------------------------------------------

class Priority(StrEnum):
    SAFETY = "safety"
    ANSWER = "answer"
    SUGGESTION = "suggestion"
    COMMENTARY = "commentary"


class NavPoint(BaseModel):
    lat: float
    lng: float
    label: str


class UtteranceStart(BaseModel):
    type: Literal["utterance.start"] = "utterance.start"
    id: str
    priority: Priority
    expires_at: float | None  # unix seconds; phone drops the utterance after this
    text: str
    sample_rate: int


class UtteranceEnd(BaseModel):
    type: Literal["utterance.end"] = "utterance.end"
    id: str


class Navigate(BaseModel):
    type: Literal["navigate"] = "navigate"
    destination: NavPoint
    waypoints: list[NavPoint]


class ModeChanged(BaseModel):
    type: Literal["mode.changed"] = "mode.changed"
    mode: Mode


class ErrorMsg(BaseModel):
    type: Literal["error"] = "error"
    message: str


class Latency(BaseModel):
    type: Literal["debug.latency"] = "debug.latency"
    stages: dict[str, int]  # milliseconds since end of user speech
```

- [ ] **Step 4: Run to verify pass**

Run: `scripts/sync-hpc.sh && scripts/hpc.sh "cd server && uv run pytest tests/test_protocol.py -v"`
Expected: 6 passed

- [ ] **Step 5: Commit**

```bash
git add server/sam/protocol.py server/tests/test_protocol.py
git commit -m "feat: phone-server WebSocket protocol models"
```

---

### Task 4: Speech/LLM adapter interfaces and fakes

**Files:**
- Create: `server/sam/adapters/__init__.py` (empty), `server/sam/adapters/base.py`, `server/sam/adapters/fake.py`
- Test: `server/tests/test_fake_adapters.py`

**Interfaces:**
- Produces: `ToolCall(id: str, name: str, arguments: dict)`, `LlmEvent(text: str = "", tool_calls: list[ToolCall] = [])`.
- Produces protocols: `SttAdapter.transcribe(audio: AsyncIterator[bytes], language_hint: str = "hi-IN") -> str`; `LlmAdapter.stream(messages: list[dict], tools: list[dict]) -> AsyncIterator[LlmEvent]` (text deltas as they arrive; tool calls in one final event); `TtsAdapter.sample_rate: int` and `TtsAdapter.synthesize(text: str, language: str = "hi-IN") -> AsyncIterator[bytes]` (PCM16 mono chunks).
- Produces fakes: `FakeStt(transcript="")`, `FakeLlm(replies: list[list[LlmEvent]])` with `.received: list[list[dict]]`, `EchoLlm()` (replies `"Aapne kaha: <last user text>"`), `FakeTts()` (sample_rate 16000, one 200 ms 440 Hz beep per call).

- [ ] **Step 1: Write the failing test**

```python
from sam.adapters.base import LlmEvent, ToolCall
from sam.adapters.fake import EchoLlm, FakeLlm, FakeStt, FakeTts


async def _aiter(items):
    for item in items:
        yield item


async def test_fake_stt_drains_audio_and_returns_transcript():
    stt = FakeStt("petrol pump kitna door hai")
    assert await stt.transcribe(_aiter([b"\x00\x00" * 512] * 3)) == "petrol pump kitna door hai"


async def test_fake_llm_replays_script_and_records_messages():
    llm = FakeLlm([[LlmEvent(text="Hello. "), LlmEvent(text="Bye.")],
                   [LlmEvent(tool_calls=[ToolCall("c1", "trip_status", {})])]])
    first = [e async for e in llm.stream([{"role": "user", "content": "hi"}], [])]
    second = [e async for e in llm.stream([{"role": "user", "content": "again"}], [])]
    assert [e.text for e in first] == ["Hello. ", "Bye."]
    assert second[0].tool_calls[0].name == "trip_status"
    assert llm.received[1][-1]["content"] == "again"


async def test_echo_llm_repeats_last_user_message():
    events = [e async for e in EchoLlm().stream(
        [{"role": "system", "content": "x"}, {"role": "user", "content": "chai"}], [])]
    assert "".join(e.text for e in events) == "Aapne kaha: chai."


async def test_fake_tts_returns_200ms_of_pcm16():
    tts = FakeTts()
    audio = b"".join([c async for c in tts.synthesize("Namaste.")])
    assert tts.sample_rate == 16000
    assert len(audio) == 16000 * 2 // 5  # 0.2 s × 2 bytes per sample
```

- [ ] **Step 2: Run to verify failure**

Run: `scripts/sync-hpc.sh && scripts/hpc.sh "cd server && uv run pytest tests/test_fake_adapters.py -v"`
Expected: FAIL — `No module named 'sam.adapters'`

- [ ] **Step 3: Implement `server/sam/adapters/base.py`**

```python
from collections.abc import AsyncIterator
from dataclasses import dataclass, field
from typing import Any, Protocol


@dataclass
class ToolCall:
    id: str
    name: str
    arguments: dict[str, Any]


@dataclass
class LlmEvent:
    text: str = ""
    tool_calls: list[ToolCall] = field(default_factory=list)


class SttAdapter(Protocol):
    async def transcribe(self, audio: AsyncIterator[bytes], language_hint: str = "hi-IN") -> str: ...


class LlmAdapter(Protocol):
    def stream(self, messages: list[dict[str, Any]], tools: list[dict[str, Any]]) -> AsyncIterator[LlmEvent]: ...


class TtsAdapter(Protocol):
    sample_rate: int

    def synthesize(self, text: str, language: str = "hi-IN") -> AsyncIterator[bytes]: ...
```

- [ ] **Step 4: Implement `server/sam/adapters/fake.py`**

```python
"""Dev/test stand-ins. Never used in a demo: real speech is Gnani Prisma/Timbre."""
import copy
import math
from array import array
from collections.abc import AsyncIterator
from typing import Any

from sam.adapters.base import LlmEvent


class FakeStt:
    def __init__(self, transcript: str = ""):
        self.transcript = transcript

    async def transcribe(self, audio: AsyncIterator[bytes], language_hint: str = "hi-IN") -> str:
        async for _ in audio:
            pass
        return self.transcript


class FakeLlm:
    def __init__(self, replies: list[list[LlmEvent]]):
        self._replies = list(replies)
        self.received: list[list[dict[str, Any]]] = []

    async def stream(self, messages, tools) -> AsyncIterator[LlmEvent]:
        self.received.append(copy.deepcopy(messages))
        for event in self._replies.pop(0):
            yield event


class EchoLlm:
    async def stream(self, messages, tools) -> AsyncIterator[LlmEvent]:
        last_user = next(m["content"] for m in reversed(messages) if m["role"] == "user")
        yield LlmEvent(text=f"Aapne kaha: {last_user}.")


def _beep(sample_rate: int, seconds: float, freq: float = 440.0) -> bytes:
    n = int(sample_rate * seconds)
    samples = array("h", (int(8000 * math.sin(2 * math.pi * freq * i / sample_rate)) for i in range(n)))
    return samples.tobytes()  # little-endian on x86/ARM


class FakeTts:
    sample_rate = 16000

    async def synthesize(self, text: str, language: str = "hi-IN") -> AsyncIterator[bytes]:
        yield _beep(self.sample_rate, 0.2)
```

- [ ] **Step 5: Run to verify pass**

Run: `scripts/sync-hpc.sh && scripts/hpc.sh "cd server && uv run pytest tests/test_fake_adapters.py -v"`
Expected: 4 passed

- [ ] **Step 6: Commit**

```bash
git add server/sam/adapters server/tests/test_fake_adapters.py
git commit -m "feat: speech/LLM adapter interfaces and dev fakes"
```

---

### Task 5: Route geometry

**Files:**
- Create: `server/sam/geo.py`
- Test: `server/tests/test_geo.py`

**Interfaces:**
- Produces: `LatLng = tuple[float, float]`; `haversine_m(a, b) -> float`; `decode_polyline(s) -> list[LatLng]`; `encode_polyline(points) -> str`; `cumulative_m(points) -> list[float]`; `nearest_index(points, p) -> int`; `slice_ahead(points, cum, start_idx, length_m) -> list[LatLng]`; `distance_along_m(points, cum, from_idx, target) -> float` (negative when the target is behind).

- [ ] **Step 1: Write the failing test**

```python
import pytest

from sam.geo import (
    cumulative_m, decode_polyline, distance_along_m, encode_polyline, haversine_m,
    nearest_index, slice_ahead,
)

# Google's documented example polyline
GOOGLE_EXAMPLE = "_p~iF~ps|U_ulLnnqC_mqNvxq`@"
GOOGLE_POINTS = [(38.5, -120.2), (40.7, -120.95), (43.252, -126.453)]

# A straight road north along the equator's meridian: 11 points, ~11.12 km apart
ROAD = [(i / 10, 0.0) for i in range(11)]


def test_one_degree_of_latitude_is_about_111_km():
    assert haversine_m((0.0, 0.0), (1.0, 0.0)) == pytest.approx(111_195, abs=1)


def test_decode_matches_google_example():
    assert decode_polyline(GOOGLE_EXAMPLE) == pytest.approx(GOOGLE_POINTS)


def test_encode_matches_google_example():
    assert encode_polyline(GOOGLE_POINTS) == GOOGLE_EXAMPLE


def test_round_trip_preserves_points_to_5_decimals():
    pts = [(12.97161, 77.59456), (12.29581, 76.63943), (15.36472, 75.12395)]
    assert decode_polyline(encode_polyline(pts)) == pytest.approx(pts)


def test_cumulative_distance_grows_along_road():
    cum = cumulative_m(ROAD)
    assert cum[0] == 0 and cum[-1] == pytest.approx(111_195, abs=2)


def test_nearest_index_snaps_to_closest_vertex():
    assert nearest_index(ROAD, (0.31, 0.001)) == 3


def test_slice_ahead_takes_about_requested_length():
    cum = cumulative_m(ROAD)
    ahead = slice_ahead(ROAD, cum, start_idx=2, length_m=30_000)
    assert ahead[0] == ROAD[2] and ahead[-1] == ROAD[5]  # 3 segments ≈ 33 km ≥ 30 km


def test_slice_ahead_stops_at_route_end():
    cum = cumulative_m(ROAD)
    assert slice_ahead(ROAD, cum, start_idx=9, length_m=50_000) == ROAD[9:]


def test_distance_along_is_negative_for_places_behind():
    cum = cumulative_m(ROAD)
    assert distance_along_m(ROAD, cum, 5, (0.8, 0.0)) == pytest.approx(33_358, abs=5)
    assert distance_along_m(ROAD, cum, 5, (0.2, 0.0)) < 0
```

- [ ] **Step 2: Run to verify failure**

Run: `scripts/sync-hpc.sh && scripts/hpc.sh "cd server && uv run pytest tests/test_geo.py -v"`
Expected: FAIL — `No module named 'sam.geo'`

- [ ] **Step 3: Implement `server/sam/geo.py`**

```python
import math

LatLng = tuple[float, float]
EARTH_RADIUS_M = 6_371_000.0


def haversine_m(a: LatLng, b: LatLng) -> float:
    lat1, lng1, lat2, lng2 = map(math.radians, (a[0], a[1], b[0], b[1]))
    h = math.sin((lat2 - lat1) / 2) ** 2 + math.cos(lat1) * math.cos(lat2) * math.sin((lng2 - lng1) / 2) ** 2
    return 2 * EARTH_RADIUS_M * math.asin(math.sqrt(h))


def decode_polyline(encoded: str) -> list[LatLng]:
    points: list[LatLng] = []
    index, lat, lng = 0, 0, 0
    while index < len(encoded):
        deltas = []
        for _ in range(2):
            shift = result = 0
            while True:
                byte = ord(encoded[index]) - 63
                index += 1
                result |= (byte & 0x1F) << shift
                shift += 5
                if byte < 0x20:
                    break
            deltas.append(~(result >> 1) if result & 1 else result >> 1)
        lat += deltas[0]
        lng += deltas[1]
        points.append((lat / 1e5, lng / 1e5))
    return points


def _encode_value(value: int) -> str:
    value = ~(value << 1) if value < 0 else value << 1
    chars = []
    while value >= 0x20:
        chars.append(chr((0x20 | (value & 0x1F)) + 63))
        value >>= 5
    chars.append(chr(value + 63))
    return "".join(chars)


def encode_polyline(points: list[LatLng]) -> str:
    out, prev_lat, prev_lng = [], 0, 0
    for lat, lng in points:
        ilat, ilng = round(lat * 1e5), round(lng * 1e5)
        out.append(_encode_value(ilat - prev_lat))
        out.append(_encode_value(ilng - prev_lng))
        prev_lat, prev_lng = ilat, ilng
    return "".join(out)


def cumulative_m(points: list[LatLng]) -> list[float]:
    cum = [0.0]
    for a, b in zip(points, points[1:]):
        cum.append(cum[-1] + haversine_m(a, b))
    return cum


def nearest_index(points: list[LatLng], p: LatLng) -> int:
    return min(range(len(points)), key=lambda i: haversine_m(points[i], p))


def slice_ahead(points: list[LatLng], cum: list[float], start_idx: int, length_m: float) -> list[LatLng]:
    end = start_idx
    while end < len(points) - 1 and cum[end] - cum[start_idx] < length_m:
        end += 1
    return points[start_idx:end + 1]


def distance_along_m(points: list[LatLng], cum: list[float], from_idx: int, target: LatLng) -> float:
    return cum[nearest_index(points, target)] - cum[from_idx]
```

- [ ] **Step 4: Run to verify pass**

Run: `scripts/sync-hpc.sh && scripts/hpc.sh "cd server && uv run pytest tests/test_geo.py -v"`
Expected: 9 passed

- [ ] **Step 5: Commit**

```bash
git add server/sam/geo.py server/tests/test_geo.py
git commit -m "feat: polyline and along-route geometry"
```

---

### Task 6: Google Routes and Places clients

**Files:**
- Create: `server/sam/google_routes.py`, `server/sam/google_places.py`
- Test: `server/tests/test_google_clients.py`, `server/tests/test_google_live.py`

**Interfaces:**
- Consumes: `LatLng`, `decode_polyline`, `encode_polyline` (Task 5).
- Produces: `RouteNotFound(Exception)`; `Route(label: str, destination: LatLng, distance_m: int, duration_s: int, points: list[LatLng])`; `RoutesClient(http: httpx.AsyncClient, api_key: str).compute(origin: LatLng, destination_text: str) -> Route`.
- Produces: `Place(id: str, name: str, location: LatLng, rating: float | None, open_now: bool | None)`; `CATEGORY_QUERIES: dict[str, str]` (keys: `fuel, food, coffee, washroom, atm, hospital, mechanic, hotel`); `PlacesClient(http, api_key)` with `search_along(query: str, route_points: list[LatLng], limit: int = 10) -> list[Place]` and `search_near(query: str, center: LatLng, radius_m: float = 10_000, limit: int = 10) -> list[Place]`.

- [ ] **Step 0 (user): create the Google Maps key**

In Google Cloud Console: create project `sam-co-passenger` → enable **Routes API** and **Places API (New)** → Credentials → Create API key → restrict it to those two APIs. Put it in the HPC env file (never in git):
```bash
scripts/hpc.sh "echo 'SAM_GOOGLE_MAPS_API_KEY=<key>' >> server/.env && chmod 600 server/.env"
```

- [ ] **Step 1: Write the failing unit tests `server/tests/test_google_clients.py`**

```python
import json

import httpx
import pytest
import respx

from sam.geo import encode_polyline
from sam.google_places import PLACES_URL, PlacesClient
from sam.google_routes import ROUTES_URL, RouteNotFound, RoutesClient

ROUTE_PTS = [(12.97, 77.59), (12.80, 77.40), (12.30, 76.64)]


@respx.mock
async def test_compute_route_parses_first_route():
    route = respx.post(ROUTES_URL).mock(return_value=httpx.Response(200, json={"routes": [{
        "distanceMeters": 145000, "duration": "10800s",
        "polyline": {"encodedPolyline": encode_polyline(ROUTE_PTS)},
        "legs": [{"endLocation": {"latLng": {"latitude": 12.30, "longitude": 76.64}}}],
    }]}))
    async with httpx.AsyncClient() as http:
        result = await RoutesClient(http, "KEY").compute((12.97, 77.59), "Mysuru")
    sent = route.calls.last.request
    assert sent.headers["X-Goog-Api-Key"] == "KEY"
    assert "routes.polyline.encodedPolyline" in sent.headers["X-Goog-FieldMask"]
    body = json.loads(sent.content)
    assert body["destination"] == {"address": "Mysuru"} and body["travelMode"] == "DRIVE"
    assert (result.label, result.distance_m, result.duration_s) == ("Mysuru", 145000, 10800)
    assert result.destination == (12.30, 76.64)
    assert result.points == pytest.approx(ROUTE_PTS)


@respx.mock
async def test_compute_route_with_no_routes_raises_route_not_found():
    respx.post(ROUTES_URL).mock(return_value=httpx.Response(200, json={}))
    async with httpx.AsyncClient() as http:
        with pytest.raises(RouteNotFound):
            await RoutesClient(http, "KEY").compute((12.97, 77.59), "asdfgh")


@respx.mock
async def test_compute_route_bad_address_400_raises_route_not_found():
    respx.post(ROUTES_URL).mock(return_value=httpx.Response(400, json={"error": {"status": "INVALID_ARGUMENT"}}))
    async with httpx.AsyncClient() as http:
        with pytest.raises(RouteNotFound):
            await RoutesClient(http, "KEY").compute((12.97, 77.59), "asdfgh")


PLACES_RESPONSE = {"places": [
    {"id": "p1", "displayName": {"text": "HP Petrol Pump"},
     "location": {"latitude": 12.85, "longitude": 77.45}, "rating": 4.1,
     "currentOpeningHours": {"openNow": True}},
    {"id": "p2", "displayName": {"text": "IOCL"}, "location": {"latitude": 12.5, "longitude": 77.0}},
]}


@respx.mock
async def test_search_along_sends_route_polyline_and_parses_places():
    call = respx.post(PLACES_URL).mock(return_value=httpx.Response(200, json=PLACES_RESPONSE))
    async with httpx.AsyncClient() as http:
        places = await PlacesClient(http, "KEY").search_along("petrol pump", ROUTE_PTS, limit=5)
    body = json.loads(call.calls.last.request.content)
    assert body["textQuery"] == "petrol pump" and body["pageSize"] == 5
    assert body["searchAlongRouteParameters"]["polyline"]["encodedPolyline"] == encode_polyline(ROUTE_PTS)
    assert [p.name for p in places] == ["HP Petrol Pump", "IOCL"]
    assert places[0].open_now is True and places[1].rating is None and places[1].open_now is None


@respx.mock
async def test_search_near_biases_to_circle():
    call = respx.post(PLACES_URL).mock(return_value=httpx.Response(200, json={}))
    async with httpx.AsyncClient() as http:
        places = await PlacesClient(http, "KEY").search_near("cafe", (12.97, 77.59), radius_m=5000)
    body = json.loads(call.calls.last.request.content)
    assert body["locationBias"]["circle"]["radius"] == 5000
    assert places == []
```

- [ ] **Step 2: Run to verify failure**

Run: `scripts/sync-hpc.sh && scripts/hpc.sh "cd server && uv run pytest tests/test_google_clients.py -v"`
Expected: FAIL — `No module named 'sam.google_places'`

- [ ] **Step 3: Implement `server/sam/google_routes.py`**

```python
from dataclasses import dataclass

import httpx

from sam.geo import LatLng, decode_polyline

ROUTES_URL = "https://routes.googleapis.com/directions/v2:computeRoutes"
_FIELD_MASK = "routes.distanceMeters,routes.duration,routes.polyline.encodedPolyline,routes.legs.endLocation"


class RouteNotFound(Exception):
    pass


@dataclass(frozen=True)
class Route:
    label: str
    destination: LatLng
    distance_m: int
    duration_s: int
    points: list[LatLng]


class RoutesClient:
    def __init__(self, http: httpx.AsyncClient, api_key: str):
        self._http = http
        self._key = api_key

    async def compute(self, origin: LatLng, destination_text: str) -> Route:
        body = {
            "origin": {"location": {"latLng": {"latitude": origin[0], "longitude": origin[1]}}},
            "destination": {"address": destination_text},
            "travelMode": "DRIVE",
            "routingPreference": "TRAFFIC_AWARE",
            "languageCode": "en-IN",
            "regionCode": "IN",
        }
        resp = await self._http.post(
            ROUTES_URL, json=body, timeout=8.0,
            headers={"X-Goog-Api-Key": self._key, "X-Goog-FieldMask": _FIELD_MASK},
        )
        if resp.status_code in (400, 404):
            raise RouteNotFound(destination_text)
        resp.raise_for_status()
        routes = resp.json().get("routes") or []
        if not routes:
            raise RouteNotFound(destination_text)
        r = routes[0]
        end = r["legs"][-1]["endLocation"]["latLng"]
        return Route(
            label=destination_text,
            destination=(end["latitude"], end["longitude"]),
            distance_m=int(r["distanceMeters"]),
            duration_s=int(str(r["duration"]).rstrip("s")),
            points=decode_polyline(r["polyline"]["encodedPolyline"]),
        )
```

- [ ] **Step 4: Implement `server/sam/google_places.py`**

```python
from dataclasses import dataclass
from typing import Any

import httpx

from sam.geo import LatLng, encode_polyline

PLACES_URL = "https://places.googleapis.com/v1/places:searchText"
_FIELD_MASK = "places.id,places.displayName,places.location,places.rating,places.currentOpeningHours.openNow"

CATEGORY_QUERIES: dict[str, str] = {
    "fuel": "petrol pump",
    "food": "restaurant dhaba",
    "coffee": "cafe",
    "washroom": "public toilet",
    "atm": "ATM",
    "hospital": "hospital",
    "mechanic": "car repair",
    "hotel": "hotel",
}


@dataclass(frozen=True)
class Place:
    id: str
    name: str
    location: LatLng
    rating: float | None
    open_now: bool | None


class PlacesClient:
    def __init__(self, http: httpx.AsyncClient, api_key: str):
        self._http = http
        self._key = api_key

    async def search_along(self, query: str, route_points: list[LatLng], limit: int = 10) -> list[Place]:
        return await self._search({
            "textQuery": query,
            "pageSize": limit,
            "searchAlongRouteParameters": {"polyline": {"encodedPolyline": encode_polyline(route_points)}},
        })

    async def search_near(self, query: str, center: LatLng, radius_m: float = 10_000, limit: int = 10) -> list[Place]:
        return await self._search({
            "textQuery": query,
            "pageSize": limit,
            "locationBias": {"circle": {
                "center": {"latitude": center[0], "longitude": center[1]}, "radius": radius_m,
            }},
        })

    async def _search(self, body: dict[str, Any]) -> list[Place]:
        body |= {"languageCode": "en", "regionCode": "IN"}
        resp = await self._http.post(
            PLACES_URL, json=body, timeout=8.0,
            headers={"X-Goog-Api-Key": self._key, "X-Goog-FieldMask": _FIELD_MASK},
        )
        resp.raise_for_status()
        return [
            Place(
                id=p["id"],
                name=p.get("displayName", {}).get("text", "Unnamed place"),
                location=(p["location"]["latitude"], p["location"]["longitude"]),
                rating=p.get("rating"),
                open_now=p.get("currentOpeningHours", {}).get("openNow"),
            )
            for p in resp.json().get("places", [])
        ]
```

- [ ] **Step 5: Run to verify pass**

Run: `scripts/sync-hpc.sh && scripts/hpc.sh "cd server && uv run pytest tests/test_google_clients.py -v"`
Expected: 5 passed

- [ ] **Step 6: Write the live check `server/tests/test_google_live.py`** (verifies our request shapes against the real APIs)

```python
import httpx
import pytest

from sam.config import Settings
from sam.google_places import PlacesClient
from sam.google_routes import RoutesClient

pytestmark = pytest.mark.live
BENGALURU = (12.9716, 77.5946)


async def test_real_route_and_places_along_it():
    key = Settings().google_maps_api_key
    assert key, "set SAM_GOOGLE_MAPS_API_KEY in server/.env"
    async with httpx.AsyncClient() as http:
        route = await RoutesClient(http, key).compute(BENGALURU, "Mysuru, Karnataka")
        assert 120_000 < route.distance_m < 180_000
        places = await PlacesClient(http, key).search_along("petrol pump", route.points[:200], limit=5)
    assert places, "expected petrol pumps along Bengaluru–Mysuru"
```

- [ ] **Step 7: Run the live check**

Run: `scripts/sync-hpc.sh && scripts/hpc.sh "cd server && uv run pytest tests/test_google_live.py -m live -v"`
Expected: 1 passed. If it fails with a 400 naming a field, fix the request body to match the error, update the unit test to match, re-run both.

- [ ] **Step 8: Commit**

```bash
git add server/sam/google_routes.py server/sam/google_places.py server/tests/test_google_clients.py server/tests/test_google_live.py
git commit -m "feat: Google Routes and Places (along-route) clients"
```

---

### Task 7: Navigator (route, 50 km corridor, places ahead, stops, status)

**Files:**
- Create: `server/sam/navigator.py`
- Test: `server/tests/test_navigator.py`

**Interfaces:**
- Consumes: Task 5 geometry; `Route`, `RouteNotFound`, `RoutesClient.compute` (Task 6); `Place`, `CATEGORY_QUERIES`, `PlacesClient.search_along/search_near` (Task 6).
- Produces: exceptions `NoGpsFix`, `NoRoute`, `UnknownPlace(KeyError)`; `PlaceAhead(place: Place, km_ahead: float, minutes: int)`; `Navigator(routes, places, corridor_km: float = 50.0)` with:
  - `update_position(pos: LatLng, speed_kmh: float) -> None`
  - `async start(destination_text: str) -> Route` (raises `NoGpsFix`, `RouteNotFound`; clears stops and cache)
  - `async prefetch() -> None` (fetches `fuel, food, coffee, washroom`; one failing category doesn't stop the rest)
  - `async find_ahead(category: str, query: str | None = None, limit: int = 3) -> list[PlaceAhead]` (cached results reused until the car has moved 20 km; only places ahead on the route; without a route, nearest by straight line)
  - `add_stop(place_id: str) -> Place` (raises `NoRoute`, `UnknownPlace`)
  - `status() -> dict` with keys `destination, remaining_km, eta_minutes, stops` (raises `NoRoute`)
  - attributes `route: Route | None`, `stops: list[Place]`

- [ ] **Step 1: Write the failing test**

```python
import pytest

from sam.google_places import Place
from sam.google_routes import Route, RouteNotFound
from sam.navigator import Navigator, NoGpsFix, NoRoute, UnknownPlace

ROAD = [(i / 10, 0.0) for i in range(11)]          # ~111 km straight north
ROUTE = Route(label="Testpur", destination=ROAD[-1], distance_m=111_195, duration_s=5400, points=ROAD)
AHEAD = Place("ahead", "Far Pump", (0.5, 0.0), 4.0, True)
NEAR = Place("near", "Near Pump", (0.3, 0.0), None, None)
BEHIND = Place("behind", "Old Pump", (0.1, 0.0), 3.5, True)


class StubRoutes:
    def __init__(self, route=ROUTE, error=None):
        self.route, self.error, self.calls = route, error, []

    async def compute(self, origin, destination_text):
        self.calls.append(destination_text)
        if self.error:
            raise self.error
        return self.route


class StubPlaces:
    def __init__(self, places=(AHEAD, NEAR, BEHIND), fail_query=None):
        self.places, self.fail_query = list(places), fail_query
        self.along_calls, self.near_calls = [], []

    async def search_along(self, query, route_points, limit=10):
        self.along_calls.append(query)
        if query == self.fail_query:
            raise RuntimeError("boom")
        return self.places

    async def search_near(self, query, center, radius_m=10_000, limit=10):
        self.near_calls.append(query)
        return self.places


async def started(places=None) -> tuple[Navigator, StubPlaces]:
    stub = places or StubPlaces()
    nav = Navigator(StubRoutes(), stub)
    nav.update_position((0.2, 0.0), 70.0)
    await nav.start("Testpur")
    return nav, stub


async def test_start_without_gps_raises():
    with pytest.raises(NoGpsFix):
        await Navigator(StubRoutes(), StubPlaces()).start("Testpur")


async def test_start_propagates_route_not_found():
    nav = Navigator(StubRoutes(error=RouteNotFound("x")), StubPlaces())
    nav.update_position((0.2, 0.0), 0.0)
    with pytest.raises(RouteNotFound):
        await nav.start("x")


async def test_find_ahead_returns_only_places_ahead_sorted_with_eta():
    nav, _ = await started()
    result = await nav.find_ahead("fuel")
    assert [r.place.id for r in result] == ["near", "ahead"]
    assert (result[0].km_ahead, result[0].minutes) == (11.1, 9)
    assert (result[1].km_ahead, result[1].minutes) == (33.4, 27)


async def test_find_ahead_reuses_cache_until_moved_20_km():
    nav, stub = await started()
    await nav.find_ahead("fuel")
    nav.update_position((0.33, 0.0), 70.0)      # snaps to the next vertex, ~11 km further
    await nav.find_ahead("fuel")
    assert stub.along_calls == ["petrol pump"]
    nav.update_position((0.5, 0.0), 70.0)       # ~33 km from the fetch point
    await nav.find_ahead("fuel")
    assert stub.along_calls == ["petrol pump", "petrol pump"]


async def test_specific_query_always_searches():
    nav, stub = await started()
    await nav.find_ahead("food", query="Kamat")
    await nav.find_ahead("food", query="Kamat")
    assert stub.along_calls == ["Kamat", "Kamat"]


async def test_without_route_searches_near_by_straight_line():
    stub = StubPlaces()
    nav = Navigator(StubRoutes(), stub)
    nav.update_position((0.22, 0.0), 0.0)       # near is 0.08°, behind 0.12°, ahead 0.28° away
    result = await nav.find_ahead("fuel")
    assert stub.near_calls == ["petrol pump"]
    assert [r.place.id for r in result] == ["near", "behind", "ahead"]


async def test_prefetch_fills_four_categories_even_if_one_fails():
    nav, stub = await started(StubPlaces(fail_query="cafe"))
    await nav.prefetch()
    assert sorted(stub.along_calls) == sorted(["petrol pump", "restaurant dhaba", "cafe", "public toilet"])
    await nav.find_ahead("fuel")
    assert stub.along_calls.count("petrol pump") == 1   # served from cache


async def test_add_stop_requires_known_place_and_route():
    nav = Navigator(StubRoutes(), StubPlaces())
    with pytest.raises(NoRoute):
        nav.add_stop("ahead")
    nav, _ = await started()
    with pytest.raises(UnknownPlace):
        nav.add_stop("ahead")                # not seen in any search yet
    await nav.find_ahead("fuel")
    assert nav.add_stop("ahead").name == "Far Pump"
    nav.add_stop("ahead")
    assert [s.id for s in nav.stops] == ["ahead"]   # no duplicates


async def test_status_reports_remaining_distance():
    with pytest.raises(NoRoute):
        Navigator(StubRoutes(), StubPlaces()).status()
    nav, _ = await started()
    assert nav.status() == {"destination": "Testpur", "remaining_km": 89, "eta_minutes": 72, "stops": []}
```

- [ ] **Step 2: Run to verify failure**

Run: `scripts/sync-hpc.sh && scripts/hpc.sh "cd server && uv run pytest tests/test_navigator.py -v"`
Expected: FAIL — `No module named 'sam.navigator'`

- [ ] **Step 3: Implement `server/sam/navigator.py`**

```python
import asyncio
import logging
from dataclasses import dataclass

from sam.geo import (
    LatLng, cumulative_m, distance_along_m, haversine_m, nearest_index, slice_ahead,
)
from sam.google_places import CATEGORY_QUERIES, Place, PlacesClient
from sam.google_routes import Route, RoutesClient

log = logging.getLogger(__name__)

PREFETCH_CATEGORIES = ("fuel", "food", "coffee", "washroom")
REFRESH_AFTER_M = 20_000
DEFAULT_SPEED_KMH = 40.0


class NoGpsFix(Exception):
    pass


class NoRoute(Exception):
    pass


class UnknownPlace(KeyError):
    pass


@dataclass(frozen=True)
class PlaceAhead:
    place: Place
    km_ahead: float
    minutes: int


class Navigator:
    def __init__(self, routes: RoutesClient, places: PlacesClient, corridor_km: float = 50.0):
        self._routes = routes
        self._places = places
        self._corridor_m = corridor_km * 1000
        self.route: Route | None = None
        self.position: LatLng | None = None
        self.speed_kmh = 0.0
        self.stops: list[Place] = []
        self._cum: list[float] = []
        self._cache: dict[str, tuple[float, list[Place]]] = {}  # category → (route metre mark at fetch, places)
        self._known: dict[str, Place] = {}

    def update_position(self, pos: LatLng, speed_kmh: float) -> None:
        self.position = pos
        self.speed_kmh = speed_kmh

    def _require_position(self) -> LatLng:
        if self.position is None:
            raise NoGpsFix()
        return self.position

    async def start(self, destination_text: str) -> Route:
        origin = self._require_position()
        route = await self._routes.compute(origin, destination_text)
        self.route = route
        self._cum = cumulative_m(route.points)
        self._cache.clear()
        self.stops.clear()
        return route

    def _route_idx(self) -> int:
        return nearest_index(self.route.points, self._require_position())

    def _avg_speed_kmh(self) -> float:
        if self.route and self.route.duration_s > 0:
            return max(20.0, self.route.distance_m / self.route.duration_s * 3.6)
        return DEFAULT_SPEED_KMH

    async def prefetch(self) -> None:
        results = await asyncio.gather(*(self._fetch(c) for c in PREFETCH_CATEGORIES), return_exceptions=True)
        for category, result in zip(PREFETCH_CATEGORIES, results):
            if isinstance(result, Exception):
                log.warning("prefetch %s failed: %s", category, result)

    async def _fetch(self, category: str, query: str | None = None) -> list[Place]:
        pos = self._require_position()
        text = query or CATEGORY_QUERIES[category]
        if self.route:
            idx = self._route_idx()
            ahead = slice_ahead(self.route.points, self._cum, idx, self._corridor_m)
            places = await self._places.search_along(text, ahead)
            mark = self._cum[idx]
        else:
            places = await self._places.search_near(text, pos)
            mark = 0.0
        if query is None:
            self._cache[category] = (mark, places)
        for p in places:
            self._known[p.id] = p
        return places

    async def find_ahead(self, category: str, query: str | None = None, limit: int = 3) -> list[PlaceAhead]:
        self._require_position()
        cached = self._cache.get(category) if query is None else None
        if cached and self.route and self._cum[self._route_idx()] - cached[0] < REFRESH_AFTER_M:
            places = cached[1]
        else:
            places = await self._fetch(category, query)
        return self._rank(places, limit)

    def _rank(self, places: list[Place], limit: int) -> list[PlaceAhead]:
        if self.route:
            idx = self._route_idx()
            scored = [(distance_along_m(self.route.points, self._cum, idx, p.location), p) for p in places]
            scored = [(d, p) for d, p in scored if d >= 0]
        else:
            pos = self._require_position()
            scored = [(haversine_m(pos, p.location), p) for p in places]
        scored.sort(key=lambda dp: dp[0])
        speed = self._avg_speed_kmh()
        return [
            PlaceAhead(place=p, km_ahead=round(d / 1000, 1), minutes=max(1, round(d / 1000 / speed * 60)))
            for d, p in scored[:limit]
        ]

    def add_stop(self, place_id: str) -> Place:
        if self.route is None:
            raise NoRoute()
        if place_id not in self._known:
            raise UnknownPlace(place_id)
        place = self._known[place_id]
        if place not in self.stops:
            self.stops.append(place)
        return place

    def status(self) -> dict:
        if self.route is None:
            raise NoRoute()
        remaining_m = self._cum[-1] - self._cum[self._route_idx()]
        return {
            "destination": self.route.label,
            "remaining_km": round(remaining_m / 1000),
            "eta_minutes": round(remaining_m / 1000 / self._avg_speed_kmh() * 60),
            "stops": [s.name for s in self.stops],
        }
```

- [ ] **Step 4: Run to verify pass**

Run: `scripts/sync-hpc.sh && scripts/hpc.sh "cd server && uv run pytest tests/test_navigator.py -v"`
Expected: 9 passed. (Status check: from (0.2, 0) 8 segments remain ≈ 88.96 km → 89 km; at 74.13 km/h avg → 72 min.)

- [ ] **Step 5: Commit**

```bash
git add server/sam/navigator.py server/tests/test_navigator.py
git commit -m "feat: Navigator with 50 km corridor cache and stops"
```

---

### Task 8: Tools for the LLM (ToolBox)

**Files:**
- Create: `server/sam/tools.py`
- Test: `server/tests/test_tools.py`

**Interfaces:**
- Consumes: `ToolCall` (Task 4); `Navigator`, `NoGpsFix`, `NoRoute`, `UnknownPlace`, `PlaceAhead` (Task 7); `RouteNotFound` (Task 6); `CATEGORY_QUERIES` (Task 6); `Mode`, `parse_mode` (Task 2); `Navigate`, `NavPoint` (Task 3).
- Produces: `TOOLS: list[dict]` (OpenAI function-tool specs: `start_navigation`, `find_places_ahead`, `add_stop`, `trip_status`, `set_mode`); `SLOW_TOOLS: frozenset[str]`; `ToolOutcome(result: dict, navigate: Navigate | None = None, mode: Mode | None = None)`; `ToolBox(navigator, spawn=asyncio.create_task).run(call: ToolCall) -> ToolOutcome` — never raises for tool/user errors; returns `{"error": <code>}` with codes `invalid_arguments, unknown_tool, no_gps_fix, destination_not_found, no_active_route, unknown_place_id, unknown_category, unknown_mode, maps_unavailable`.

- [ ] **Step 1: Write the failing test**

```python
import httpx

from sam.adapters.base import ToolCall
from sam.google_places import Place
from sam.google_routes import Route, RouteNotFound
from sam.modes import Mode
from sam.navigator import Navigator, NoGpsFix, NoRoute, PlaceAhead
from sam.tools import TOOLS, ToolBox

ROAD = [(i / 10, 0.0) for i in range(11)]
ROUTE = Route("Hubli", (1.0, 0.0), 111_195, 5400, ROAD)
PUMP = Place("p1", "HP Pump", (0.5, 0.0), 4.2, True)


class StubNavigator:
    """Implements the slice of Navigator that ToolBox uses."""
    def __init__(self, error=None):
        self.error, self.route, self.stops, self.prefetched = error, None, [], 0

    async def start(self, destination_text):
        if self.error:
            raise self.error
        self.route = ROUTE
        return ROUTE

    async def prefetch(self):
        self.prefetched += 1

    async def find_ahead(self, category, query=None, limit=3):
        if self.error:
            raise self.error
        return [PlaceAhead(PUMP, 33.4, 27)]

    def add_stop(self, place_id):
        if self.route is None:
            raise NoRoute()
        self.stops.append(PUMP)
        return PUMP

    def status(self):
        if self.route is None:
            raise NoRoute()
        return {"destination": "Hubli", "remaining_km": 89, "eta_minutes": 72, "stops": []}


def box(nav):
    spawned = []
    return ToolBox(nav, spawn=lambda coro: spawned.append(coro)), spawned


def call(name, **args):
    return ToolCall(id="c1", name=name, arguments=args)


def test_tool_specs_are_well_formed():
    names = {t["function"]["name"] for t in TOOLS}
    assert names == {"start_navigation", "find_places_ahead", "add_stop", "trip_status", "set_mode"}
    assert all(t["type"] == "function" and "parameters" in t["function"] for t in TOOLS)


async def test_start_navigation_returns_summary_navigate_action_and_prefetches():
    toolbox, spawned = box(StubNavigator())
    out = await toolbox.run(call("start_navigation", destination="Hubli"))
    assert out.result == {"destination": "Hubli", "distance_km": 111, "duration_minutes": 90}
    assert out.navigate.destination.label == "Hubli" and out.navigate.waypoints == []
    assert len(spawned) == 1
    for coro in spawned:
        coro.close()


async def test_no_gps_fix_becomes_error_result():
    toolbox, _ = box(StubNavigator(error=NoGpsFix()))
    out = await toolbox.run(call("find_places_ahead", category="fuel"))
    assert out.result["error"] == "no_gps_fix" and out.navigate is None


async def test_destination_not_found_sends_no_navigation():
    toolbox, spawned = box(StubNavigator(error=RouteNotFound("xyz")))
    out = await toolbox.run(call("start_navigation", destination="xyz"))
    assert out.result["error"] == "destination_not_found"
    assert out.navigate is None and spawned == []


async def test_maps_outage_becomes_error_result():
    toolbox, _ = box(StubNavigator(error=httpx.ConnectError("down")))
    out = await toolbox.run(call("find_places_ahead", category="fuel"))
    assert out.result["error"] == "maps_unavailable"


async def test_find_places_lists_ids_for_follow_up_add_stop():
    toolbox, _ = box(StubNavigator())
    out = await toolbox.run(call("find_places_ahead", category="fuel"))
    assert out.result["places"][0] == {
        "place_id": "p1", "name": "HP Pump", "km_ahead": 33.4, "minutes": 27, "open_now": True, "rating": 4.2,
    }


async def test_unknown_category_is_rejected():
    toolbox, _ = box(StubNavigator())
    out = await toolbox.run(call("find_places_ahead", category="spaceport"))
    assert out.result["error"] == "unknown_category"


async def test_add_stop_returns_navigate_with_waypoint():
    nav = StubNavigator()
    toolbox, spawned = box(nav)
    await toolbox.run(call("start_navigation", destination="Hubli"))
    for coro in spawned:
        coro.close()
    out = await toolbox.run(call("add_stop", place_id="p1"))
    assert out.result == {"added": "HP Pump"}
    assert [w.label for w in out.navigate.waypoints] == ["HP Pump"]


async def test_add_stop_without_route_is_error():
    toolbox, _ = box(StubNavigator())
    assert (await toolbox.run(call("add_stop", place_id="p1"))).result["error"] == "no_active_route"


async def test_set_mode_returns_mode():
    toolbox, _ = box(StubNavigator())
    out = await toolbox.run(call("set_mode", mode="date"))
    assert out.mode is Mode.DATE and out.result == {"mode": "date"}
    assert (await toolbox.run(call("set_mode", mode="turbo"))).result["error"] == "unknown_mode"


async def test_bad_arguments_and_unknown_tools_do_not_raise():
    toolbox, _ = box(StubNavigator())
    assert (await toolbox.run(ToolCall("c", "trip_status", {"_invalid_json": "{oops"}))).result["error"] == "invalid_arguments"
    assert (await toolbox.run(call("start_navigation", wrong="x"))).result["error"] == "invalid_arguments"
    assert (await toolbox.run(call("launch_rockets"))).result["error"] == "unknown_tool"
    assert (await toolbox.run(call("__init__"))).result["error"] == "unknown_tool"
```

- [ ] **Step 2: Run to verify failure**

Run: `scripts/sync-hpc.sh && scripts/hpc.sh "cd server && uv run pytest tests/test_tools.py -v"`
Expected: FAIL — `No module named 'sam.tools'`

- [ ] **Step 3: Implement `server/sam/tools.py`**

```python
import asyncio
from collections.abc import Callable, Coroutine
from dataclasses import dataclass
from typing import Any

import httpx

from sam.adapters.base import ToolCall
from sam.google_places import CATEGORY_QUERIES
from sam.google_routes import RouteNotFound
from sam.modes import Mode, parse_mode
from sam.navigator import Navigator, NoGpsFix, NoRoute, UnknownPlace
from sam.protocol import Navigate, NavPoint


def _fn(name: str, description: str, properties: dict, required: list[str]) -> dict:
    return {"type": "function", "function": {
        "name": name, "description": description,
        "parameters": {"type": "object", "properties": properties, "required": required},
    }}


TOOLS: list[dict] = [
    _fn("start_navigation",
        "Start navigation to a destination the user names (city, area or place). Opens Google Maps.",
        {"destination": {"type": "string", "description": "e.g. 'Hubli' or 'Lalbagh, Bengaluru'"}},
        ["destination"]),
    _fn("find_places_ahead",
        "Find places on the road ahead (next 50 km, or nearby if no route). Use for any question about "
        "fuel, food, coffee, washrooms, ATMs, hospitals, mechanics or hotels.",
        {"category": {"type": "string", "enum": sorted(CATEGORY_QUERIES)},
         "query": {"type": "string", "description": "Optional specific name or kind, e.g. 'Kamat' or 'clean washroom'"}},
        ["category"]),
    _fn("add_stop",
        "Add a place from find_places_ahead as a stop on the route. Call only after the user said yes.",
        {"place_id": {"type": "string"}}, ["place_id"]),
    _fn("trip_status", "Distance and time remaining to the destination.", {}, []),
    _fn("set_mode", "Switch Sam's mode when the user asks.",
        {"mode": {"type": "string", "enum": [m.value for m in Mode]}}, ["mode"]),
]

SLOW_TOOLS = frozenset({"start_navigation", "find_places_ahead"})


@dataclass
class ToolOutcome:
    result: dict[str, Any]
    navigate: Navigate | None = None
    mode: Mode | None = None


class ToolBox:
    def __init__(self, navigator: Navigator,
                 spawn: Callable[[Coroutine], Any] = asyncio.create_task):
        self._nav = navigator
        self._spawn = spawn
        self._handlers = {
            "start_navigation": self._start_navigation,
            "find_places_ahead": self._find_places_ahead,
            "add_stop": self._add_stop,
            "trip_status": self._trip_status,
            "set_mode": self._set_mode,
        }

    async def run(self, call: ToolCall) -> ToolOutcome:
        handler = self._handlers.get(call.name)
        if handler is None:
            return ToolOutcome({"error": "unknown_tool"})
        if "_invalid_json" in call.arguments:
            return ToolOutcome({"error": "invalid_arguments"})
        try:
            return await handler(**call.arguments)
        except TypeError:
            return ToolOutcome({"error": "invalid_arguments"})
        except NoGpsFix:
            return ToolOutcome({"error": "no_gps_fix"})
        except RouteNotFound:
            return ToolOutcome({"error": "destination_not_found"})
        except NoRoute:
            return ToolOutcome({"error": "no_active_route"})
        except UnknownPlace:
            return ToolOutcome({"error": "unknown_place_id"})
        except httpx.HTTPError:
            return ToolOutcome({"error": "maps_unavailable"})

    def _navigate(self) -> Navigate:
        route = self._nav.route
        return Navigate(
            destination=NavPoint(lat=route.destination[0], lng=route.destination[1], label=route.label),
            waypoints=[NavPoint(lat=p.location[0], lng=p.location[1], label=p.name) for p in self._nav.stops],
        )

    async def _start_navigation(self, destination: str) -> ToolOutcome:
        route = await self._nav.start(destination)
        self._spawn(self._nav.prefetch())
        return ToolOutcome(
            {"destination": route.label, "distance_km": round(route.distance_m / 1000),
             "duration_minutes": round(route.duration_s / 60)},
            navigate=self._navigate(),
        )

    async def _find_places_ahead(self, category: str, query: str | None = None) -> ToolOutcome:
        if category not in CATEGORY_QUERIES:
            return ToolOutcome({"error": "unknown_category"})
        found = await self._nav.find_ahead(category, query)
        if not found:
            return ToolOutcome({"places": [], "note": "nothing found ahead"})
        return ToolOutcome({"places": [
            {"place_id": a.place.id, "name": a.place.name, "km_ahead": a.km_ahead, "minutes": a.minutes,
             "open_now": a.place.open_now, "rating": a.place.rating}
            for a in found
        ]})

    async def _add_stop(self, place_id: str) -> ToolOutcome:
        place = self._nav.add_stop(place_id)
        return ToolOutcome({"added": place.name}, navigate=self._navigate())

    async def _trip_status(self) -> ToolOutcome:
        return ToolOutcome(self._nav.status())

    async def _set_mode(self, mode: str) -> ToolOutcome:
        parsed = parse_mode(mode)
        if parsed is None:
            return ToolOutcome({"error": "unknown_mode"})
        return ToolOutcome({"mode": parsed.value}, mode=parsed)
```

- [ ] **Step 4: Run to verify pass**

Run: `scripts/sync-hpc.sh && scripts/hpc.sh "cd server && uv run pytest tests/test_tools.py -v"`
Expected: 11 passed

- [ ] **Step 5: Commit**

```bash
git add server/sam/tools.py server/tests/test_tools.py
git commit -m "feat: LLM tools for navigation, places, stops and modes"
```

---

### Task 9: Evon LLM adapter (OpenAI-compatible, streaming, tool calls)

**Files:**
- Create: `server/sam/adapters/openai_compat.py`
- Test: `server/tests/test_openai_compat.py`

**Interfaces:**
- Consumes: `LlmEvent`, `ToolCall` (Task 4).
- Produces: `OpenAICompatLlm(base_url: str, api_key: str, model: str, enable_thinking: bool = False, max_tokens: int = 300)` implementing `LlmAdapter.stream`. Yields text deltas as `LlmEvent(text=...)`; when the model calls tools, yields one final `LlmEvent(tool_calls=[...])`. Unparseable tool arguments become `{"_invalid_json": "<raw>"}` (ToolBox turns that into an error result). Sends `chat_template_kwargs: {"enable_thinking": false}` by default (Evon's reasoning off for low latency).

- [ ] **Step 1: Write the failing test**

```python
import json

import httpx
import respx

from sam.adapters.openai_compat import OpenAICompatLlm

BASE = "http://evon.test/v1"


def sse(*chunks: dict) -> bytes:
    lines = []
    for delta in chunks:
        lines.append("data: " + json.dumps({
            "id": "x", "object": "chat.completion.chunk", "created": 0, "model": "model",
            "choices": [{"index": 0, "delta": delta, "finish_reason": None}],
        }))
    lines.append("data: [DONE]")
    return ("\n\n".join(lines) + "\n\n").encode()


def mock_stream(body: bytes):
    return respx.post(f"{BASE}/chat/completions").mock(
        return_value=httpx.Response(200, headers={"content-type": "text/event-stream"}, content=body))


def llm() -> OpenAICompatLlm:
    return OpenAICompatLlm(base_url=BASE, api_key="k", model="model")


@respx.mock
async def test_streams_text_deltas_and_disables_thinking():
    route = mock_stream(sse({"role": "assistant", "content": "Petrol pump "}, {"content": "6 km par hai."}))
    events = [e async for e in llm().stream([{"role": "user", "content": "petrol?"}], tools=[])]
    assert [e.text for e in events] == ["Petrol pump ", "6 km par hai."]
    body = json.loads(route.calls.last.request.content)
    assert body["stream"] is True
    assert body["chat_template_kwargs"] == {"enable_thinking": False}
    assert "tools" not in body


@respx.mock
async def test_assembles_streamed_tool_call_arguments():
    route = mock_stream(sse(
        {"tool_calls": [{"index": 0, "id": "call_1", "type": "function",
                         "function": {"name": "find_places_ahead", "arguments": ""}}]},
        {"tool_calls": [{"index": 0, "function": {"arguments": '{"category": '}}]},
        {"tool_calls": [{"index": 0, "function": {"arguments": '"fuel"}'}}]},
    ))
    tools = [{"type": "function", "function": {"name": "find_places_ahead", "parameters": {"type": "object"}}}]
    events = [e async for e in llm().stream([{"role": "user", "content": "petrol?"}], tools=tools)]
    calls = events[-1].tool_calls
    assert len(calls) == 1
    assert (calls[0].id, calls[0].name, calls[0].arguments) == ("call_1", "find_places_ahead", {"category": "fuel"})
    assert json.loads(route.calls.last.request.content)["tools"] == tools


@respx.mock
async def test_malformed_tool_arguments_are_flagged_not_raised():
    mock_stream(sse({"tool_calls": [{"index": 0, "id": "c", "type": "function",
                                     "function": {"name": "trip_status", "arguments": "{oops"}}]}))
    events = [e async for e in llm().stream([{"role": "user", "content": "kitna door?"}], tools=[])]
    assert events[-1].tool_calls[0].arguments == {"_invalid_json": "{oops"}
```

- [ ] **Step 2: Run to verify failure**

Run: `scripts/sync-hpc.sh && scripts/hpc.sh "cd server && uv run pytest tests/test_openai_compat.py -v"`
Expected: FAIL — `No module named 'sam.adapters.openai_compat'`

- [ ] **Step 3: Implement `server/sam/adapters/openai_compat.py`**

```python
import json
from collections.abc import AsyncIterator
from typing import Any

from openai import AsyncOpenAI

from sam.adapters.base import LlmEvent, ToolCall


class OpenAICompatLlm:
    """Evon v3.3 behind vLLM/SGLang (or Gnani's hosted endpoint) via the OpenAI chat API."""

    def __init__(self, base_url: str, api_key: str, model: str,
                 enable_thinking: bool = False, max_tokens: int = 300):
        self._client = AsyncOpenAI(base_url=base_url, api_key=api_key, timeout=20.0, max_retries=1)
        self._model = model
        self._enable_thinking = enable_thinking
        self._max_tokens = max_tokens

    async def stream(self, messages: list[dict[str, Any]], tools: list[dict[str, Any]]) -> AsyncIterator[LlmEvent]:
        kwargs: dict[str, Any] = {}
        if tools:
            kwargs["tools"] = tools
        stream = await self._client.chat.completions.create(
            model=self._model,
            messages=messages,
            stream=True,
            temperature=0.6,
            top_p=0.95,
            max_tokens=self._max_tokens,
            extra_body={"chat_template_kwargs": {"enable_thinking": self._enable_thinking}},
            **kwargs,
        )
        partial: dict[int, dict[str, str]] = {}
        async for chunk in stream:
            if not chunk.choices:
                continue
            delta = chunk.choices[0].delta
            if delta.content:
                yield LlmEvent(text=delta.content)
            for tc in delta.tool_calls or []:
                slot = partial.setdefault(tc.index, {"id": "", "name": "", "args": ""})
                if tc.id:
                    slot["id"] = tc.id
                if tc.function and tc.function.name:
                    slot["name"] += tc.function.name
                if tc.function and tc.function.arguments:
                    slot["args"] += tc.function.arguments
        if partial:
            calls = []
            for index in sorted(partial):
                slot = partial[index]
                try:
                    args = json.loads(slot["args"] or "{}")
                    if not isinstance(args, dict):
                        args = {"_invalid_json": slot["args"]}
                except json.JSONDecodeError:
                    args = {"_invalid_json": slot["args"]}
                calls.append(ToolCall(id=slot["id"] or f"call_{index}", name=slot["name"], arguments=args))
            yield LlmEvent(tool_calls=calls)
```

- [ ] **Step 4: Run to verify pass**

Run: `scripts/sync-hpc.sh && scripts/hpc.sh "cd server && uv run pytest tests/test_openai_compat.py -v"`
Expected: 3 passed

- [ ] **Step 5: Commit**

```bash
git add server/sam/adapters/openai_compat.py server/tests/test_openai_compat.py
git commit -m "feat: streaming Evon adapter with tool-call assembly"
```

---

### Task 10: Sentence splitting, turn timer and Sam's persona

**Files:**
- Create: `server/sam/speech.py`, `server/sam/persona.py`
- Test: `server/tests/test_speech.py`, `server/tests/test_persona.py`

**Interfaces:**
- Consumes: `Mode`, `features` (Task 2).
- Produces: `SentenceSplitter(min_chars: int = 8)` with `feed(delta: str) -> list[str]` (complete sentences, ending in `. ! ? ।` followed by whitespace; fragments shorter than `min_chars` are merged into the next sentence) and `flush() -> str | None`; `TurnTimer(clock=time.monotonic)` with `start()`, `mark(stage: str)` (first mark per stage wins, ms since start), `marks: dict[str, int]`.
- Produces: `system_prompt(mode: Mode, now: datetime, trip_summary: str | None) -> str`.

- [ ] **Step 1: Write the failing tests**

```python
# server/tests/test_speech.py
from sam.speech import SentenceSplitter, TurnTimer


def test_emits_sentence_once_followed_by_space():
    s = SentenceSplitter()
    assert s.feed("Petrol pump 6 km par") == []
    assert s.feed(" hai. Left") == ["Petrol pump 6 km par hai."]
    assert s.flush() == "Left"
    assert s.flush() is None


def test_does_not_split_decimals():
    s = SentenceSplitter()
    assert s.feed("Bas 6.5 km aur. ") == ["Bas 6.5 km aur."]


def test_splits_on_devanagari_danda():
    s = SentenceSplitter()
    assert s.feed("पेट्रोल पंप 6 km पर है। बाईं ओर") == ["पेट्रोल पंप 6 km पर है।"]


def test_merges_short_fragments_into_next_sentence():
    s = SentenceSplitter()
    assert s.feed("Haan. Petrol pump 6 km. Aage") == ["Haan. Petrol pump 6 km."]


def test_timer_records_first_mark_in_ms():
    ticks = iter([10.0, 10.25, 10.5, 10.9])
    t = TurnTimer(clock=lambda: next(ticks))
    t.start()
    t.mark("stt_final")
    t.mark("first_audio")
    t.mark("first_audio")
    assert t.marks == {"stt_final": 250, "first_audio": 500}
```

```python
# server/tests/test_persona.py
from datetime import datetime

from sam.modes import Mode, features
from sam.persona import system_prompt

NIGHT = datetime(2026, 10, 12, 21, 30)


def test_prompt_names_sam_and_spoken_style_rules():
    p = system_prompt(Mode.SIMPLE, NIGHT, None)
    assert "You are Sam" in p
    assert "Hinglish" in p
    assert "never invent" in p.lower()
    assert "21:30" in p
    assert "No active route" in p


def test_prompt_includes_mode_hint_and_trip_summary():
    p = system_prompt(Mode.DATE, NIGHT, "Going to Hubli, 89 km left")
    assert features(Mode.DATE).persona_hint in p
    assert "Going to Hubli, 89 km left" in p
```

- [ ] **Step 2: Run to verify failure**

Run: `scripts/sync-hpc.sh && scripts/hpc.sh "cd server && uv run pytest tests/test_speech.py tests/test_persona.py -v"`
Expected: FAIL — `No module named 'sam.speech'`

- [ ] **Step 3: Implement `server/sam/speech.py`**

```python
import re
import time
from collections.abc import Callable

_BOUNDARY = re.compile(r"(?<=[.!?।])\s+")


class SentenceSplitter:
    """Cuts streamed LLM text into speakable sentences as early as possible."""

    def __init__(self, min_chars: int = 8):
        self._min = min_chars
        self._buf = ""

    def feed(self, delta: str) -> list[str]:
        self._buf += delta
        parts = _BOUNDARY.split(self._buf)
        complete, self._buf = parts[:-1], parts[-1]
        out: list[str] = []
        carry = ""
        for part in complete:
            carry = f"{carry} {part.strip()}" if carry else part.strip()
            if len(carry) >= self._min:
                out.append(carry)
                carry = ""
        if carry:
            self._buf = f"{carry} {self._buf}"
        return out

    def flush(self) -> str | None:
        rest, self._buf = self._buf.strip(), ""
        return rest or None


class TurnTimer:
    """Milliseconds from end of user speech to each pipeline stage."""

    def __init__(self, clock: Callable[[], float] = time.monotonic):
        self._clock = clock
        self._t0: float | None = None
        self.marks: dict[str, int] = {}

    def start(self) -> None:
        self._t0 = self._clock()
        self.marks = {}

    def mark(self, stage: str) -> None:
        if self._t0 is not None and stage not in self.marks:
            self.marks[stage] = round((self._clock() - self._t0) * 1000)
```

- [ ] **Step 4: Implement `server/sam/persona.py`**

```python
from datetime import datetime

from sam.modes import Mode, features


def system_prompt(mode: Mode, now: datetime, trip_summary: str | None) -> str:
    return f"""You are Sam, a friendly co-passenger riding in the car with the driver.
Everything you say is spoken aloud while they drive, so:
- Speak Hinglish (Hindi and English mixed, written in Latin script) unless the user speaks another language; then reply in that language.
- Use one or two short sentences. Put the key fact first. Say numbers simply, like "6 km" or "20 minute".
- No lists, markdown, emojis or URLs.
- Use your tools for anything about the road, places, distances, navigation or modes. Never invent places, distances or times.
- If a tool returns an error, say briefly what went wrong (for example "GPS abhi nahi mil raha") without technical words.
- Before calling add_stop, the user must have clearly said yes.
- {features(mode).persona_hint}
Current local time: {now:%H:%M}.
Trip: {trip_summary or "No active route."}"""
```

- [ ] **Step 5: Run to verify pass**

Run: `scripts/sync-hpc.sh && scripts/hpc.sh "cd server && uv run pytest tests/test_speech.py tests/test_persona.py -v"`
Expected: 7 passed

- [ ] **Step 6: Commit**

```bash
git add server/sam/speech.py server/sam/persona.py server/tests/test_speech.py server/tests/test_persona.py
git commit -m "feat: sentence splitter, turn timer and Sam persona"
```

---

### Task 11: Turn runner (LLM ↔ tools loop, streamed sentences)

**Files:**
- Create: `server/sam/turn.py`
- Test: `server/tests/test_turn.py`

**Interfaces:**
- Consumes: `LlmAdapter`, `LlmEvent`, `ToolCall` (Task 4); `FakeLlm` (Task 4, tests); `TOOLS`, `SLOW_TOOLS`, `ToolBox`, `ToolOutcome` (Task 8); `SentenceSplitter`, `TurnTimer` (Task 10); `Priority`, `Navigate`, `NavPoint` (Task 3); `Mode` (Task 2).
- Produces: `TurnSink` protocol — `async speak(text: str, priority: Priority)` (must only enqueue, never wait for playback), `async navigate(action: Navigate)`, `async mode_changed(mode: Mode)`; `FILLER`, `GIVE_UP` strings; `trim_history(history: list[dict], max_messages: int = 20) -> list[dict]` (always starts at a user message); `TurnRunner(llm, toolbox, timer, max_tool_rounds: int = 3).run(system: str, history: list[dict], user_text: str, sink: TurnSink) -> list[dict]` returning the messages to append to history (never ends with dangling `tool_calls`).
- Timer stages marked here: `llm_first_text`, `first_sentence`.

- [ ] **Step 1: Write the failing test**

```python
from sam.adapters.base import LlmEvent, ToolCall
from sam.adapters.fake import FakeLlm
from sam.modes import Mode
from sam.protocol import Navigate, NavPoint, Priority
from sam.speech import TurnTimer
from sam.tools import ToolBox, ToolOutcome
from sam.turn import FILLER, GIVE_UP, TurnRunner, trim_history

NAV = Navigate(destination=NavPoint(lat=15.36, lng=75.12, label="Hubli"), waypoints=[])


class RecordingSink:
    def __init__(self):
        self.spoken, self.navs, self.modes = [], [], []

    async def speak(self, text, priority):
        assert priority is Priority.ANSWER
        self.spoken.append(text)

    async def navigate(self, action):
        self.navs.append(action)

    async def mode_changed(self, mode):
        self.modes.append(mode)


class StubToolBox:
    def __init__(self, outcomes):
        self.outcomes, self.calls = outcomes, []

    async def run(self, call):
        self.calls.append(call.name)
        return self.outcomes[call.name]


def runner(llm, toolbox=None, rounds=3):
    return TurnRunner(llm, toolbox or StubToolBox({}), TurnTimer(), max_tool_rounds=rounds)


async def test_plain_answer_is_spoken_sentence_by_sentence():
    llm = FakeLlm([[LlmEvent(text="Haan, petrol pump 6 km "), LlmEvent(text="par hai. Left side mein.")]])
    sink = RecordingSink()
    new = await runner(llm).run("SYS", [], "petrol pump?", sink)
    assert sink.spoken == ["Haan, petrol pump 6 km par hai.", "Left side mein."]
    assert [m["role"] for m in new] == ["user", "assistant"]
    assert llm.received[0][0] == {"role": "system", "content": "SYS"}


async def test_tool_round_speaks_filler_runs_tool_and_answers():
    llm = FakeLlm([
        [LlmEvent(tool_calls=[ToolCall("c1", "find_places_ahead", {"category": "fuel"})])],
        [LlmEvent(text="HP pump 6 km par hai.")],
    ])
    tools = StubToolBox({"find_places_ahead": ToolOutcome({"places": [{"name": "HP"}]})})
    sink = RecordingSink()
    new = await runner(llm, tools).run("SYS", [], "petrol?", sink)
    assert sink.spoken == [FILLER, "HP pump 6 km par hai."]
    assert [m["role"] for m in new] == ["user", "assistant", "tool", "assistant"]
    assert new[1]["tool_calls"][0]["function"]["name"] == "find_places_ahead"
    assert new[2] == {"role": "tool", "tool_call_id": "c1", "content": '{"places": [{"name": "HP"}]}'}
    assert llm.received[1][-1]["role"] == "tool"


async def test_navigate_and_mode_changes_reach_the_sink():
    llm = FakeLlm([
        [LlmEvent(text="Chalo. "), LlmEvent(tool_calls=[ToolCall("a", "start_navigation", {"destination": "Hubli"}),
                                                        ToolCall("b", "set_mode", {"mode": "trip"})])],
        [LlmEvent(text="Hubli 6 ghante.")],
    ])
    tools = StubToolBox({"start_navigation": ToolOutcome({"ok": 1}, navigate=NAV),
                         "set_mode": ToolOutcome({"mode": "trip"}, mode=Mode.TRIP)})
    sink = RecordingSink()
    await runner(llm, tools).run("SYS", [], "Hubli chalo, trip mode", sink)
    assert sink.navs == [NAV] and sink.modes == [Mode.TRIP]
    assert FILLER not in sink.spoken            # model already said something
    assert sorted(tools.calls) == ["set_mode", "start_navigation"]


async def test_malformed_tool_json_continues_with_error_result():
    llm = FakeLlm([
        [LlmEvent(tool_calls=[ToolCall("c1", "trip_status", {"_invalid_json": "{oops"})])],
        [LlmEvent(text="Maaf kijiye, phir se boliye.")],
    ])
    sink = RecordingSink()
    new = await runner(llm, ToolBox(navigator=None)).run("SYS", [], "kitna door?", sink)
    assert '"invalid_arguments"' in new[2]["content"]
    assert sink.spoken[-1] == "Maaf kijiye, phir se boliye."


async def test_gives_up_after_max_rounds_without_dangling_tool_calls():
    looping = [[LlmEvent(tool_calls=[ToolCall(f"c{i}", "trip_status", {})])] for i in range(3)]
    tools = StubToolBox({"trip_status": ToolOutcome({"remaining_km": 5})})
    sink = RecordingSink()
    new = await runner(FakeLlm(looping), tools, rounds=2).run("SYS", [], "?", sink)
    assert sink.spoken[-1] == GIVE_UP
    assert "tool_calls" not in new[-1]
    assert len(tools.calls) == 2


async def test_timer_marks_llm_and_sentence_stages():
    timer = TurnTimer()
    timer.start()
    await TurnRunner(FakeLlm([[LlmEvent(text="Theek hai, chalte hain.")]]), StubToolBox({}), timer).run(
        "SYS", [], "chalo", RecordingSink())
    assert {"llm_first_text", "first_sentence"} <= set(timer.marks)


def test_trim_history_starts_at_a_user_message():
    history = [
        {"role": "user", "content": "1"}, {"role": "assistant", "content": "", "tool_calls": []},
        {"role": "tool", "tool_call_id": "x", "content": "{}"}, {"role": "assistant", "content": "a"},
        {"role": "user", "content": "2"}, {"role": "assistant", "content": "b"},
    ]
    assert trim_history(history, max_messages=4) == history[4:]
    assert trim_history(history, max_messages=10) == history
```

- [ ] **Step 2: Run to verify failure**

Run: `scripts/sync-hpc.sh && scripts/hpc.sh "cd server && uv run pytest tests/test_turn.py -v"`
Expected: FAIL — `No module named 'sam.turn'`

- [ ] **Step 3: Implement `server/sam/turn.py`**

```python
import asyncio
import json
from typing import Any, Protocol

from sam.adapters.base import LlmAdapter, ToolCall
from sam.modes import Mode
from sam.protocol import Navigate, Priority
from sam.speech import SentenceSplitter, TurnTimer
from sam.tools import SLOW_TOOLS, TOOLS, ToolBox

FILLER = "Ek second, dekhta hoon."
GIVE_UP = "Sorry, abhi nahi ho paaya."


class TurnSink(Protocol):
    async def speak(self, text: str, priority: Priority) -> None: ...
    async def navigate(self, action: Navigate) -> None: ...
    async def mode_changed(self, mode: Mode) -> None: ...


def trim_history(history: list[dict[str, Any]], max_messages: int = 20) -> list[dict[str, Any]]:
    if len(history) <= max_messages:
        return list(history)
    tail = history[-max_messages:]
    for i, message in enumerate(tail):
        if message["role"] == "user":
            return tail[i:]
    return []


def _assistant_message(text: str, calls: list[ToolCall]) -> dict[str, Any]:
    message: dict[str, Any] = {"role": "assistant", "content": text}
    if calls:
        message["tool_calls"] = [
            {"id": c.id, "type": "function",
             "function": {"name": c.name, "arguments": json.dumps(c.arguments, ensure_ascii=False)}}
            for c in calls
        ]
    return message


class TurnRunner:
    def __init__(self, llm: LlmAdapter, toolbox: ToolBox, timer: TurnTimer, max_tool_rounds: int = 3):
        self._llm = llm
        self._toolbox = toolbox
        self._timer = timer
        self._max_rounds = max_tool_rounds

    async def run(self, system: str, history: list[dict[str, Any]], user_text: str,
                  sink: TurnSink) -> list[dict[str, Any]]:
        messages = [{"role": "system", "content": system}, *history, {"role": "user", "content": user_text}]
        new: list[dict[str, Any]] = [messages[-1]]
        for round_no in range(self._max_rounds + 1):
            text, calls = await self._stream_round(messages, sink)
            if calls and round_no == self._max_rounds:
                calls = []  # out of tool budget: drop the calls so history stays valid
                assistant = _assistant_message(text, calls)
                messages.append(assistant)
                new.append(assistant)
                await sink.speak(GIVE_UP, Priority.ANSWER)
                return new
            assistant = _assistant_message(text, calls)
            messages.append(assistant)
            new.append(assistant)
            if not calls:
                return new
            if round_no == 0 and not text and any(c.name in SLOW_TOOLS for c in calls):
                await sink.speak(FILLER, Priority.ANSWER)
            outcomes = await asyncio.gather(*(self._toolbox.run(c) for c in calls))
            for call, outcome in zip(calls, outcomes):
                if outcome.navigate:
                    await sink.navigate(outcome.navigate)
                if outcome.mode:
                    await sink.mode_changed(outcome.mode)
                tool_message = {"role": "tool", "tool_call_id": call.id,
                                "content": json.dumps(outcome.result, ensure_ascii=False)}
                messages.append(tool_message)
                new.append(tool_message)
        return new  # unreachable: the last round always returns above

    async def _stream_round(self, messages: list[dict[str, Any]], sink: TurnSink) -> tuple[str, list[ToolCall]]:
        splitter = SentenceSplitter()
        parts: list[str] = []
        calls: list[ToolCall] = []
        async for event in self._llm.stream(messages, TOOLS):
            if event.text:
                self._timer.mark("llm_first_text")
                parts.append(event.text)
                for sentence in splitter.feed(event.text):
                    self._timer.mark("first_sentence")
                    await sink.speak(sentence, Priority.ANSWER)
            calls.extend(event.tool_calls)
        rest = splitter.flush()
        if rest:
            self._timer.mark("first_sentence")
            await sink.speak(rest, Priority.ANSWER)
        return "".join(parts), calls
```

- [ ] **Step 4: Run to verify pass**

Run: `scripts/sync-hpc.sh && scripts/hpc.sh "cd server && uv run pytest tests/test_turn.py -v"`
Expected: 7 passed

- [ ] **Step 5: Commit**

```bash
git add server/sam/turn.py server/tests/test_turn.py
git commit -m "feat: turn runner with parallel tools and streamed sentences"
```

---

### Task 12: Trip store (Postgres + in-memory)

**Files:**
- Create: `server/sam/schema.sql`, `server/sam/store.py`
- Test: `server/tests/test_store.py`

**Interfaces:**
- Consumes: `Mode` (Task 2).
- Produces: `Trip(id: int, user_id: str, mode: Mode, destination: str | None)`; `TripStore` protocol with `async open_trip(user_id, mode, destination) -> Trip` (resumes the user's open trip if one exists: same id, mode updated, destination kept unless a new one is given), `async set_mode(trip_id, mode)`, `async set_destination(trip_id, destination)`, `async end_trip(trip_id)`; `MemoryTripStore()`; `PgTripStore.connect(dsn: str) -> PgTripStore` (applies `schema.sql`), `PgTripStore.close()`.

- [ ] **Step 1: Write `server/sam/schema.sql`**

```sql
CREATE TABLE IF NOT EXISTS users (
    id          TEXT PRIMARY KEY,
    created_at  TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS trips (
    id          BIGSERIAL PRIMARY KEY,
    user_id     TEXT NOT NULL REFERENCES users(id),
    mode        TEXT NOT NULL,
    destination TEXT,
    started_at  TIMESTAMPTZ NOT NULL DEFAULT now(),
    ended_at    TIMESTAMPTZ
);

CREATE INDEX IF NOT EXISTS trips_open_by_user ON trips (user_id) WHERE ended_at IS NULL;
```

- [ ] **Step 2: Write the failing contract test** (runs against both stores; Postgres only with `-m pg`)

```python
import os

import pytest

from sam.modes import Mode
from sam.store import MemoryTripStore, PgTripStore

DSN = os.environ.get("SAM_DATABASE_URL", "postgresql://sam:sam@localhost:5433/sam")


@pytest.fixture(params=["memory", pytest.param("pg", marks=pytest.mark.pg)])
async def store(request):
    if request.param == "memory":
        yield MemoryTripStore()
        return
    pg = await PgTripStore.connect(DSN)
    async with pg.pool.acquire() as con:
        await con.execute("TRUNCATE trips, users RESTART IDENTITY CASCADE")
    yield pg
    await pg.close()


async def test_open_creates_trip(store):
    trip = await store.open_trip("u1", Mode.TRIP, "Hubli")
    assert (trip.user_id, trip.mode, trip.destination) == ("u1", Mode.TRIP, "Hubli")


async def test_reconnect_resumes_same_trip_and_keeps_destination(store):
    first = await store.open_trip("u1", Mode.SIMPLE, "Hubli")
    again = await store.open_trip("u1", Mode.DATE, None)
    assert again.id == first.id
    assert again.destination == "Hubli" and again.mode is Mode.DATE


async def test_new_trip_after_end(store):
    first = await store.open_trip("u1", Mode.SIMPLE, None)
    await store.end_trip(first.id)
    second = await store.open_trip("u1", Mode.SIMPLE, None)
    assert second.id != first.id and second.destination is None


async def test_mode_and_destination_updates_persist(store):
    trip = await store.open_trip("u1", Mode.SIMPLE, None)
    await store.set_mode(trip.id, Mode.TRIP)
    await store.set_destination(trip.id, "Mysuru")
    resumed = await store.open_trip("u1", Mode.TRIP, None)
    assert (resumed.mode, resumed.destination) == (Mode.TRIP, "Mysuru")


async def test_users_have_separate_trips(store):
    a = await store.open_trip("a", Mode.SIMPLE, None)
    b = await store.open_trip("b", Mode.SIMPLE, None)
    assert a.id != b.id
```

- [ ] **Step 3: Run to verify failure**

Run: `scripts/sync-hpc.sh && scripts/hpc.sh "cd server && uv run pytest tests/test_store.py -v"`
Expected: FAIL — `No module named 'sam.store'`

- [ ] **Step 4: Implement `server/sam/store.py`**

```python
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Protocol

import asyncpg

from sam.modes import Mode

_SCHEMA = (Path(__file__).parent / "schema.sql").read_text()


@dataclass
class Trip:
    id: int
    user_id: str
    mode: Mode
    destination: str | None


class TripStore(Protocol):
    async def open_trip(self, user_id: str, mode: Mode, destination: str | None) -> Trip: ...
    async def set_mode(self, trip_id: int, mode: Mode) -> None: ...
    async def set_destination(self, trip_id: int, destination: str) -> None: ...
    async def end_trip(self, trip_id: int) -> None: ...


class MemoryTripStore:
    def __init__(self):
        self._trips: dict[int, Trip] = {}
        self._open: dict[str, int] = {}
        self._next_id = 1

    async def open_trip(self, user_id: str, mode: Mode, destination: str | None) -> Trip:
        if user_id in self._open:
            trip = self._trips[self._open[user_id]]
            trip.mode = mode
            trip.destination = destination or trip.destination
            return replace(trip)
        trip = Trip(self._next_id, user_id, mode, destination)
        self._next_id += 1
        self._trips[trip.id] = trip
        self._open[user_id] = trip.id
        return replace(trip)

    async def set_mode(self, trip_id: int, mode: Mode) -> None:
        self._trips[trip_id].mode = mode

    async def set_destination(self, trip_id: int, destination: str) -> None:
        self._trips[trip_id].destination = destination

    async def end_trip(self, trip_id: int) -> None:
        trip = self._trips[trip_id]
        self._open.pop(trip.user_id, None)


class PgTripStore:
    def __init__(self, pool: asyncpg.Pool):
        self.pool = pool

    @classmethod
    async def connect(cls, dsn: str) -> "PgTripStore":
        pool = await asyncpg.create_pool(dsn, min_size=1, max_size=5)
        async with pool.acquire() as con:
            await con.execute(_SCHEMA)
        return cls(pool)

    async def close(self) -> None:
        await self.pool.close()

    async def open_trip(self, user_id: str, mode: Mode, destination: str | None) -> Trip:
        async with self.pool.acquire() as con, con.transaction():
            await con.execute("INSERT INTO users (id) VALUES ($1) ON CONFLICT DO NOTHING", user_id)
            row = await con.fetchrow(
                "SELECT id, destination FROM trips WHERE user_id = $1 AND ended_at IS NULL "
                "ORDER BY id DESC LIMIT 1 FOR UPDATE", user_id)
            if row:
                dest = destination or row["destination"]
                await con.execute("UPDATE trips SET mode = $2, destination = $3 WHERE id = $1",
                                  row["id"], mode.value, dest)
                return Trip(row["id"], user_id, mode, dest)
            trip_id = await con.fetchval(
                "INSERT INTO trips (user_id, mode, destination) VALUES ($1, $2, $3) RETURNING id",
                user_id, mode.value, destination)
            return Trip(trip_id, user_id, mode, destination)

    async def set_mode(self, trip_id: int, mode: Mode) -> None:
        await self.pool.execute("UPDATE trips SET mode = $2 WHERE id = $1", trip_id, mode.value)

    async def set_destination(self, trip_id: int, destination: str) -> None:
        await self.pool.execute("UPDATE trips SET destination = $2 WHERE id = $1", trip_id, destination)

    async def end_trip(self, trip_id: int) -> None:
        await self.pool.execute("UPDATE trips SET ended_at = now() WHERE id = $1", trip_id)
```

- [ ] **Step 5: Run memory and Postgres variants**

Run: `scripts/sync-hpc.sh && scripts/hpc.sh "cd server && uv run pytest tests/test_store.py -v && uv run pytest tests/test_store.py -m pg -v"`
Expected: 5 passed (memory), then 5 passed (pg). If pg fails to connect: `scripts/hpc.sh "podman start sam-pg"` and re-run.

- [ ] **Step 6: Commit**

```bash
git add server/sam/schema.sql server/sam/store.py server/tests/test_store.py
git commit -m "feat: trip store with resume-on-reconnect (Postgres + memory)"
```

---

### Task 13: Session and the `/ws` endpoint

**Files:**
- Create: `server/sam/session.py`
- Modify: `server/sam/app.py` (replace whole file)
- Test: `server/tests/test_session.py`, `server/tests/test_ws.py`

**Interfaces:**
- Consumes: everything above — `parse_phone_message` and message models (Task 3), adapters and fakes (Tasks 4, 9), `RoutesClient`, `PlacesClient` (Task 6), `Navigator` (Task 7), `ToolBox` (Task 8), `system_prompt`, `TurnTimer` (Task 10), `TurnRunner`, `trim_history`, `GIVE_UP` (Task 11), `TripStore`, `MemoryTripStore`, `PgTripStore` (Task 12), `Settings` (Task 1).
- Produces: `Session(send_text, send_bytes, *, stt, llm, tts, store, navigator, clock=time.time, now=datetime.now)` with `async handle_text(raw: str)`, `async handle_audio(chunk: bytes)`, `async idle()` (waits for the current turn and all queued speech), `async close()`; attributes `trip`, `mode`, `history`, `timer`. Session implements `TurnSink`.
- Produces: `Deps(stt, llm, tts, store, routes, places, corridor_km=50.0, access_token="dev-token")`; `create_app(deps: Deps | None = None, settings: Settings | None = None) -> FastAPI`; WebSocket at `/ws?token=<SAM_ACCESS_TOKEN>` (bad token → closed before accept).
- Wire behaviour: each spoken sentence → `utterance.start` (expires 30 s after send) + PCM binary frames + `utterance.end`; after a turn's last sentence → `debug.latency`. Timer stages: `stt_final`, `llm_first_text`, `first_sentence`, `first_audio` (ms after `audio.end` or `debug.text`). Empty transcript after a wake → Sam stays silent.

- [ ] **Step 1: Write the failing session test `server/tests/test_session.py`**

```python
import json

from sam.adapters.base import LlmEvent, ToolCall
from sam.adapters.fake import FakeLlm, FakeStt, FakeTts
from sam.google_routes import Route
from sam.modes import Mode
from sam.navigator import Navigator
from sam.session import Session
from sam.store import MemoryTripStore

ROAD = [(i / 10, 0.0) for i in range(11)]
ROUTE = Route("Hubli", (1.0, 0.0), 111_195, 5400, ROAD)


class StubRoutes:
    def __init__(self):
        self.calls = []

    async def compute(self, origin, destination_text):
        self.calls.append(destination_text)
        return ROUTE


class StubPlaces:
    async def search_along(self, query, route_points, limit=10):
        return []

    async def search_near(self, query, center, radius_m=10_000, limit=10):
        return []


class Wire:
    def __init__(self):
        self.frames: list[dict | bytes] = []

    async def text(self, raw: str):
        self.frames.append(json.loads(raw))

    async def binary(self, data: bytes):
        self.frames.append(data)

    def types(self):
        return [f["type"] if isinstance(f, dict) else "<pcm>" for f in self.frames]


def make(llm=None, stt=None, store=None, routes=None):
    wire = Wire()
    session = Session(
        wire.text, wire.binary,
        stt=stt or FakeStt(), llm=llm or FakeLlm([]), tts=FakeTts(),
        store=store or MemoryTripStore(), navigator=Navigator(routes or StubRoutes(), StubPlaces()),
        clock=lambda: 1000.0,
    )
    return session, wire


async def test_trip_start_announces_mode():
    session, wire = make()
    await session.handle_text('{"type": "trip.start", "user_id": "u1", "mode": "trip"}')
    assert wire.frames == [{"type": "mode.changed", "mode": "trip"}]
    await session.close()


async def test_messages_before_trip_start_are_rejected():
    session, wire = make()
    await session.handle_text('{"type": "event.wake"}')
    await session.handle_text("not json")
    assert [f["message"] for f in wire.frames] == ["send trip.start first", "bad_message"]
    await session.close()


async def test_reconnect_resumes_the_same_trip():
    store = MemoryTripStore()
    first, _ = make(store=store)
    await first.handle_text('{"type": "trip.start", "user_id": "u1", "destination": "Hubli"}')
    await first.close()
    second, _ = make(store=store)
    await second.handle_text('{"type": "trip.start", "user_id": "u1"}')
    assert second.trip.id == first.trip.id and second.trip.destination == "Hubli"
    await second.close()


async def test_debug_text_turn_streams_utterance_then_latency():
    session, wire = make(llm=FakeLlm([[LlmEvent(text="Petrol pump 6 km par hai.")]]))
    await session.handle_text('{"type": "trip.start", "user_id": "u1"}')
    await session.handle_text('{"type": "debug.text", "text": "petrol pump?"}')
    await session.idle()
    assert wire.types() == ["mode.changed", "utterance.start", "<pcm>", "utterance.end", "debug.latency"]
    start = wire.frames[1]
    assert (start["text"], start["priority"], start["expires_at"], start["sample_rate"]) == (
        "Petrol pump 6 km par hai.", "answer", 1030.0, 16000)
    assert {"llm_first_text", "first_sentence", "first_audio"} <= set(wire.frames[-1]["stages"])
    assert [m["role"] for m in session.history] == ["user", "assistant"]
    await session.close()


async def test_voice_turn_uses_transcript_and_never_keeps_audio():
    llm = FakeLlm([[LlmEvent(text="Theek hai.")]])
    session, wire = make(llm=llm, stt=FakeStt("chai kahan milegi"))
    await session.handle_text('{"type": "trip.start", "user_id": "u1"}')
    await session.handle_text('{"type": "event.wake"}')
    await session.handle_audio(b"\x01\x00" * 512)
    await session.handle_audio(b"\x01\x00" * 512)
    await session.handle_text('{"type": "audio.end"}')
    await session.idle()
    assert llm.received[0][-1] == {"role": "user", "content": "chai kahan milegi"}
    assert "stt_final" in wire.frames[-1]["stages"]
    assert not any(isinstance(v, (bytes, bytearray)) for v in vars(session).values())
    await session.close()


async def test_empty_transcript_after_wake_stays_silent():
    session, wire = make(stt=FakeStt(""))
    await session.handle_text('{"type": "trip.start", "user_id": "u1"}')
    await session.handle_text('{"type": "event.wake"}')
    await session.handle_text('{"type": "audio.end"}')
    await session.idle()
    assert wire.types() == ["mode.changed"]
    await session.close()


async def test_navigation_is_sent_and_destination_saved():
    store = MemoryTripStore()
    llm = FakeLlm([
        [LlmEvent(text="Chalo, Hubli. "), LlmEvent(tool_calls=[ToolCall("c1", "start_navigation", {"destination": "Hubli"})])],
        [LlmEvent(text="111 km hai.")],
    ])
    session, wire = make(llm=llm, store=store)
    await session.handle_text('{"type": "trip.start", "user_id": "u1"}')
    await session.handle_text('{"type": "context", "lat": 0.2, "lng": 0.0, "speed_kmh": 0}')
    await session.handle_text('{"type": "debug.text", "text": "Hubli chalo"}')
    await session.idle()
    nav = next(f for f in wire.frames if isinstance(f, dict) and f["type"] == "navigate")
    assert nav["destination"]["label"] == "Hubli"
    assert (await store.open_trip("u1", Mode.SIMPLE, None)).destination == "Hubli"
    await session.close()


async def test_resumed_trip_rebuilds_route_on_first_gps_fix():
    store, routes = MemoryTripStore(), StubRoutes()
    await store.open_trip("u1", Mode.SIMPLE, "Hubli")
    session, _ = make(store=store, routes=routes)
    await session.handle_text('{"type": "trip.start", "user_id": "u1"}')
    await session.handle_text('{"type": "context", "lat": 0.2, "lng": 0.0, "speed_kmh": 60}')
    await session.idle()
    await session.handle_text('{"type": "context", "lat": 0.3, "lng": 0.0, "speed_kmh": 60}')
    await session.idle()
    assert routes.calls == ["Hubli"]
    await session.close()
```

- [ ] **Step 2: Run to verify failure**

Run: `scripts/sync-hpc.sh && scripts/hpc.sh "cd server && uv run pytest tests/test_session.py -v"`
Expected: FAIL — `No module named 'sam.session'`

- [ ] **Step 3: Implement `server/sam/session.py`**

```python
import asyncio
import logging
import time
import uuid
from collections.abc import AsyncIterator, Awaitable, Callable, Coroutine
from datetime import datetime

from pydantic import BaseModel, ValidationError

from sam.adapters.base import LlmAdapter, SttAdapter, TtsAdapter
from sam.modes import Mode
from sam.navigator import Navigator
from sam.persona import system_prompt
from sam.protocol import (
    AudioEnd, Context, DebugText, ErrorMsg, Latency, ModeChanged, Navigate, Priority, SetMode,
    TripEnd, TripStart, UtteranceEnd, UtteranceStart, Wake, parse_phone_message,
)
from sam.speech import TurnTimer
from sam.store import Trip, TripStore
from sam.tools import ToolBox
from sam.turn import GIVE_UP, TurnRunner, trim_history

log = logging.getLogger(__name__)

ANSWER_TTL_S = 30.0
_LATENCY_REPORT = object()


class Session:
    """One phone connection. Holds only in-memory turn state; the trip lives in the TripStore."""

    def __init__(self, send_text: Callable[[str], Awaitable[None]], send_bytes: Callable[[bytes], Awaitable[None]],
                 *, stt: SttAdapter, llm: LlmAdapter, tts: TtsAdapter, store: TripStore, navigator: Navigator,
                 clock: Callable[[], float] = time.time, now: Callable[[], datetime] = datetime.now):
        self._send_text, self._send_bytes = send_text, send_bytes
        self._stt, self._tts, self._store, self._nav = stt, tts, store, navigator
        self._clock, self._now = clock, now
        self.trip: Trip | None = None
        self.mode = Mode.SIMPLE
        self.history: list[dict] = []
        self.timer = TurnTimer()
        self._runner = TurnRunner(llm, ToolBox(navigator), self.timer)
        self._audio: asyncio.Queue | None = None
        self._turn: asyncio.Task | None = None
        self._resume: asyncio.Task | None = None
        self._resume_tried = False
        self._speech: asyncio.Queue = asyncio.Queue()
        self._speaker = asyncio.create_task(self._speaker_loop())

    # ---- inbound -------------------------------------------------------------

    async def handle_text(self, raw: str) -> None:
        try:
            msg = parse_phone_message(raw)
        except ValidationError:
            await self._send(ErrorMsg(message="bad_message"))
            return
        if isinstance(msg, TripStart):
            await self._on_trip_start(msg)
        elif self.trip is None:
            await self._send(ErrorMsg(message="send trip.start first"))
        elif isinstance(msg, Wake):
            self._audio = asyncio.Queue()
            self._start_turn(self._listen(self._audio))
        elif isinstance(msg, AudioEnd):
            if self._audio is not None:
                self.timer.start()
                self._audio.put_nowait(None)
                self._audio = None
        elif isinstance(msg, DebugText):
            self.timer.start()
            self._start_turn(self._run_turn(msg.text))
        elif isinstance(msg, Context):
            self._on_context(msg)
        elif isinstance(msg, SetMode):
            await self.mode_changed(msg.mode)
        elif isinstance(msg, TripEnd):
            await self._store.end_trip(self.trip.id)
            self.trip = None

    async def handle_audio(self, chunk: bytes) -> None:
        if self._audio is not None:
            self._audio.put_nowait(chunk)  # streamed to STT, never stored

    async def _on_trip_start(self, msg: TripStart) -> None:
        self.trip = await self._store.open_trip(msg.user_id, msg.mode, msg.destination)
        self.mode = self.trip.mode
        await self._send(ModeChanged(mode=self.mode))

    def _on_context(self, msg: Context) -> None:
        self._nav.update_position((msg.lat, msg.lng), msg.speed_kmh)
        if self.trip.destination and self._nav.route is None and not self._resume_tried:
            self._resume_tried = True
            self._resume = asyncio.create_task(self._resume_route(self.trip.destination))

    async def _resume_route(self, destination: str) -> None:
        try:
            await self._nav.start(destination)
        except Exception:
            log.exception("could not rebuild route to %s", destination)

    # ---- turns ---------------------------------------------------------------

    def _start_turn(self, coro: Coroutine) -> None:
        if self._turn and not self._turn.done():
            self._turn.cancel()           # a new wake interrupts the old turn
            while not self._speech.empty():
                self._speech.get_nowait()
                self._speech.task_done()
        self._turn = asyncio.create_task(coro)

    async def _listen(self, queue: asyncio.Queue) -> None:
        async def chunks() -> AsyncIterator[bytes]:
            while (chunk := await queue.get()) is not None:
                yield chunk

        text = await self._stt.transcribe(chunks())
        self.timer.mark("stt_final")
        if text.strip():
            await self._run_turn(text)

    async def _run_turn(self, text: str) -> None:
        try:
            system = system_prompt(self.mode, self._now(), self._trip_summary())
            new = await self._runner.run(system, trim_history(self.history), text, self)
            self.history = trim_history(self.history + new)
        except asyncio.CancelledError:
            raise
        except Exception:
            log.exception("turn failed")
            await self.speak(GIVE_UP, Priority.ANSWER)
        await self._speech.put(_LATENCY_REPORT)

    def _trip_summary(self) -> str | None:
        if self._nav.route is None:
            return None
        s = self._nav.status()
        stops = f" Stops: {', '.join(s['stops'])}." if s["stops"] else ""
        return f"Going to {s['destination']}, {s['remaining_km']} km and about {s['eta_minutes']} minutes left.{stops}"

    # ---- TurnSink ------------------------------------------------------------

    async def speak(self, text: str, priority: Priority) -> None:
        await self._speech.put((text, priority))

    async def navigate(self, action: Navigate) -> None:
        await self._send(action)
        if self.trip:
            await self._store.set_destination(self.trip.id, action.destination.label)

    async def mode_changed(self, mode: Mode) -> None:
        self.mode = mode
        if self.trip:
            await self._store.set_mode(self.trip.id, mode)
        await self._send(ModeChanged(mode=mode))

    # ---- outbound ------------------------------------------------------------

    async def _speaker_loop(self) -> None:
        while True:
            item = await self._speech.get()
            try:
                if item is _LATENCY_REPORT:
                    if self.timer.marks:
                        log.info("turn latency ms: %s", self.timer.marks)
                        await self._send(Latency(stages=dict(self.timer.marks)))
                    continue
                text, priority = item
                uid = uuid.uuid4().hex[:8]
                await self._send(UtteranceStart(id=uid, priority=priority, expires_at=self._clock() + ANSWER_TTL_S,
                                                text=text, sample_rate=self._tts.sample_rate))
                try:
                    async for chunk in self._tts.synthesize(text):
                        self.timer.mark("first_audio")
                        await self._send_bytes(chunk)
                except Exception:
                    log.exception("tts failed for %r", text)
                await self._send(UtteranceEnd(id=uid))
            except Exception:
                log.exception("speaker failed")  # e.g. socket closed mid-send; keep the loop alive
            finally:
                self._speech.task_done()

    async def _send(self, message: BaseModel) -> None:
        await self._send_text(message.model_dump_json())

    # ---- lifecycle -----------------------------------------------------------

    async def idle(self) -> None:
        for task in (self._turn, self._resume):
            if task:
                await asyncio.gather(task, return_exceptions=True)
        await self._speech.join()

    async def close(self) -> None:
        tasks = [t for t in (self._turn, self._resume, self._speaker) if t]
        for task in tasks:
            task.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)
```

- [ ] **Step 4: Run session tests**

Run: `scripts/sync-hpc.sh && scripts/hpc.sh "cd server && uv run pytest tests/test_session.py -v"`
Expected: 8 passed

- [ ] **Step 5: Write the failing WebSocket test `server/tests/test_ws.py`**

```python
import pytest
from fastapi.testclient import TestClient
from starlette.websockets import WebSocketDisconnect

from sam.adapters.fake import EchoLlm, FakeStt, FakeTts
from sam.app import Deps, create_app
from sam.store import MemoryTripStore


class NoMaps:
    async def compute(self, *a, **k):
        raise AssertionError("not used")

    async def search_along(self, *a, **k):
        return []

    async def search_near(self, *a, **k):
        return []


def client() -> TestClient:
    deps = Deps(stt=FakeStt(), llm=EchoLlm(), tts=FakeTts(), store=MemoryTripStore(),
                routes=NoMaps(), places=NoMaps(), access_token="secret")
    return TestClient(create_app(deps=deps))


def test_rejects_wrong_token():
    with client() as c:
        with pytest.raises(WebSocketDisconnect):
            with c.websocket_connect("/ws?token=wrong") as ws:
                ws.receive_json()


def test_typed_question_gets_spoken_reply():
    with client() as c, c.websocket_connect("/ws?token=secret") as ws:
        ws.send_json({"type": "trip.start", "user_id": "u1"})
        assert ws.receive_json() == {"type": "mode.changed", "mode": "simple"}
        ws.send_json({"type": "debug.text", "text": "chai"})
        start = ws.receive_json()
        assert start["type"] == "utterance.start" and start["text"] == "Aapne kaha: chai."
        assert len(ws.receive_bytes()) == 6400
        assert ws.receive_json()["type"] == "utterance.end"
        assert ws.receive_json()["type"] == "debug.latency"
```

- [ ] **Step 6: Replace `server/sam/app.py`**

```python
import logging
import secrets
from contextlib import asynccontextmanager
from dataclasses import dataclass

import httpx
from fastapi import FastAPI, WebSocket, WebSocketDisconnect

from sam.adapters.base import LlmAdapter, SttAdapter, TtsAdapter
from sam.adapters.fake import EchoLlm, FakeStt, FakeTts
from sam.adapters.openai_compat import OpenAICompatLlm
from sam.config import Settings
from sam.google_places import PlacesClient
from sam.google_routes import RoutesClient
from sam.navigator import Navigator
from sam.session import Session
from sam.store import MemoryTripStore, PgTripStore, TripStore

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")


@dataclass
class Deps:
    stt: SttAdapter
    llm: LlmAdapter
    tts: TtsAdapter
    store: TripStore
    routes: RoutesClient
    places: PlacesClient
    corridor_km: float = 50.0
    access_token: str = "dev-token"


def create_app(deps: Deps | None = None, settings: Settings | None = None) -> FastAPI:
    settings = settings or Settings()

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        if deps is not None:
            app.state.deps = deps
            yield
            return
        async with httpx.AsyncClient() as http:
            store = await PgTripStore.connect(settings.database_url) if settings.database_url else MemoryTripStore()
            llm = EchoLlm() if settings.use_echo_llm else OpenAICompatLlm(
                settings.llm_base_url, settings.llm_api_key, settings.llm_model)
            app.state.deps = Deps(
                stt=FakeStt(settings.fake_transcript),  # replaced by Prisma in the Gnani adapters plan
                llm=llm,
                tts=FakeTts(),   # replaced by Timbre in the Gnani adapters plan
                store=store,
                routes=RoutesClient(http, settings.google_maps_api_key),
                places=PlacesClient(http, settings.google_maps_api_key),
                corridor_km=settings.corridor_km,
                access_token=settings.access_token,
            )
            try:
                yield
            finally:
                if isinstance(store, PgTripStore):
                    await store.close()

    app = FastAPI(title="Sam", lifespan=lifespan)

    @app.get("/health")
    async def health() -> dict:
        return {"ok": True}

    @app.websocket("/ws")
    async def ws(websocket: WebSocket, token: str = "") -> None:
        d: Deps = websocket.app.state.deps
        if not secrets.compare_digest(token, d.access_token):
            await websocket.close(code=4401)
            return
        await websocket.accept()
        session = Session(
            websocket.send_text, websocket.send_bytes,
            stt=d.stt, llm=d.llm, tts=d.tts, store=d.store,
            navigator=Navigator(d.routes, d.places, d.corridor_km),
        )
        try:
            while True:
                message = await websocket.receive()
                if message["type"] == "websocket.disconnect":
                    break
                if message.get("text") is not None:
                    await session.handle_text(message["text"])
                elif message.get("bytes") is not None:
                    await session.handle_audio(message["bytes"])
        except WebSocketDisconnect:
            pass
        finally:
            await session.close()

    return app


app = create_app()
```

- [ ] **Step 7: Run all server tests**

Run: `scripts/sync-hpc.sh && scripts/hpc.sh "cd server && uv run pytest -v"`
Expected: all pass (health, modes, protocol, fakes, geo, google clients, navigator, tools, Evon adapter, speech, persona, turn, store-memory, session, ws).

- [ ] **Step 8: Run the server on the HPC and smoke-test it**

```bash
scripts/hpc.sh "grep -q SAM_ACCESS_TOKEN server/.env || echo \"SAM_ACCESS_TOKEN=\$(openssl rand -hex 16)\" >> server/.env"
scripts/hpc.sh "grep -q SAM_DATABASE_URL server/.env || echo 'SAM_DATABASE_URL=postgresql://sam:sam@localhost:5433/sam' >> server/.env"
scripts/hpc.sh "tmux new-session -d -s sam-server 'cd server && SAM_USE_ECHO_LLM=true uv run uvicorn sam.app:app --host 0.0.0.0 --port 8080 --no-access-log 2>&1 | tee -a ../server.log'"
scripts/hpc.sh "sleep 3; curl -s localhost:8080/health"
```
Expected: `{"ok":true}`. (Echo LLM until Evon is up in Task 14.)

- [ ] **Step 9: Commit**

```bash
git add server/sam/session.py server/sam/app.py server/tests/test_session.py server/tests/test_ws.py
git commit -m "feat: per-trip session and authenticated /ws endpoint"
```

---

### Task 14: Serve Evon v3.3 on the H100 and measure latency

**Files:**
- Create: `infra/hpc/evon.sbatch`, `infra/hpc/install-vllm.sh`, `server/scripts/bench_llm.py`

**Interfaces:**
- Consumes: `OpenAICompatLlm` (Task 9), `TOOLS` (Task 8).
- Produces: an OpenAI-compatible endpoint at `http://localhost:8000/v1` on the HPC (model name `model`) that `SAM_LLM_BASE_URL` points to; a benchmark printing median time-to-first-token and total time with thinking off vs on.

- [ ] **Step 1: Check space before downloading ~64 GB of weights**

Run: `scripts/hpc.sh 'df -h "$SAM_LARGE" | tail -1'`
Expected: at least 90 GB available. If not, stop and ask the user (options: admin-created `/data/research_1`, or free space).

- [ ] **Step 2: Write `infra/hpc/install-vllm.sh`**

```bash
#!/usr/bin/env bash
# Installs vLLM into its own venv under SAM_LARGE (kept out of the server's venv).
set -euo pipefail
source "$(dirname "$0")/env.sh"
VENV="$SAM_LARGE/venvs/vllm"
[ -x "$VENV/bin/vllm" ] && { echo "vllm already installed"; exit 0; }
uv venv "$VENV" --python 3.12
uv pip install --python "$VENV/bin/python" "vllm>=0.12.0"
"$VENV/bin/vllm" --version
```

- [ ] **Step 3: Write `infra/hpc/evon.sbatch`** (flags from the Evon model card)

```bash
#!/bin/bash
#SBATCH --job-name=sam-evon
#SBATCH --partition=gpu
#SBATCH --gres=gpu:h100:1
#SBATCH --cpus-per-task=16
#SBATCH --mem=128G
#SBATCH --time=12:00:00
#SBATCH --output=evon-%j.log
set -euo pipefail
source "$HOME/research_1/sam-co-passenger/infra/hpc/env.sh"
source "$SAM_LARGE/venvs/vllm/bin/activate"
exec vllm serve gnani/gnani-evon-v3.3-30B-A3B \
  --served-model-name model \
  --host 127.0.0.1 --port 8000 \
  --max-model-len 32768 \
  --gpu-memory-utilization 0.85 \
  --trust-remote-code \
  --enable-auto-tool-choice \
  --tool-call-parser qwen3_coder \
  --reasoning-parser nano_v3
```

- [ ] **Step 4: Install vLLM and submit the job**

```bash
scripts/sync-hpc.sh
scripts/hpc.sh "bash infra/hpc/install-vllm.sh"
scripts/hpc.sh "sbatch infra/hpc/evon.sbatch && squeue -u \$USER"
```
Expected: `Submitted batch job <id>`; state `R` (running) or `PD` (pending). If it stays `PD (Resources)` for more than 30 minutes because other users hold the GPU, stop and ask the user before running anything outside SLURM (shared machine).

- [ ] **Step 5: Wait for the model to load, then check it answers**

```bash
scripts/hpc.sh 'until curl -sf localhost:8000/v1/models >/dev/null; do sleep 20; done; curl -s localhost:8000/v1/models'
scripts/hpc.sh "curl -s localhost:8000/v1/chat/completions -H 'Content-Type: application/json' -d '{\"model\":\"model\",\"messages\":[{\"role\":\"user\",\"content\":\"Ek line mein batao: chai ya coffee?\"}],\"max_tokens\":60,\"chat_template_kwargs\":{\"enable_thinking\":false}}'"
```
Expected: model list contains `model`; a short Hinglish reply. First start downloads the weights (expect 10–30 min).

- [ ] **Step 6: Write `server/scripts/bench_llm.py`**

```python
"""Evon latency benchmark: time to first token / first tool call, thinking off vs on.

Usage: uv run python scripts/bench_llm.py [--base-url http://localhost:8000/v1]
"""
import argparse
import asyncio
import statistics
import time

from sam.adapters.openai_compat import OpenAICompatLlm
from sam.tools import TOOLS

PROMPTS = [
    "Agla petrol pump kitni door hai?",
    "Hubli chalo",
    "Kitna time aur lagega?",
    "Thodi der mein chai peeni hai, koi achha dhaba?",
    "Trip mode on karo",
    "Aaj mausam kaisa lag raha hai?",
    "Washroom kahan milega?",
    "Coffee shop aage hai kya?",
    "Mujhe neend aa rahi hai",
    "Kya tum Kannada bol sakte ho?",
]
SYSTEM = "You are Sam, a co-passenger in the car. Reply in one short Hinglish sentence. Use tools for road questions."


async def one(llm: OpenAICompatLlm, prompt: str) -> tuple[float, float]:
    t0 = time.perf_counter()
    first = None
    async for event in llm.stream([{"role": "system", "content": SYSTEM}, {"role": "user", "content": prompt}], TOOLS):
        if first is None and (event.text or event.tool_calls):
            first = time.perf_counter() - t0
    return (first or 0.0) * 1000, (time.perf_counter() - t0) * 1000


async def main(base_url: str) -> None:
    for thinking in (False, True):
        llm = OpenAICompatLlm(base_url, "not-needed", "model", enable_thinking=thinking, max_tokens=512)
        await one(llm, "warm up")
        results = [await one(llm, p) for p in PROMPTS]
        firsts, totals = zip(*results)
        print(f"thinking={thinking}: first output median {statistics.median(firsts):.0f} ms "
              f"(max {max(firsts):.0f}), total median {statistics.median(totals):.0f} ms")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--base-url", default="http://localhost:8000/v1")
    asyncio.run(main(parser.parse_args().base_url))
```

- [ ] **Step 7: Run the benchmark and record results**

Run: `scripts/sync-hpc.sh && scripts/hpc.sh "cd server && uv run python scripts/bench_llm.py"`
Expected: two lines of medians. Target for `thinking=False`: first output median under ~400 ms (leaves room for STT and TTS within ~1 s). Paste the output into `docs/benchmarks.md` (create it with a dated heading).

- [ ] **Step 8: Point the server at Evon and restart**

```bash
scripts/hpc.sh "tmux kill-session -t sam-server; tmux new-session -d -s sam-server 'cd server && uv run uvicorn sam.app:app --host 0.0.0.0 --port 8080 --no-access-log 2>&1 | tee -a ../server.log'"
scripts/hpc.sh "sleep 3; curl -s localhost:8080/health"
```
Expected: `{"ok":true}` (now using `OpenAICompatLlm` at the default `http://localhost:8000/v1`).

- [ ] **Step 9: Commit**

```bash
git add infra/hpc/evon.sbatch infra/hpc/install-vllm.sh server/scripts/bench_llm.py docs/benchmarks.md
git commit -m "feat: self-hosted Evon v3.3 on the H100 with latency benchmark"
```

---

### Task 15: Android project, protocol codec and stale-utterance gate

**Files:**
- Create: `android/settings.gradle.kts`, `android/build.gradle.kts`, `android/gradle.properties`, `android/app/build.gradle.kts`, `android/gradle/wrapper/*` (generated)
- Create: `android/app/src/main/java/ai/sam/app/net/Protocol.kt`, `android/app/src/main/java/ai/sam/app/audio/UtteranceGate.kt`
- Create: `android/app/src/main/AndroidManifest.xml` (minimal here; completed in Task 18)
- Test: `android/app/src/test/java/ai/sam/app/ProtocolTest.kt`, `android/app/src/test/java/ai/sam/app/UtteranceGateTest.kt`

**Interfaces:**
- Produces (Kotlin, package `ai.sam.app.net`): `sealed interface PhoneMsg` with `TripStart(userId, mode = "simple", destination = null)`, `TripEnd`, `Wake`, `AudioEnd`, `Context(lat, lng, speedKmh, heading = 0.0, isParked = false)`, `DebugText(text)`, `SetMode(mode)`; `sealed interface ServerMsg` with `UtteranceStart(id, priority, expiresAt: Double?, text, sampleRate)`, `UtteranceEnd(id)`, `NavPoint(lat, lng, label)`, `Navigate(destination, waypoints)`, `ModeChanged(mode)`, `ErrorMsg(message)`, `Latency(stages: Map<String, Int>)`; `object Codec { fun encode(PhoneMsg): String; fun decode(String): ServerMsg? }` (unknown/invalid → `null`). JSON field names match `server/sam/protocol.py` exactly.
- Produces (package `ai.sam.app.audio`): `UtteranceGate(nowSeconds: () -> Double)` with `onStart(msg: UtteranceStart): Boolean` (false = expired, its audio is skipped), `shouldPlayAudio(): Boolean`, `onEnd(id: String)`.

- [ ] **Step 1: Write the Gradle files**

`android/settings.gradle.kts`:
```kotlin
pluginManagement {
    repositories { google(); mavenCentral(); gradlePluginPortal() }
}
dependencyResolutionManagement {
    repositories { google(); mavenCentral() }
}
rootProject.name = "Sam"
include(":app")
```

`android/build.gradle.kts`:
```kotlin
plugins {
    id("com.android.application") version "8.7.3" apply false
    id("org.jetbrains.kotlin.android") version "2.0.21" apply false
    id("org.jetbrains.kotlin.plugin.serialization") version "2.0.21" apply false
}
```

`android/gradle.properties`:
```properties
android.useAndroidX=true
kotlin.code.style=official
org.gradle.jvmargs=-Xmx4g
```

`android/app/build.gradle.kts` (Porcupine version: use the `<latest>` printed by Step 2):
```kotlin
plugins {
    id("com.android.application")
    id("org.jetbrains.kotlin.android")
    id("org.jetbrains.kotlin.plugin.serialization")
}

android {
    namespace = "ai.sam.app"
    compileSdk = 35
    defaultConfig {
        applicationId = "ai.sam.app"
        minSdk = 29
        targetSdk = 35
        versionCode = 1
        versionName = "0.1"
        buildConfigField("String", "PICOVOICE_ACCESS_KEY",
            "\"${project.findProperty("picovoiceAccessKey") ?: ""}\"")
    }
    buildFeatures { buildConfig = true }
    compileOptions {
        sourceCompatibility = JavaVersion.VERSION_17
        targetCompatibility = JavaVersion.VERSION_17
    }
    kotlinOptions { jvmTarget = "17" }
}

dependencies {
    implementation("androidx.core:core-ktx:1.13.1")
    implementation("androidx.appcompat:appcompat:1.7.0")
    implementation("androidx.lifecycle:lifecycle-runtime-ktx:2.8.7")
    implementation("org.jetbrains.kotlinx:kotlinx-coroutines-android:1.9.0")
    implementation("org.jetbrains.kotlinx:kotlinx-serialization-json:1.7.3")
    implementation("com.squareup.okhttp3:okhttp:4.12.0")
    implementation("ai.picovoice:porcupine-android:3.0.3")
    testImplementation("junit:junit:4.13.2")
    testImplementation("com.squareup.okhttp3:mockwebserver:4.12.0")
}
```

`android/app/src/main/AndroidManifest.xml` (minimal for now):
```xml
<?xml version="1.0" encoding="utf-8"?>
<manifest xmlns:android="http://schemas.android.com/apk/res/android">
    <application android:label="Sam" />
</manifest>
```

- [ ] **Step 2: Pin the Porcupine version and generate the Gradle wrapper on the HPC**

```bash
curl -s https://repo1.maven.org/maven2/ai/picovoice/porcupine-android/maven-metadata.xml | grep -o '<latest>[^<]*'
```
Replace `3.0.3` in `app/build.gradle.kts` with the printed version (the "Hey Sam" `.ppn` in Task 18 must be trained for the same major version). Then:
```bash
scripts/sync-hpc.sh
scripts/hpc.sh 'cd android && "$SAM_LARGE/gradle-8.11.1/bin/gradle" wrapper --gradle-version 8.11.1'
```
Copy the generated wrapper back to the Mac so it's in git:
```bash
source scripts/hpc.env
rsync -a -e "ssh -i $HPC_KEY" "$HPC_USER@$HPC_HOST:$HPC_DIR/android/gradlew" "$HPC_USER@$HPC_HOST:$HPC_DIR/android/gradlew.bat" android/
rsync -a -e "ssh -i $HPC_KEY" "$HPC_USER@$HPC_HOST:$HPC_DIR/android/gradle/" android/gradle/
```

- [ ] **Step 3: Write the failing tests**

`android/app/src/test/java/ai/sam/app/ProtocolTest.kt`:
```kotlin
package ai.sam.app

import ai.sam.app.net.*
import org.junit.Assert.*
import org.junit.Test

class ProtocolTest {
    @Test fun encodesTripStartWithServerFieldNames() {
        val json = Codec.encode(TripStart(userId = "u1", mode = "trip"))
        assertTrue(json, json.contains("\"type\":\"trip.start\""))
        assertTrue(json, json.contains("\"user_id\":\"u1\""))
        assertTrue(json, json.contains("\"mode\":\"trip\""))
    }

    @Test fun encodesObjectsAndContext() {
        assertEquals("{\"type\":\"event.wake\"}", Codec.encode(Wake))
        val ctx = Codec.encode(Context(lat = 12.9, lng = 77.5, speedKmh = 40.0))
        assertTrue(ctx, ctx.contains("\"speed_kmh\":40.0") && ctx.contains("\"is_parked\":false"))
    }

    @Test fun decodesUtteranceStart() {
        val msg = Codec.decode("""{"type":"utterance.start","id":"a1","priority":"answer",
            "expires_at":1030.0,"text":"6 km.","sample_rate":16000}""")
        assertEquals(UtteranceStart("a1", "answer", 1030.0, "6 km.", 16000), msg)
    }

    @Test fun decodesNavigate() {
        val msg = Codec.decode("""{"type":"navigate","destination":{"lat":15.36,"lng":75.12,"label":"Hubli"},
            "waypoints":[{"lat":15.0,"lng":75.5,"label":"HP Pump"}]}""") as Navigate
        assertEquals("Hubli", msg.destination.label)
        assertEquals("HP Pump", msg.waypoints.single().label)
    }

    @Test fun unknownOrBrokenMessagesDecodeToNull() {
        assertNull(Codec.decode("""{"type":"future.thing","x":1}"""))
        assertNull(Codec.decode("not json"))
    }
}
```

`android/app/src/test/java/ai/sam/app/UtteranceGateTest.kt`:
```kotlin
package ai.sam.app

import ai.sam.app.audio.UtteranceGate
import ai.sam.app.net.UtteranceStart
import org.junit.Assert.*
import org.junit.Test

class UtteranceGateTest {
    private var now = 1000.0
    private val gate = UtteranceGate { now }

    private fun start(id: String, expiresAt: Double?) = UtteranceStart(id, "answer", expiresAt, "x", 16000)

    @Test fun freshUtterancePlaysUntilItsEnd() {
        assertTrue(gate.onStart(start("a", 1030.0)))
        assertTrue(gate.shouldPlayAudio())
        gate.onEnd("a")
        assertFalse(gate.shouldPlayAudio())
    }

    @Test fun expiredUtteranceIsDroppedWithItsAudio() {
        now = 1031.0
        assertFalse(gate.onStart(start("late", 1030.0)))
        assertFalse(gate.shouldPlayAudio())
    }

    @Test fun utteranceWithoutExpiryAlwaysPlays() {
        now = 9_999_999.0
        assertTrue(gate.onStart(start("safety", null)))
    }

    @Test fun endForAnotherIdDoesNotStopPlayback() {
        gate.onStart(start("a", 1030.0))
        gate.onEnd("b")
        assertTrue(gate.shouldPlayAudio())
    }
}
```

- [ ] **Step 4: Run to verify failure**

Run: `scripts/sync-hpc.sh && scripts/hpc.sh "cd android && ./gradlew :app:testDebugUnitTest"`
Expected: FAIL — compilation errors (`Unresolved reference: Codec`, `UtteranceGate`).

- [ ] **Step 5: Implement `android/app/src/main/java/ai/sam/app/net/Protocol.kt`**

```kotlin
package ai.sam.app.net

import kotlinx.serialization.SerialName
import kotlinx.serialization.Serializable
import kotlinx.serialization.json.Json

// Mirrors server/sam/protocol.py. Keep field names identical.

@Serializable sealed interface PhoneMsg

@Serializable @SerialName("trip.start")
data class TripStart(
    @SerialName("user_id") val userId: String,
    val mode: String = "simple",
    val destination: String? = null,
) : PhoneMsg

@Serializable @SerialName("trip.end") data object TripEnd : PhoneMsg
@Serializable @SerialName("event.wake") data object Wake : PhoneMsg
@Serializable @SerialName("audio.end") data object AudioEnd : PhoneMsg

@Serializable @SerialName("context")
data class Context(
    val lat: Double,
    val lng: Double,
    @SerialName("speed_kmh") val speedKmh: Double,
    val heading: Double = 0.0,
    @SerialName("is_parked") val isParked: Boolean = false,
) : PhoneMsg

@Serializable @SerialName("debug.text") data class DebugText(val text: String) : PhoneMsg
@Serializable @SerialName("mode.set") data class SetMode(val mode: String) : PhoneMsg

@Serializable sealed interface ServerMsg

@Serializable @SerialName("utterance.start")
data class UtteranceStart(
    val id: String,
    val priority: String,
    @SerialName("expires_at") val expiresAt: Double? = null,
    val text: String,
    @SerialName("sample_rate") val sampleRate: Int,
) : ServerMsg

@Serializable @SerialName("utterance.end") data class UtteranceEnd(val id: String) : ServerMsg
@Serializable data class NavPoint(val lat: Double, val lng: Double, val label: String)
@Serializable @SerialName("navigate") data class Navigate(val destination: NavPoint, val waypoints: List<NavPoint>) : ServerMsg
@Serializable @SerialName("mode.changed") data class ModeChanged(val mode: String) : ServerMsg
@Serializable @SerialName("error") data class ErrorMsg(val message: String) : ServerMsg
@Serializable @SerialName("debug.latency") data class Latency(val stages: Map<String, Int>) : ServerMsg

object Codec {
    private val json = Json {
        ignoreUnknownKeys = true
        classDiscriminator = "type"
        encodeDefaults = true
    }

    fun encode(msg: PhoneMsg): String = json.encodeToString(PhoneMsg.serializer(), msg)

    fun decode(raw: String): ServerMsg? =
        try { json.decodeFromString(ServerMsg.serializer(), raw) } catch (e: Exception) { null }
}
```

- [ ] **Step 6: Implement `android/app/src/main/java/ai/sam/app/audio/UtteranceGate.kt`**

```kotlin
package ai.sam.app.audio

import ai.sam.app.net.UtteranceStart

/** Decides whether incoming utterance audio should be played; stale ones (e.g. after a reconnect) are skipped. */
class UtteranceGate(private val nowSeconds: () -> Double) {
    private var playingId: String? = null

    fun onStart(msg: UtteranceStart): Boolean {
        val fresh = msg.expiresAt == null || msg.expiresAt > nowSeconds()
        playingId = if (fresh) msg.id else null
        return fresh
    }

    fun shouldPlayAudio(): Boolean = playingId != null

    fun onEnd(id: String) {
        if (playingId == id) playingId = null
    }
}
```

- [ ] **Step 7: Run to verify pass**

Run: `scripts/sync-hpc.sh && scripts/hpc.sh "cd android && ./gradlew :app:testDebugUnitTest"`
Expected: `BUILD SUCCESSFUL`, 9 tests passed (first run downloads Gradle and dependencies; expect several minutes).

- [ ] **Step 8: Commit**

```bash
git add android/
git commit -m "feat: Android project, protocol codec and stale-utterance gate"
```

---

### Task 16: Listening logic (endpoint detection, wake → stream → end) and Maps URI

**Files:**
- Create: `android/app/src/main/java/ai/sam/app/audio/EndpointDetector.kt`, `android/app/src/main/java/ai/sam/app/core/ListenController.kt`, `android/app/src/main/java/ai/sam/app/nav/MapsUri.kt`
- Test: `android/app/src/test/java/ai/sam/app/EndpointDetectorTest.kt`, `.../ListenControllerTest.kt`, `.../MapsUriTest.kt`

**Interfaces:**
- Consumes: `NavPoint` (Task 15).
- Produces: `EndpointDetector(frameMs = 32, silenceMsToEnd = 700, noSpeechTimeoutMs = 5000, maxUtteranceMs = 12000, minThreshold = 500.0)` with `reset(noiseFloor: Double)`, `feed(frame: ShortArray): EndpointDetector.Result` (`CONTINUE | END | NO_SPEECH`), `companion fun rms(frame: ShortArray): Double`.
- Produces: `sealed interface Command { Earcon; SendWake; SendAudio(pcm: ByteArray); SendAudioEnd }`; `ListenController(endpoint)` with `state: State (IDLE | STREAMING)` and `onFrame(frame: ShortArray, wakeDetected: Boolean, playerBusy: Boolean): List<Command>`; `companion fun toBytes(frame: ShortArray): ByteArray` (PCM16 little-endian). Wake is ignored while Sam is speaking (half duplex: Sam's own voice from the car speakers must not wake it).
- Produces: `MapsUri.build(destination: NavPoint, waypoints: List<NavPoint>): String` (Google Maps directions URL with `dir_action=navigate`).

- [ ] **Step 1: Write the failing tests**

`EndpointDetectorTest.kt`:
```kotlin
package ai.sam.app

import ai.sam.app.audio.EndpointDetector
import ai.sam.app.audio.EndpointDetector.Result.*
import org.junit.Assert.assertEquals
import org.junit.Test

fun frame(amp: Int) = ShortArray(512) { amp.toShort() }

class EndpointDetectorTest {
    private val d = EndpointDetector().apply { reset(noiseFloor = 100.0) }

    @Test fun rmsOfConstantFrameIsItsAmplitude() = assertEquals(3000.0, EndpointDetector.rms(frame(3000)), 0.001)

    @Test fun endsAfter700msOfSilenceFollowingSpeech() {
        repeat(10) { assertEquals(CONTINUE, d.feed(frame(3000))) }
        repeat(21) { assertEquals(CONTINUE, d.feed(frame(0))) }   // 672 ms
        assertEquals(END, d.feed(frame(0)))                         // 704 ms
    }

    @Test fun givesUpWhenNobodySpeaksFor5s() {
        repeat(156) { assertEquals(CONTINUE, d.feed(frame(0))) }  // 4 992 ms
        assertEquals(NO_SPEECH, d.feed(frame(0)))
    }

    @Test fun capsOneUtteranceAt12s() {
        repeat(374) { assertEquals(CONTINUE, d.feed(frame(3000))) }
        assertEquals(END, d.feed(frame(3000)))
    }

    @Test fun loudCarNoiseRaisesTheThreshold() {
        d.reset(noiseFloor = 2000.0)                                // threshold 6 000
        repeat(156) { d.feed(frame(3000)) }
        assertEquals(NO_SPEECH, d.feed(frame(3000)))
    }
}
```

`ListenControllerTest.kt`:
```kotlin
package ai.sam.app

import ai.sam.app.audio.EndpointDetector
import ai.sam.app.core.Command
import ai.sam.app.core.ListenController
import ai.sam.app.core.ListenController.State
import org.junit.Assert.*
import org.junit.Test

class ListenControllerTest {
    private val c = ListenController(EndpointDetector())

    @Test fun idleFramesWithoutWakeDoNothing() {
        assertEquals(emptyList<Command>(), c.onFrame(frame(200), wakeDetected = false, playerBusy = false))
        assertEquals(State.IDLE, c.state)
    }

    @Test fun wakeWhileSamIsSpeakingIsIgnored() {
        assertEquals(emptyList<Command>(), c.onFrame(frame(200), wakeDetected = true, playerBusy = true))
        assertEquals(State.IDLE, c.state)
    }

    @Test fun wakeStartsStreamingAndSilenceEndsIt() {
        assertEquals(listOf(Command.Earcon, Command.SendWake), c.onFrame(frame(200), true, false))
        assertEquals(State.STREAMING, c.state)
        val speech = c.onFrame(frame(3000), false, false)
        assertTrue(speech.single() is Command.SendAudio)
        var last = emptyList<Command>()
        repeat(22) { last = c.onFrame(frame(0), false, false) }
        assertEquals(Command.SendAudioEnd, last.last())
        assertEquals(State.IDLE, c.state)
    }

    @Test fun pcmBytesAreLittleEndian() {
        assertArrayEquals(byteArrayOf(0x34, 0x12, 0xFF.toByte(), 0xFF.toByte()),
            ListenController.toBytes(shortArrayOf(0x1234, -1)))
    }
}
```

`MapsUriTest.kt`:
```kotlin
package ai.sam.app

import ai.sam.app.nav.MapsUri
import ai.sam.app.net.NavPoint
import org.junit.Assert.assertEquals
import org.junit.Test

class MapsUriTest {
    private val hubli = NavPoint(15.36, 75.12, "Hubli")

    @Test fun destinationOnly() = assertEquals(
        "https://www.google.com/maps/dir/?api=1&destination=15.36%2C75.12&travelmode=driving&dir_action=navigate",
        MapsUri.build(hubli, emptyList()))

    @Test fun withWaypoints() = assertEquals(
        "https://www.google.com/maps/dir/?api=1&destination=15.36%2C75.12" +
            "&waypoints=15.0%2C75.5%7C15.2%2C75.3&travelmode=driving&dir_action=navigate",
        MapsUri.build(hubli, listOf(NavPoint(15.0, 75.5, "HP"), NavPoint(15.2, 75.3, "Dhaba"))))
}
```

- [ ] **Step 2: Run to verify failure**

Run: `scripts/sync-hpc.sh && scripts/hpc.sh "cd android && ./gradlew :app:testDebugUnitTest"`
Expected: FAIL — unresolved `EndpointDetector`, `ListenController`, `MapsUri`.

- [ ] **Step 3: Implement `audio/EndpointDetector.kt`**

```kotlin
package ai.sam.app.audio

import kotlin.math.max
import kotlin.math.sqrt

/** Energy-based end-of-speech detection for one utterance after the wake word. */
class EndpointDetector(
    private val frameMs: Int = 32,
    private val silenceMsToEnd: Int = 700,
    private val noSpeechTimeoutMs: Int = 5000,
    private val maxUtteranceMs: Int = 12000,
    private val minThreshold: Double = 500.0,
) {
    enum class Result { CONTINUE, END, NO_SPEECH }

    private var elapsedMs = 0
    private var silenceMs = 0
    private var heard = false
    private var threshold = minThreshold

    fun reset(noiseFloor: Double) {
        elapsedMs = 0
        silenceMs = 0
        heard = false
        threshold = max(minThreshold, noiseFloor * 3)
    }

    fun feed(frame: ShortArray): Result {
        elapsedMs += frameMs
        if (rms(frame) > threshold) {
            heard = true
            silenceMs = 0
        } else if (heard) {
            silenceMs += frameMs
        }
        return when {
            heard && silenceMs >= silenceMsToEnd -> Result.END
            elapsedMs >= maxUtteranceMs -> if (heard) Result.END else Result.NO_SPEECH
            !heard && elapsedMs >= noSpeechTimeoutMs -> Result.NO_SPEECH
            else -> Result.CONTINUE
        }
    }

    companion object {
        fun rms(frame: ShortArray): Double {
            var sum = 0.0
            for (s in frame) sum += s.toDouble() * s
            return sqrt(sum / frame.size)
        }
    }
}
```

- [ ] **Step 4: Implement `core/ListenController.kt`**

```kotlin
package ai.sam.app.core

import ai.sam.app.audio.EndpointDetector

sealed interface Command {
    data object Earcon : Command
    data object SendWake : Command
    class SendAudio(val pcm: ByteArray) : Command
    data object SendAudioEnd : Command
}

/** Mic-thread state machine: idle (wake word only) → streaming (until end of speech) → idle. */
class ListenController(private val endpoint: EndpointDetector) {
    enum class State { IDLE, STREAMING }

    var state = State.IDLE
        private set
    private var noiseFloor = 0.0

    fun onFrame(frame: ShortArray, wakeDetected: Boolean, playerBusy: Boolean): List<Command> = when (state) {
        State.IDLE -> {
            val level = EndpointDetector.rms(frame)
            noiseFloor = if (noiseFloor == 0.0) level else 0.95 * noiseFloor + 0.05 * level
            if (wakeDetected && !playerBusy) {
                state = State.STREAMING
                endpoint.reset(noiseFloor)
                listOf(Command.Earcon, Command.SendWake)
            } else {
                emptyList()
            }
        }
        State.STREAMING -> {
            val commands = mutableListOf<Command>(Command.SendAudio(toBytes(frame)))
            if (endpoint.feed(frame) != EndpointDetector.Result.CONTINUE) {
                commands += Command.SendAudioEnd
                state = State.IDLE
            }
            commands
        }
    }

    companion object {
        fun toBytes(frame: ShortArray): ByteArray {
            val out = ByteArray(frame.size * 2)
            for (i in frame.indices) {
                val v = frame[i].toInt()
                out[2 * i] = (v and 0xFF).toByte()
                out[2 * i + 1] = ((v shr 8) and 0xFF).toByte()
            }
            return out
        }
    }
}
```

- [ ] **Step 5: Implement `nav/MapsUri.kt`**

```kotlin
package ai.sam.app.nav

import ai.sam.app.net.NavPoint
import java.net.URLEncoder

object MapsUri {
    fun build(destination: NavPoint, waypoints: List<NavPoint>): String {
        val sb = StringBuilder("https://www.google.com/maps/dir/?api=1")
        sb.append("&destination=").append(enc(latLng(destination)))
        if (waypoints.isNotEmpty()) {
            sb.append("&waypoints=").append(enc(waypoints.joinToString("|") { latLng(it) }))
        }
        sb.append("&travelmode=driving&dir_action=navigate")
        return sb.toString()
    }

    private fun latLng(p: NavPoint) = "${p.lat},${p.lng}"
    private fun enc(s: String) = URLEncoder.encode(s, "UTF-8")
}
```

- [ ] **Step 6: Run to verify pass**

Run: `scripts/sync-hpc.sh && scripts/hpc.sh "cd android && ./gradlew :app:testDebugUnitTest"`
Expected: `BUILD SUCCESSFUL`, all tests pass (9 from Task 15 + 11 new).

- [ ] **Step 7: Commit**

```bash
git add android/app/src
git commit -m "feat: endpoint detection, listen state machine and Maps URI"
```

---

### Task 17: WebSocket client with auto-reconnect

**Files:**
- Create: `android/app/src/main/java/ai/sam/app/net/SamSocket.kt`
- Test: `android/app/src/test/java/ai/sam/app/SamSocketTest.kt`

**Interfaces:**
- Consumes: `Codec`, `PhoneMsg`, `ServerMsg` (Task 15).
- Produces: `SamSocket(client: OkHttpClient, listener: SamSocket.Listener, firstRetryDelayMs: Long = 1000)`; `Listener { onOpen(); onMessage(msg: ServerMsg); onAudio(pcm: ByteArray); onClosed() }`; `connect(url: String)`, `send(msg: PhoneMsg): Boolean`, `sendAudio(pcm: ByteArray): Boolean`, `close()`. Reconnects with backoff 1 s, 2 s, 4 s … capped at 30 s until `close()`; `onOpen` fires again after every reconnect (the service re-sends `trip.start` there).

- [ ] **Step 1: Write the failing test**

```kotlin
package ai.sam.app

import ai.sam.app.net.*
import okhttp3.OkHttpClient
import okhttp3.Response
import okhttp3.WebSocket
import okhttp3.WebSocketListener
import okhttp3.mockwebserver.MockResponse
import okhttp3.mockwebserver.MockWebServer
import okio.ByteString
import okio.ByteString.Companion.toByteString
import org.junit.After
import org.junit.Assert.*
import org.junit.Test
import java.util.concurrent.LinkedBlockingQueue
import java.util.concurrent.TimeUnit

class SamSocketTest {
    private val server = MockWebServer()
    private val events = LinkedBlockingQueue<Any>()
    private val fromPhone = LinkedBlockingQueue<Any>()

    private val listener = object : SamSocket.Listener {
        override fun onOpen() { events.add("open") }
        override fun onMessage(msg: ServerMsg) { events.add(msg) }
        override fun onAudio(pcm: ByteArray) { events.add(pcm.toList()) }
        override fun onClosed() { events.add("closed") }
    }

    /** Server side of one connection; [onOpen] lets a test act once the phone is connected. */
    private fun upgrade(onOpen: (WebSocket) -> Unit = {}) = MockResponse().withWebSocketUpgrade(object : WebSocketListener() {
        override fun onOpen(webSocket: WebSocket, response: Response) = onOpen(webSocket)
        override fun onMessage(webSocket: WebSocket, text: String) { fromPhone.add(text) }
        override fun onMessage(webSocket: WebSocket, bytes: ByteString) { fromPhone.add(bytes.toByteArray().toList()) }
    })

    private fun next(q: LinkedBlockingQueue<Any>) = q.poll(5, TimeUnit.SECONDS)

    @After fun tearDown() = server.shutdown()

    @Test fun sendsAndReceivesTextAndAudio() {
        server.enqueue(upgrade { ws ->
            ws.send("""{"type":"mode.changed","mode":"trip"}""")
            ws.send(byteArrayOf(1, 2).toByteString())
        })
        val socket = SamSocket(OkHttpClient(), listener)
        socket.connect(server.url("/ws").toString())
        assertEquals("open", next(events))
        assertEquals(ModeChanged("trip"), next(events))
        assertEquals(listOf<Byte>(1, 2), next(events))
        assertTrue(socket.send(Wake))
        assertTrue(socket.sendAudio(byteArrayOf(3, 4)))
        assertEquals("""{"type":"event.wake"}""", next(fromPhone))
        assertEquals(listOf<Byte>(3, 4), next(fromPhone))
        socket.close()
    }

    @Test fun reconnectsAfterServerCloses() {
        server.enqueue(upgrade { ws -> ws.close(1001, "restart") })
        server.enqueue(upgrade())
        val socket = SamSocket(OkHttpClient(), listener, firstRetryDelayMs = 50)
        socket.connect(server.url("/ws").toString())
        assertEquals("open", next(events))
        assertEquals("closed", next(events))
        assertEquals("open", next(events))
        socket.close()
    }

    @Test fun sendWhileDisconnectedReturnsFalse() {
        val socket = SamSocket(OkHttpClient(), listener)
        assertFalse(socket.send(Wake))
    }
}
```

- [ ] **Step 2: Run to verify failure**

Run: `scripts/sync-hpc.sh && scripts/hpc.sh "cd android && ./gradlew :app:testDebugUnitTest --tests ai.sam.app.SamSocketTest"`
Expected: FAIL — unresolved `SamSocket`.

- [ ] **Step 3: Implement `net/SamSocket.kt`**

```kotlin
package ai.sam.app.net

import okhttp3.OkHttpClient
import okhttp3.Request
import okhttp3.Response
import okhttp3.WebSocket
import okhttp3.WebSocketListener
import okio.ByteString
import okio.ByteString.Companion.toByteString
import java.util.concurrent.Executors
import java.util.concurrent.TimeUnit
import kotlin.math.min

class SamSocket(
    private val client: OkHttpClient,
    private val listener: Listener,
    private val firstRetryDelayMs: Long = 1000,
) {
    interface Listener {
        fun onOpen()
        fun onMessage(msg: ServerMsg)
        fun onAudio(pcm: ByteArray)
        fun onClosed()
    }

    @Volatile private var ws: WebSocket? = null
    @Volatile private var wanted = false
    @Volatile private var url = ""
    private var attempt = 0
    private val scheduler = Executors.newSingleThreadScheduledExecutor()

    fun connect(url: String) {
        this.url = url
        wanted = true
        open()
    }

    private fun open() {
        ws = client.newWebSocket(Request.Builder().url(url).build(), object : WebSocketListener() {
            override fun onOpen(webSocket: WebSocket, response: Response) {
                attempt = 0
                listener.onOpen()
            }
            override fun onMessage(webSocket: WebSocket, text: String) {
                Codec.decode(text)?.let(listener::onMessage)
            }
            override fun onMessage(webSocket: WebSocket, bytes: ByteString) {
                listener.onAudio(bytes.toByteArray())
            }
            override fun onClosing(webSocket: WebSocket, code: Int, reason: String) {
                webSocket.close(1000, null)
            }
            override fun onClosed(webSocket: WebSocket, code: Int, reason: String) = retry(webSocket)
            override fun onFailure(webSocket: WebSocket, t: Throwable, response: Response?) = retry(webSocket)
        })
    }

    private fun retry(dead: WebSocket) {
        if (ws !== dead) return
        ws = null
        listener.onClosed()
        if (!wanted) return
        val delay = min(30_000L, firstRetryDelayMs shl min(attempt, 5))
        attempt++
        scheduler.schedule({ if (wanted) open() }, delay, TimeUnit.MILLISECONDS)
    }

    fun send(msg: PhoneMsg): Boolean = ws?.send(Codec.encode(msg)) ?: false

    fun sendAudio(pcm: ByteArray): Boolean = ws?.send(pcm.toByteString()) ?: false

    fun close() {
        wanted = false
        ws?.close(1000, "bye")
        ws = null
        scheduler.shutdownNow()
    }
}
```

- [ ] **Step 4: Run to verify pass**

Run: `scripts/sync-hpc.sh && scripts/hpc.sh "cd android && ./gradlew :app:testDebugUnitTest"`
Expected: `BUILD SUCCESSFUL`, all tests pass.

- [ ] **Step 5: Commit**

```bash
git add android/app/src
git commit -m "feat: WebSocket client with backoff reconnect"
```

---

### Task 18: Phone runtime — mic, wake word, player, foreground service, UI

These classes wrap Android hardware (mic, speaker, GPS, Porcupine), so they are verified on the device in Task 19 rather than with JVM tests. All decision logic they call is already unit-tested (Tasks 15–17).

**Files:**
- Create: `android/app/src/main/java/ai/sam/app/audio/MicLoop.kt`, `audio/Player.kt`, `wake/WakeWord.kt`, `core/SamState.kt`, `nav/MapsLauncher.kt`, `SamService.kt`, `MainActivity.kt`
- Create: `android/app/src/main/res/layout/activity_main.xml`, `android/app/src/main/assets/hey-sam_en_android.ppn` (from Picovoice)
- Modify: `android/app/src/main/AndroidManifest.xml` (replace whole file)
- Create: `scripts/install-apk.sh`

**Interfaces:**
- Consumes: `Codec` and messages (Task 15), `UtteranceGate` (Task 15), `EndpointDetector`, `ListenController`, `Command`, `MapsUri` (Task 16), `SamSocket` (Task 17).
- Produces: `SamState` (process-wide flows the UI and service share): `log: StateFlow<List<String>>`, `mode: MutableStateFlow<String>`, `running: MutableStateFlow<Boolean>`, `debugText: MutableSharedFlow<String>`, `modeRequests: MutableSharedFlow<String>`, `fun log(line: String)`. `SamService` started with extras `url`, `user`, `mode`.

- [ ] **Step 0 (user): Picovoice key and "Hey Sam" model**

> **Superseded 2026-10-11:** Picovoice's free tier now requires a company email, so the wake word moved to
> openWakeWord (spec §8 decision). No key is needed: the custom model is trained on the HPC with
> `infra/hpc/install-oww.sh` → `infra/hpc/oww/prepare_data.py` → `infra/hpc/oww/train.sh generate|augment|train`,
> evaluated with `infra/hpc/oww/evaluate.py`, and shipped in `android/app/src/main/assets/oww/`. Skip this step.

1. Sign up at console.picovoice.ai and copy the **AccessKey**.
2. Porcupine → train wake word **"Hey Sam"**, language English, platform **Android**, for the same major version as the library pinned in Task 15. Download the `.ppn`, rename it `hey-sam_en_android.ppn` and put it in `android/app/src/main/assets/`.
3. Store the key on the HPC only (never in git):
```bash
scripts/hpc.sh 'echo "picovoiceAccessKey=<ACCESS_KEY>" >> "$GRADLE_USER_HOME/gradle.properties" && chmod 600 "$GRADLE_USER_HOME/gradle.properties"'
```

- [ ] **Step 1: Write `AndroidManifest.xml`**

```xml
<?xml version="1.0" encoding="utf-8"?>
<manifest xmlns:android="http://schemas.android.com/apk/res/android">
    <uses-permission android:name="android.permission.INTERNET" />
    <uses-permission android:name="android.permission.RECORD_AUDIO" />
    <uses-permission android:name="android.permission.ACCESS_FINE_LOCATION" />
    <uses-permission android:name="android.permission.ACCESS_COARSE_LOCATION" />
    <uses-permission android:name="android.permission.FOREGROUND_SERVICE" />
    <uses-permission android:name="android.permission.FOREGROUND_SERVICE_MICROPHONE" />
    <uses-permission android:name="android.permission.FOREGROUND_SERVICE_LOCATION" />
    <uses-permission android:name="android.permission.POST_NOTIFICATIONS" />
    <!-- Lets the background service open Google Maps (Android blocks background activity starts otherwise). -->
    <uses-permission android:name="android.permission.SYSTEM_ALERT_WINDOW" />
    <uses-permission android:name="android.permission.REQUEST_IGNORE_BATTERY_OPTIMIZATIONS" />

    <application
        android:label="Sam"
        android:icon="@android:drawable/ic_btn_speak_now"
        android:theme="@style/Theme.AppCompat.DayNight.DarkActionBar"
        android:usesCleartextTraffic="true">
        <activity android:name=".MainActivity" android:exported="true">
            <intent-filter>
                <action android:name="android.intent.action.MAIN" />
                <category android:name="android.intent.category.LAUNCHER" />
            </intent-filter>
        </activity>
        <service
            android:name=".SamService"
            android:exported="false"
            android:foregroundServiceType="microphone|location" />
    </application>
</manifest>
```

- [ ] **Step 2: Write `audio/MicLoop.kt`**

```kotlin
package ai.sam.app.audio

import android.annotation.SuppressLint
import android.media.AudioFormat
import android.media.AudioRecord
import android.media.MediaRecorder
import kotlin.concurrent.thread
import kotlin.math.max

/** Reads 16 kHz mono PCM16 frames from the phone mic on a dedicated thread. Nothing is stored. */
class MicLoop(private val frameSize: Int, private val onFrame: (ShortArray) -> Unit) {
    @Volatile private var running = false
    private var worker: Thread? = null

    @SuppressLint("MissingPermission") // RECORD_AUDIO is granted before the service starts
    fun start() {
        running = true
        worker = thread(name = "sam-mic", priority = Thread.MAX_PRIORITY) {
            val minBuf = AudioRecord.getMinBufferSize(16000, AudioFormat.CHANNEL_IN_MONO, AudioFormat.ENCODING_PCM_16BIT)
            val rec = AudioRecord(MediaRecorder.AudioSource.VOICE_RECOGNITION, 16000,
                AudioFormat.CHANNEL_IN_MONO, AudioFormat.ENCODING_PCM_16BIT, max(minBuf, frameSize * 8))
            rec.startRecording()
            try {
                while (running) {
                    val frame = ShortArray(frameSize)
                    var read = 0
                    while (read < frameSize && running) {
                        val n = rec.read(frame, read, frameSize - read)
                        if (n < 0) break
                        read += n
                    }
                    if (read == frameSize) onFrame(frame)
                }
            } finally {
                rec.stop()
                rec.release()
            }
        }
    }

    fun stop() {
        running = false
        worker?.join(500)
    }
}
```

- [ ] **Step 3: Write `audio/Player.kt`**

```kotlin
package ai.sam.app.audio

import android.content.Context
import android.media.AudioAttributes
import android.media.AudioFocusRequest
import android.media.AudioFormat
import android.media.AudioManager
import android.media.AudioTrack
import android.os.Handler
import android.os.Looper

/** Streams Sam's PCM to the car speakers (Bluetooth A2DP / Android Auto) as navigation-guidance audio, ducking music. */
class Player(context: Context) {
    private val audioManager = context.getSystemService(AudioManager::class.java)
    private val attrs = AudioAttributes.Builder()
        .setUsage(AudioAttributes.USAGE_ASSISTANCE_NAVIGATION_GUIDANCE)
        .setContentType(AudioAttributes.CONTENT_TYPE_SPEECH)
        .build()
    private val focus = AudioFocusRequest.Builder(AudioManager.AUDIOFOCUS_GAIN_TRANSIENT_MAY_DUCK)
        .setAudioAttributes(attrs).build()
    private val main = Handler(Looper.getMainLooper())
    private var track: AudioTrack? = null
    private var rate = 0
    @Volatile private var framesWritten = 0L

    val isBusy: Boolean
        get() = track?.let { framesWritten > (it.playbackHeadPosition.toLong() and 0xFFFFFFFFL) } ?: false

    fun begin(sampleRate: Int) {
        if (track == null || rate != sampleRate) {
            track?.release()
            rate = sampleRate
            framesWritten = 0
            track = AudioTrack.Builder()
                .setAudioAttributes(attrs)
                .setAudioFormat(AudioFormat.Builder().setSampleRate(sampleRate)
                    .setEncoding(AudioFormat.ENCODING_PCM_16BIT).setChannelMask(AudioFormat.CHANNEL_OUT_MONO).build())
                .setTransferMode(AudioTrack.MODE_STREAM)
                .build()
                .also { it.play() }
        }
        audioManager.requestAudioFocus(focus)
        scheduleFocusRelease()
    }

    fun write(pcm: ByteArray) {
        val t = track ?: return
        t.write(pcm, 0, pcm.size)
        framesWritten += pcm.size / 2
    }

    private fun scheduleFocusRelease() {
        main.removeCallbacksAndMessages(null)
        main.postDelayed(object : Runnable {
            override fun run() {
                if (isBusy) main.postDelayed(this, 200) else audioManager.abandonAudioFocusRequest(focus)
            }
        }, 300)
    }

    fun release() {
        main.removeCallbacksAndMessages(null)
        audioManager.abandonAudioFocusRequest(focus)
        track?.release()
        track = null
    }
}
```

- [ ] **Step 4: Write `wake/WakeWord.kt` and `core/SamState.kt`**

```kotlin
package ai.sam.app.wake

import ai.picovoice.porcupine.Porcupine
import android.content.Context

/** On-device "Hey Sam" detector. Audio never leaves the phone for wake detection. */
class WakeWord(context: Context, accessKey: String, keywordAsset: String = "hey-sam_en_android.ppn") {
    private val porcupine = Porcupine.Builder()
        .setAccessKey(accessKey)
        .setKeywordPath(keywordAsset)
        .setSensitivity(0.6f)
        .build(context)

    val frameLength: Int get() = porcupine.frameLength

    fun detected(frame: ShortArray): Boolean = porcupine.process(frame) >= 0

    fun close() = porcupine.delete()
}
```

```kotlin
package ai.sam.app.core

import kotlinx.coroutines.flow.MutableSharedFlow
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.flow.update
import java.text.SimpleDateFormat
import java.util.Date
import java.util.Locale

/** Shared between MainActivity and SamService (same process). */
object SamState {
    private val _log = MutableStateFlow<List<String>>(emptyList())
    val log: StateFlow<List<String>> = _log
    val mode = MutableStateFlow("simple")
    val running = MutableStateFlow(false)
    val debugText = MutableSharedFlow<String>(extraBufferCapacity = 8)
    val modeRequests = MutableSharedFlow<String>(extraBufferCapacity = 8)
    private val clock = SimpleDateFormat("HH:mm:ss", Locale.US)

    fun log(line: String) = _log.update { (it + "${clock.format(Date())}  $line").takeLast(100) }
}
```

- [ ] **Step 5: Write `nav/MapsLauncher.kt`**

```kotlin
package ai.sam.app.nav

import ai.sam.app.core.SamState
import ai.sam.app.net.Navigate
import android.content.ActivityNotFoundException
import android.content.Context
import android.content.Intent
import android.net.Uri

object MapsLauncher {
    fun launch(context: Context, nav: Navigate) {
        val uri = Uri.parse(MapsUri.build(nav.destination, nav.waypoints))
        val intent = Intent(Intent.ACTION_VIEW, uri).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK)
        try {
            context.startActivity(Intent(intent).setPackage("com.google.android.apps.maps"))
        } catch (e: ActivityNotFoundException) {
            context.startActivity(intent)
        }
        SamState.log("navigate → ${nav.destination.label} (${nav.waypoints.size} stops)")
    }
}
```

- [ ] **Step 6: Write `SamService.kt`**

```kotlin
package ai.sam.app

import ai.sam.app.audio.EndpointDetector
import ai.sam.app.audio.MicLoop
import ai.sam.app.audio.Player
import ai.sam.app.audio.UtteranceGate
import ai.sam.app.core.Command
import ai.sam.app.core.ListenController
import ai.sam.app.core.SamState
import ai.sam.app.nav.MapsLauncher
import ai.sam.app.net.*
import ai.sam.app.wake.WakeWord
import android.annotation.SuppressLint
import android.app.Notification
import android.app.NotificationChannel
import android.app.NotificationManager
import android.app.Service
import android.content.Intent
import android.content.pm.ServiceInfo
import android.location.Location
import android.location.LocationListener
import android.location.LocationManager
import android.media.AudioManager
import android.media.ToneGenerator
import android.os.IBinder
import android.os.Looper
import androidx.core.app.NotificationCompat
import kotlinx.coroutines.*
import okhttp3.OkHttpClient
import java.util.concurrent.TimeUnit

class SamService : Service(), SamSocket.Listener {
    companion object {
        const val EXTRA_URL = "url"
        const val EXTRA_USER = "user"
        const val EXTRA_MODE = "mode"
        private const val CHANNEL = "sam"
    }

    private val scope = CoroutineScope(SupervisorJob() + Dispatchers.Default)
    private lateinit var socket: SamSocket
    private lateinit var player: Player
    private lateinit var mic: MicLoop
    private var wake: WakeWord? = null
    private val controller = ListenController(EndpointDetector())
    private val gate = UtteranceGate { System.currentTimeMillis() / 1000.0 }
    private val tone = ToneGenerator(AudioManager.STREAM_MUSIC, 80)
    private var locationManager: LocationManager? = null
    @Volatile private var lastLocation: Location? = null
    private val locationListener = LocationListener { lastLocation = it }
    private var userId = "driver"
    @Volatile private var mode = "simple"

    override fun onBind(intent: Intent?): IBinder? = null

    override fun onStartCommand(intent: Intent?, flags: Int, startId: Int): Int {
        startForeground(1, notification(),
            ServiceInfo.FOREGROUND_SERVICE_TYPE_MICROPHONE or ServiceInfo.FOREGROUND_SERVICE_TYPE_LOCATION)
        val url = intent?.getStringExtra(EXTRA_URL)
        if (SamState.running.value) return START_NOT_STICKY
        if (url.isNullOrBlank()) {
            stopSelf()
            return START_NOT_STICKY
        }
        userId = intent.getStringExtra(EXTRA_USER) ?: userId
        mode = intent.getStringExtra(EXTRA_MODE) ?: mode

        player = Player(this)
        wake = try {
            WakeWord(this, BuildConfig.PICOVOICE_ACCESS_KEY)
        } catch (e: Exception) {
            SamState.log("wake word unavailable: ${e.message}")
            null
        }
        socket = SamSocket(OkHttpClient.Builder().pingInterval(15, TimeUnit.SECONDS).build(), this)
        socket.connect(url)
        mic = MicLoop(512, ::onFrame).also { it.start() }
        startLocation()
        scope.launch { SamState.debugText.collect { socket.send(DebugText(it)) } }
        scope.launch { SamState.modeRequests.collect { socket.send(SetMode(it)) } }
        scope.launch {
            while (isActive) {
                delay(2000)
                sendContext()
            }
        }
        SamState.running.value = true
        SamState.log("service started")
        return START_REDELIVER_INTENT
    }

    /** Mic thread. */
    private fun onFrame(frame: ShortArray) {
        val heard = controller.state == ListenController.State.IDLE && (wake?.detected(frame) ?: false)
        for (cmd in controller.onFrame(frame, heard, player.isBusy)) when (cmd) {
            Command.Earcon -> tone.startTone(ToneGenerator.TONE_PROP_BEEP, 120)
            Command.SendWake -> { socket.send(Wake); SamState.log("Hey Sam heard") }
            is Command.SendAudio -> socket.sendAudio(cmd.pcm)
            Command.SendAudioEnd -> socket.send(AudioEnd)
        }
    }

    override fun onOpen() {
        socket.send(TripStart(userId = userId, mode = mode))
        SamState.log("connected")
    }

    override fun onMessage(msg: ServerMsg) {
        when (msg) {
            is UtteranceStart -> if (gate.onStart(msg)) {
                player.begin(msg.sampleRate)
                SamState.log("Sam: ${msg.text}")
            } else {
                SamState.log("dropped stale: ${msg.text}")
            }
            is UtteranceEnd -> gate.onEnd(msg.id)
            is Navigate -> MapsLauncher.launch(this, msg)
            is ModeChanged -> { mode = msg.mode; SamState.mode.value = msg.mode }
            is ErrorMsg -> SamState.log("server error: ${msg.message}")
            is Latency -> SamState.log("latency ms ${msg.stages}")
        }
    }

    override fun onAudio(pcm: ByteArray) {
        if (gate.shouldPlayAudio()) player.write(pcm)
    }

    override fun onClosed() = SamState.log("disconnected — retrying")

    @SuppressLint("MissingPermission") // location permission is granted before the service starts
    private fun startLocation() {
        val lm = getSystemService(LocationManager::class.java)
        locationManager = lm
        try {
            lm.requestLocationUpdates(LocationManager.GPS_PROVIDER, 2000L, 0f, locationListener, Looper.getMainLooper())
        } catch (e: Exception) {
            SamState.log("GPS unavailable: ${e.message}")
        }
    }

    private fun sendContext() {
        val loc = lastLocation ?: return
        val speedKmh = if (loc.hasSpeed()) loc.speed * 3.6 else 0.0
        socket.send(Context(lat = loc.latitude, lng = loc.longitude, speedKmh = speedKmh,
            heading = if (loc.hasBearing()) loc.bearing.toDouble() else 0.0, isParked = speedKmh < 2.0))
    }

    private fun notification(): Notification {
        val nm = getSystemService(NotificationManager::class.java)
        nm.createNotificationChannel(NotificationChannel(CHANNEL, "Sam", NotificationManager.IMPORTANCE_LOW))
        return NotificationCompat.Builder(this, CHANNEL)
            .setSmallIcon(android.R.drawable.ic_btn_speak_now)
            .setContentTitle("Sam is riding with you")
            .setContentText("Say \"Hey Sam\"")
            .setOngoing(true)
            .build()
    }

    override fun onDestroy() {
        if (SamState.running.value) {
            socket.send(TripEnd)
            socket.close()
            mic.stop()
            wake?.close()
            player.release()
            locationManager?.removeUpdates(locationListener)
        }
        scope.cancel()
        tone.release()
        SamState.running.value = false
        SamState.log("service stopped")
        super.onDestroy()
    }
}
```

- [ ] **Step 7: Write `res/layout/activity_main.xml`**

```xml
<?xml version="1.0" encoding="utf-8"?>
<LinearLayout xmlns:android="http://schemas.android.com/apk/res/android"
    android:layout_width="match_parent" android:layout_height="match_parent"
    android:orientation="vertical" android:padding="16dp">

    <EditText android:id="@+id/serverUrl" android:layout_width="match_parent" android:layout_height="wrap_content"
        android:hint="wss://…/ws?token=…" android:inputType="textUri" />
    <EditText android:id="@+id/userId" android:layout_width="match_parent" android:layout_height="wrap_content"
        android:hint="user id" android:inputType="text" />
    <Spinner android:id="@+id/mode" android:layout_width="match_parent" android:layout_height="wrap_content" />

    <LinearLayout android:layout_width="match_parent" android:layout_height="wrap_content" android:orientation="horizontal">
        <Button android:id="@+id/start" android:layout_width="0dp" android:layout_weight="1"
            android:layout_height="wrap_content" android:text="Start trip" />
        <Button android:id="@+id/stop" android:layout_width="0dp" android:layout_weight="1"
            android:layout_height="wrap_content" android:text="Stop" />
    </LinearLayout>

    <LinearLayout android:layout_width="match_parent" android:layout_height="wrap_content" android:orientation="horizontal">
        <EditText android:id="@+id/debugText" android:layout_width="0dp" android:layout_weight="1"
            android:layout_height="wrap_content" android:hint="Type to Sam (dev)" android:inputType="text" />
        <Button android:id="@+id/send" android:layout_width="wrap_content" android:layout_height="wrap_content"
            android:text="Send" />
    </LinearLayout>

    <TextView android:id="@+id/status" android:layout_width="match_parent" android:layout_height="wrap_content"
        android:paddingTop="8dp" android:textStyle="bold" />
    <ScrollView android:layout_width="match_parent" android:layout_height="0dp" android:layout_weight="1">
        <TextView android:id="@+id/log" android:layout_width="match_parent" android:layout_height="wrap_content"
            android:fontFamily="monospace" android:textSize="12sp" />
    </ScrollView>
</LinearLayout>
```

- [ ] **Step 8: Write `MainActivity.kt`**

```kotlin
package ai.sam.app

import ai.sam.app.core.SamState
import android.Manifest
import android.annotation.SuppressLint
import android.content.Intent
import android.net.Uri
import android.os.Build
import android.os.Bundle
import android.os.PowerManager
import android.provider.Settings
import android.view.View
import android.widget.*
import androidx.activity.result.contract.ActivityResultContracts
import androidx.appcompat.app.AppCompatActivity
import androidx.core.content.ContextCompat
import androidx.lifecycle.lifecycleScope
import kotlinx.coroutines.launch

class MainActivity : AppCompatActivity() {
    private val modes = listOf("simple", "trip", "date")
    private val prefs by lazy { getSharedPreferences("sam", MODE_PRIVATE) }
    private lateinit var url: EditText
    private lateinit var user: EditText
    private lateinit var mode: Spinner

    private val permissions = registerForActivityResult(ActivityResultContracts.RequestMultiplePermissions()) { granted ->
        if (granted.values.all { it }) startSam() else SamState.log("permissions denied: $granted")
    }

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        setContentView(R.layout.activity_main)
        url = findViewById(R.id.serverUrl)
        user = findViewById(R.id.userId)
        mode = findViewById(R.id.mode)
        url.setText(prefs.getString("url", ""))
        user.setText(prefs.getString("user", "driver"))
        mode.adapter = ArrayAdapter(this, android.R.layout.simple_spinner_dropdown_item, modes)
        mode.setSelection(modes.indexOf(prefs.getString("mode", "simple")).coerceAtLeast(0))
        mode.onItemSelectedListener = object : AdapterView.OnItemSelectedListener {
            override fun onItemSelected(p: AdapterView<*>?, v: View?, pos: Int, id: Long) {
                if (SamState.running.value && modes[pos] != SamState.mode.value) SamState.modeRequests.tryEmit(modes[pos])
            }
            override fun onNothingSelected(p: AdapterView<*>?) {}
        }

        findViewById<Button>(R.id.start).setOnClickListener { requestAndStart() }
        findViewById<Button>(R.id.stop).setOnClickListener { stopService(Intent(this, SamService::class.java)) }
        val debug = findViewById<EditText>(R.id.debugText)
        findViewById<Button>(R.id.send).setOnClickListener {
            debug.text.toString().takeIf { it.isNotBlank() }?.let { SamState.debugText.tryEmit(it) }
            debug.setText("")
        }

        val status = findViewById<TextView>(R.id.status)
        val log = findViewById<TextView>(R.id.log)
        lifecycleScope.launch { SamState.log.collect { log.text = it.asReversed().joinToString("\n") } }
        lifecycleScope.launch {
            SamState.mode.collect { m ->
                status.text = "Mode: $m"
                mode.setSelection(modes.indexOf(m).coerceAtLeast(0))
            }
        }
    }

    private fun requestAndStart() {
        prefs.edit().putString("url", url.text.toString()).putString("user", user.text.toString())
            .putString("mode", modes[mode.selectedItemPosition]).apply()
        val needed = mutableListOf(Manifest.permission.RECORD_AUDIO, Manifest.permission.ACCESS_FINE_LOCATION)
        if (Build.VERSION.SDK_INT >= 33) needed += Manifest.permission.POST_NOTIFICATIONS
        permissions.launch(needed.toTypedArray())
    }

    @SuppressLint("BatteryLife")
    private fun startSam() {
        if (!Settings.canDrawOverlays(this)) {
            SamState.log("allow 'Display over other apps' so Sam can open Maps, then tap Start again")
            startActivity(Intent(Settings.ACTION_MANAGE_OVERLAY_PERMISSION, Uri.parse("package:$packageName")))
            return
        }
        val power = getSystemService(PowerManager::class.java)
        if (!power.isIgnoringBatteryOptimizations(packageName)) {
            startActivity(Intent(Settings.ACTION_REQUEST_IGNORE_BATTERY_OPTIMIZATIONS, Uri.parse("package:$packageName")))
        }
        val intent = Intent(this, SamService::class.java)
            .putExtra(SamService.EXTRA_URL, url.text.toString().trim())
            .putExtra(SamService.EXTRA_USER, user.text.toString().trim().ifBlank { "driver" })
            .putExtra(SamService.EXTRA_MODE, modes[mode.selectedItemPosition])
        ContextCompat.startForegroundService(this, intent)
    }
}
```

- [ ] **Step 9: Build on the HPC**

Run: `scripts/sync-hpc.sh && scripts/hpc.sh "cd android && ./gradlew :app:testDebugUnitTest :app:assembleDebug"`
Expected: `BUILD SUCCESSFUL`; APK at `android/app/build/outputs/apk/debug/app-debug.apk`.

- [ ] **Step 10: Install Android platform-tools on the Mac (~15 MB, no Homebrew needed)**

```bash
mkdir -p ~/Library/Android && cd ~/Library/Android
curl -L -o pt.zip https://dl.google.com/android/repository/platform-tools-latest-darwin.zip
unzip -q -o pt.zip && rm pt.zip
~/Library/Android/platform-tools/adb version
```
Expected: `Android Debug Bridge version …`.

- [ ] **Step 11: Write `scripts/install-apk.sh`**

```bash
#!/usr/bin/env bash
# Copies the debug APK from the HPC and installs it on the USB-connected phone.
set -euo pipefail
cd "$(dirname "$0")/.."
source scripts/hpc.env
ADB="${ADB:-$HOME/Library/Android/platform-tools/adb}"
TMP="$(mktemp -d)"
scp -i "$HPC_KEY" -q "$HPC_USER@$HPC_HOST:$HPC_DIR/android/app/build/outputs/apk/debug/app-debug.apk" "$TMP/sam.apk"
"$ADB" install -r "$TMP/sam.apk"
rm -rf "$TMP"
```

Run: `chmod +x scripts/install-apk.sh`

- [ ] **Step 12: Commit**

```bash
git add android/ scripts/install-apk.sh
git commit -m "feat: phone runtime (mic, wake word, player, service, UI)"
```

---

### Task 19: Desk end-to-end on the phone

Manual verification against the real server (Evon on the H100) with the phone on a desk. Record results in `docs/benchmarks.md`.

**Files:**
- Modify: `docs/benchmarks.md` (append results)

- [ ] **Step 1: Expose the server to the phone**

If the phone's Wi-Fi can reach the HPC LAN, use `ws://172.16.0.77:8080/ws` (token in the app's access-token field). Otherwise start a tunnel on the HPC (ngrok is installed there):
```bash
scripts/hpc.sh "tmux new-session -d -s sam-tunnel 'ngrok http 8080 --inspect=false --log stdout'"
scripts/hpc.sh "sleep 5; curl -s localhost:4040/api/tunnels | grep -o 'https://[^\"]*'"
```
URL for the app: `wss://<printed-host>/ws`; paste the token into the app's **access token** field (read it with `scripts/hpc.sh "grep SAM_ACCESS_TOKEN server/.env"`).

- [ ] **Step 2: Install and start**

Connect the phone over USB with USB debugging on, then `scripts/install-apk.sh`. In the app: paste the URL and access token, user id `rajvansh`, mode `simple`, tap **Start trip**, grant microphone, location, notifications and "Display over other apps", allow ignoring battery optimisation, then tap **Start trip** again.
Expected log: `service started`, `connected`.

- [ ] **Step 3: Typed turn** — type `Agla petrol pump kitni door hai?` and tap **Send**.
Expected: `Sam: …` lines naming a real nearby pump with a distance, a beep per sentence from the speaker (FakeTts), and a `latency ms {…}` line.

- [ ] **Step 4: Navigation hand-off** — type `Mysuru chalo`.
Expected: Google Maps opens in navigation to Mysuru; the server log shows a trip destination update. Then type `Raaste mein petrol pump?` → pumps along the route; then `Haan, pehle wala add karo` → Maps reopens with a waypoint.

- [ ] **Step 5: Mode switch** — type `Date mode on karo`. Expected: status shows `Mode: date`; the spinner changes. Pick `trip` in the spinner → status shows `Mode: trip`.

- [ ] **Step 6: Voice path with the screen off** — restart the server with a dev transcript so voice turns work before Prisma:
```bash
scripts/hpc.sh "tmux kill-session -t sam-server; tmux new-session -d -s sam-server 'cd server && SAM_FAKE_TRANSCRIPT=\"Agla petrol pump kitni door hai?\" uv run uvicorn sam.app:app --host 0.0.0.0 --port 8080 --no-access-log 2>&1 | tee -a ../server.log'"
```
Lock the phone. Say "Hey Sam", then any sentence, then stay quiet.
Expected: earcon beep, then reply beeps within ~1–2 s; the log (after unlocking) shows `Hey Sam heard` and a `latency ms` line containing `stt_final`.

- [ ] **Step 7: Reconnect** — on the HPC run `tmux kill-session -t sam-tunnel` (or `sam-server`), wait for `disconnected — retrying`, start it again (Step 1 / Task 14 Step 8). Expected: `connected` reappears without touching the phone, and the next typed question still knows the destination (`Kitna time aur?` answers with the remaining km).

- [ ] **Step 8: False-wake spot check** — leave the app running for 15 minutes beside normal conversation and music. Count `Hey Sam heard` lines that weren't intended. Record the count (target from spec: ≤ 1 per hour).

- [ ] **Step 9: Commit results**

```bash
git add docs/benchmarks.md
git commit -m "docs: desk end-to-end results for voice core"
```

---

### Task 20: First drive (smoke test)

Short drive (passenger operates the phone, driver never touches it). Goal: prove audio routing and GPS in a real car before the Gnani adapters land.

- [ ] **Step 1:** Phone in a dashboard mount, paired to the car over Bluetooth, app started in `trip` mode over the tunnel URL.
- [ ] **Step 2:** Passenger types `Hubli chalo` (or a nearby destination). Expected: Maps navigation starts; Sam's beeps play through the car speakers and music ducks while they play.
- [ ] **Step 3:** At steady speed, passenger types `Agla petrol pump?` twice, 5 km apart. Expected: the distance shrinks by about 5 km; the second answer arrives faster (served from the corridor cache).
- [ ] **Step 4:** Say "Hey Sam" from the driver's seat with the windows closed, then with music on. Record whether the phone's mic hears the wake word in each case.
- [ ] **Step 5:** Drive through a dead zone if one is on the route. Expected: `disconnected — retrying`, then `connected` again with the trip resumed.
- [ ] **Step 6:** Append observations (latency lines, wake word hit rate, audio routing issues) to `docs/benchmarks.md` and commit:

```bash
git add docs/benchmarks.md
git commit -m "docs: first drive smoke test results"
```

---

## After this plan

- **Gnani speech adapters (next plan, once the API key arrives):** `PrismaStt` and `TimbreTts` implementing `SttAdapter`/`TtsAdapter` with the `gnani-vachana` SDK (Prisma streaming: 16 kHz PCM16, 512-sample frames, real-time cadence; Timbre `timbre-v2.5` realtime at 16 kHz linear PCM). Swap them in `create_app`, then re-run Task 19 Steps 3–8 for real voice turns and the ~1 s latency target. Also pre-generate the offline phrase clips (spec §10) and copy the route corridor to the phone for offline answers.
- **Sub-project 1 is "done" (spec §11)** only when "Hey Sam, how far's the next petrol pump?" is answered through the car speakers in under ~1 s with the screen off using Prisma, Evon and Timbre.
