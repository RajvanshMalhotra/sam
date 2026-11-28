import asyncio
import io
import logging
import secrets
import signal
import time
from contextlib import asynccontextmanager
from dataclasses import dataclass, field
from pathlib import Path

import httpx
import base64

from fastapi import FastAPI, HTTPException, Query, Request, Response, WebSocket, WebSocketDisconnect
from fastapi.staticfiles import StaticFiles

from sam.adapters.base import LlmAdapter, SttAdapter, TtsAdapter
from sam.adapters.fake import EchoLlm, FakeStt, FakeTts
from sam.adapters.gnani import GnaniCloner, GnaniMeter, PrismaStt, TimbreTts
from sam.adapters.openai_compat import OpenAICompatLlm
from sam.config import Settings
from sam.google_places import PlacesClient
from sam.memory import Mem0Memory, Memory, NoMemory
from sam.google_routes import RouteNotFound, RoutesClient
from sam.navigator import Navigator
from sam.session import Session
from sam.store import MemoryTripStore, PgTripStore, TripStore
from sam.swiggy import SwiggyAuth, SwiggyFood
from sam.zomato import TOKEN_URL as ZOMATO_TOKEN_URL, Zomato
from sam.endpointing import TurnEnd
from sam.openreq import OpenRequest
from sam.hint import ToolHint
from sam.wake import PersonalWake, sounds_like_hey_sam
from sam.triplog import TripLog
from sam.shopping import ShoppingLists
from sam.voices import CONSENT_LINE, CONSENT_LINE_F, MAX_SAMPLE_S, MIN_SAMPLE_S, RELATIONS, Voice, VoiceStore, consent_heard
from sam.weather import Weather
from sam.web_search import WebSearch
from sam.telegram import Telegram
from sam.whatsapp import TwilioWhatsApp, WhatsApp
from sam.pickups import Pickups
from sam.taste import Taste

WEB_DIR = Path(__file__).parent / "web"
ASSETS = Path(__file__).parents[2] / "android/app/src/main/assets"  # same models as the phone

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")


log = logging.getLogger(__name__)
VOICE_CHECK_S = 25   # each of Gnani's two steps in adding a voice: the line heard, then the voice taken


def _dump_tasks() -> None:
    for task in asyncio.all_tasks():
        buf = io.StringIO()
        task.print_stack(limit=10, file=buf)
        log.warning("task %s\n%s", task.get_name(), buf.getvalue())


@dataclass
class Deps:
    stt: SttAdapter
    llm: LlmAdapter
    tts: TtsAdapter
    store: TripStore
    routes: RoutesClient
    places: PlacesClient
    search: WebSearch | None = None
    memory: Memory = field(default_factory=NoMemory)
    triplog: TripLog | None = None
    food: SwiggyFood | None = None
    meals: Zomato | None = None
    wake: PersonalWake | None = None
    turn_end: TurnEnd | None = None
    open_request: OpenRequest | None = None
    hint: ToolHint | None = None
    corridor_km: float = 50.0
    access_token: str = "dev-token"
    turn_llm: LlmAdapter | None = None   # the thinking one, for turns; None = llm
    early_lookups: bool = False
    whatsapp: WhatsApp | TwilioWhatsApp | None = None
    telegram: Telegram | None = None
    voices: VoiceStore | None = None
    cloner: GnaniCloner | None = None
    weather: Weather | None = None
    shopping: ShoppingLists | None = None
    taste: Taste | None = None
    pickups: Pickups | None = None
    guardian_scale: float = 1.0


def _latlng(s: str) -> tuple[float, float]:
    lat, lng = (float(x) for x in s.split(","))
    if not (-90 <= lat <= 90 and -180 <= lng <= 180):
        raise ValueError(s)
    return lat, lng


def whatsapp_from(settings: Settings, http: httpx.AsyncClient) -> WhatsApp | TwilioWhatsApp | None:
    """The server's own WhatsApp sender, or None: then the phone writes the message in its WhatsApp."""
    s = settings
    if s.whatsapp_provider == "twilio" and s.twilio_account_sid and s.twilio_auth_token and s.whatsapp_to:
        return TwilioWhatsApp(http, s.twilio_account_sid, s.twilio_auth_token, s.whatsapp_to, s.twilio_whatsapp_from)
    if s.whatsapp_provider == "meta" and s.whatsapp_token and s.whatsapp_phone_number_id and s.whatsapp_to:
        return WhatsApp(http, s.whatsapp_token, s.whatsapp_phone_number_id, s.whatsapp_to)
    return None


def telegram_from(settings: Settings, http: httpx.AsyncClient) -> Telegram | None:
    """Sam's Telegram bot, writing to the driver's chat, or None until both are set."""
    if settings.telegram_bot_token and settings.telegram_chat_id:
        return Telegram(http, settings.telegram_bot_token, settings.telegram_chat_id)
    return None


def speech_adapters(settings: Settings, http: httpx.AsyncClient) -> tuple[SttAdapter, TtsAdapter, GnaniCloner | None]:
    if not settings.gnani_api_key:
        return FakeStt(settings.fake_transcript), FakeTts(), None
    meter = GnaniMeter(Path(settings.gnani_usage_log), settings.gnani_daily_call_limit)
    return (PrismaStt(http, settings.gnani_api_key, meter, language=settings.stt_language),
            TimbreTts(http, settings.gnani_api_key, meter, Path(settings.tts_cache_dir),
                      voice=settings.tts_voice, language=settings.tts_language),
            # its own cache: Timbre's doubles as "Sam's voice, never a wake word", and a cloned voice may be theirs
            GnaniCloner(http, settings.gnani_api_key, meter, Path(settings.voices_dir) / "said"))


def memory_from(settings: Settings) -> Memory:
    if not settings.memory_enabled:
        return NoMemory()
    return Mem0Memory.create(llm_base_url=settings.llm_base_url, llm_api_key=settings.llm_api_key,
                             llm_model=settings.llm_model, embed_base_url=settings.embed_base_url,
                             embed_model=settings.embed_model, embed_dims=settings.embed_dims,
                             path=settings.memory_path)


def triplog_from(settings: Settings) -> TripLog | None:
    return TripLog(Path(settings.triplog_dir), bytes.fromhex(settings.triplog_key)) if settings.triplog_key else None


def wake_from(settings: Settings) -> PersonalWake | None:
    if not (settings.oww_python and settings.oww_dir):
        return None
    return PersonalWake(Path(settings.wake_dir), python=settings.oww_python, workdir=Path(settings.oww_dir),
                        script=Path(__file__).resolve().parents[2] / "infra/hpc/oww/personal.py",
                        extra_negatives=Path(settings.tts_cache_dir))   # Sam's own voice must never wake him


def log_tools(on: bool) -> None:
    logging.getLogger("sam.tools").setLevel(logging.INFO if on else logging.WARNING)


def create_app(deps: Deps | None = None, settings: Settings | None = None) -> FastAPI:
    settings = settings or Settings()
    log_tools(settings.log_tools)

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        if deps is not None:
            app.state.deps = deps
            yield
            return
        if len(settings.access_token) < 16 or settings.access_token == "dev-token":
            raise RuntimeError("Set SAM_ACCESS_TOKEN (16+ random characters) before starting the server")
        # `kill -USR1 <pid>` logs where every task is waiting, for diagnosing a stuck turn
        asyncio.get_running_loop().add_signal_handler(signal.SIGUSR1, _dump_tasks)
        async with httpx.AsyncClient() as http:
            store = await PgTripStore.connect(settings.database_url) if settings.database_url else MemoryTripStore()
            llm = EchoLlm() if settings.use_echo_llm else OpenAICompatLlm(
                settings.llm_base_url, settings.llm_api_key, settings.llm_model)
            stt, tts, cloner = speech_adapters(settings, http)
            budget = settings.llm_thinking_budget
            turn_llm = OpenAICompatLlm(settings.llm_base_url, settings.llm_api_key, settings.llm_model,
                                       enable_thinking=True, max_tokens=300 + budget, thinking_budget=budget
                                       ) if budget > 0 and not settings.use_echo_llm else None
            app.state.deps = Deps(
                stt=stt,
                llm=llm,
                tts=tts,
                store=store,
                routes=RoutesClient(http, settings.google_maps_api_key),
                places=PlacesClient(http, settings.google_maps_api_key),
                search=WebSearch(http, settings.firecrawl_api_key) if settings.firecrawl_api_key else None,
                memory=memory_from(settings),
                triplog=triplog_from(settings),
                food=SwiggyFood(http, SwiggyAuth(http, Path(settings.swiggy_token_path))),
                meals=Zomato(SwiggyFood(http, SwiggyAuth(http, Path(settings.zomato_token_path), ZOMATO_TOKEN_URL, form=True))),
                wake=wake_from(settings),
                turn_end=TurnEnd(Path(settings.eou_model_dir) if settings.eou_model_dir else None),
                open_request=OpenRequest(settings.open_model_dir or None),
                hint=ToolHint(http, settings.laya_url) if settings.laya_url else None,
                corridor_km=settings.corridor_km,
                access_token=settings.access_token,
                turn_llm=turn_llm,
                early_lookups=settings.early_lookups,
                whatsapp=whatsapp_from(settings, http), telegram=telegram_from(settings, http),
                voices=VoiceStore(Path(settings.voices_dir)) if cloner else None,
                cloner=cloner,
                weather=Weather(http),
                shopping=ShoppingLists(Path(settings.shopping_dir)),
                taste=Taste(Path(settings.taste_dir)),
                pickups=Pickups(Path(settings.pickups_dir)),
                guardian_scale=settings.guardian_scale,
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

    def personal_wake(request: Request) -> PersonalWake:
        d: Deps = request.app.state.deps
        token = request.headers.get("authorization", "").removeprefix("Bearer ").strip()
        if not secrets.compare_digest(token, d.access_token):
            raise HTTPException(401)
        if d.wake is None:
            raise HTTPException(503, "personal wake word is not set up on this server")
        return d.wake

    @app.post("/wake/check")
    async def wake_check(request: Request) -> dict:
        """One clip recorded as "Hey Sam" (16 kHz mono PCM16, base64): what Prisma heard, and whether it was that."""
        personal_wake(request)
        body = await request.json()
        try:
            pcm = base64.b64decode(body.get("pcm", ""))
        except (ValueError, TypeError) as e:
            raise HTTPException(400, str(e))
        if not 0 < len(pcm) <= 5 * 32000:
            raise HTTPException(400, "one short clip")

        async def chunks():
            for i in range(0, len(pcm), 3200):
                yield pcm[i:i + 3200]
        heard = await request.app.state.deps.stt.transcribe(chunks())
        return {"heard": heard, "hey_sam": sounds_like_hey_sam(heard)}

    @app.post("/wake/enroll", status_code=202)
    async def wake_enroll(request: Request) -> dict:
        """The user's "Hey Sam"s and 30 s of ordinary talk (16 kHz mono PCM16, base64); training starts."""
        wake = personal_wake(request)
        body = await request.json()
        try:
            await wake.enroll(str(body.get("user_id", "")), [base64.b64decode(p) for p in body.get("positives", [])],
                              base64.b64decode(body.get("talk", "")),
                              [base64.b64decode(p) for p in body.get("near", [])])
        except (ValueError, TypeError) as e:
            raise HTTPException(400, str(e))
        return {"status": "training"}

    @app.get("/wake/personal")
    async def wake_personal(request: Request, user_id: str, response: Response) -> dict:
        state, model = personal_wake(request).status(user_id)
        if state == "none":
            raise HTTPException(404)
        if state == "training":
            response.status_code = 202
            return {"status": "training"}
        if state == "failed":
            raise HTTPException(500, model["error"] if model else "training failed")
        return model

    @app.delete("/wake/personal", status_code=204)
    async def wake_forget(request: Request, user_id: str) -> Response:
        personal_wake(request).forget(user_id)
        return Response(status_code=204)

    def voice_store(request: Request) -> tuple[Deps, VoiceStore]:
        d: Deps = request.app.state.deps
        token = request.headers.get("authorization", "").removeprefix("Bearer ").strip()
        if not secrets.compare_digest(token, d.access_token):
            raise HTTPException(401)
        if d.voices is None or d.cloner is None:
            raise HTTPException(503, "voice cloning is not set up on this server")
        return d, d.voices

    @app.get("/voices")
    async def voices_list(request: Request, user_id: str) -> dict:
        _, store = voice_store(request)
        return {"voices": [{"name": v.name, "relation": v.relation} for v in store.list(user_id)],
                "selected": store.selected(user_id), "consent_line": CONSENT_LINE, "consent_line_f": CONSENT_LINE_F,
                "relations": list(RELATIONS)}

    @app.post("/voices", status_code=201)
    async def voices_add(request: Request) -> dict:
        """A voice, recorded live by its owner reading the consent line (16 kHz mono PCM16, base64). Prisma must hear
        that line in it, or nothing is kept: a voice is never cloned off some other clip."""
        d, store = voice_store(request)
        body = await request.json()
        user_id, name = str(body.get("user_id", "")).strip(), str(body.get("name", "")).strip()[:40]
        relation = str(body.get("relation", "other"))
        gender = "female" if body.get("gender") == "female" else "male"
        if not user_id or not name or relation not in RELATIONS or name.casefold() == "sam":
            raise HTTPException(400, "user_id, a name (not Sam) and a relation")
        try:
            pcm = base64.b64decode(body.get("pcm", ""))
        except (ValueError, TypeError) as e:
            raise HTTPException(400, str(e))
        pcm = pcm[: len(pcm) // 2 * 2][: MAX_SAMPLE_S * 32000]
        if len(pcm) < MIN_SAMPLE_S * 32000:
            raise HTTPException(400, f"record at least {MIN_SAMPLE_S} seconds")

        async def chunks():
            for i in range(0, len(pcm), 3200):
                yield pcm[i:i + 3200]
        # bounded, so the phone hears back well inside its 60 s wait instead of timing out as "can't reach Sam"
        try:
            heard = await asyncio.wait_for(d.stt.transcribe(chunks(), language_hint="hi-IN"), VOICE_CHECK_S)
        except Exception as e:
            log.warning("consent check failed: %s", e.__class__.__name__)
            raise HTTPException(502, "Gnani couldn't check the recording right now; try again")
        if not consent_heard(heard):
            raise HTTPException(422, {"reason": "consent_not_heard", "heard": heard})
        try:
            embedding = await asyncio.wait_for(d.cloner.embed(pcm), VOICE_CHECK_S)
        except Exception as e:
            log.warning("voice embedding failed: %s", e.__class__.__name__)
            raise HTTPException(502, "Gnani couldn't take that voice right now; try again")
        voice = Voice(name=name, relation=relation, gender=gender, embedding=embedding, created=time.time())
        store.save(user_id, voice)
        # the voice they just recorded is the one they want to hear: it wasn't picked, and Sam stayed in his own
        # voice trip after trip (2026-10-21)
        store.select(user_id, name)

        async def warm():   # the short lines Sam says while he thinks, ready in this voice before the first trip
            from sam.turn import FILLERS
            for line in FILLERS:
                try:
                    await d.cloner.speak(line, voice.embedding, voice.key)
                except Exception:
                    log.warning("filler not prepared in %s's voice", name)
                    return
        request.app.state.warming = asyncio.create_task(warm())
        return {"name": name, "heard": heard}

    @app.put("/voices/selected", status_code=204)
    async def voices_select(request: Request) -> Response:
        """Sam's voice from the next trip on, picked in settings with no trip running; null is his own voice."""
        _, store = voice_store(request)
        body = await request.json()
        user_id, name = str(body.get("user_id", "")).strip(), body.get("name")
        if not user_id:
            raise HTTPException(400, "user_id")
        if name is not None and not any(v.name.casefold() == str(name).strip().casefold() for v in store.list(user_id)):
            raise HTTPException(404)
        store.select(user_id, str(name).strip() if name else None)
        return Response(status_code=204)

    @app.delete("/shopping", status_code=204)
    async def shopping_clear(request: Request, user_id: str) -> Response:
        """Bought: the list emptied on the phone's list screen."""
        if not secrets.compare_digest(request.headers.get("authorization", "").removeprefix("Bearer ").strip(),
                                      request.app.state.deps.access_token):
            raise HTTPException(401)
        if request.app.state.deps.shopping is not None and user_id.strip():
            request.app.state.deps.shopping.clear(user_id.strip())
        return Response(status_code=204)

    @app.delete("/voices", status_code=204)
    async def voices_delete(request: Request, user_id: str, name: str) -> Response:
        _, store = voice_store(request)
        if not store.delete(user_id, name):
            raise HTTPException(404)
        return Response(status_code=204)

    @app.get("/route")
    async def route(request: Request, start: str, end: str, via: list[str] = Query(default=[])) -> dict:
        """The drive for the map on Sam's own screen, turn by turn: one Routes call per destination (and per
        re-route), so the driver never leaves Sam's screen for Google Maps. Points are "lat,lng"."""
        d: Deps = request.app.state.deps
        if not secrets.compare_digest(request.headers.get("authorization", "").removeprefix("Bearer ").strip(),
                                      d.access_token):
            raise HTTPException(401)
        if d.routes is None:
            raise HTTPException(503, "routes are not set up on this server")
        try:
            a, b = _latlng(start), _latlng(end)
            stops = [_latlng(v) for v in via][:8]
        except ValueError:
            raise HTTPException(400, "points are lat,lng")
        try:
            r = await d.routes.compute(a, b, "", via=stops, steps=True)
        except RouteNotFound:
            raise HTTPException(404, "no driving route")
        except httpx.HTTPError as e:
            log.warning("route failed: %s", e.__class__.__name__)
            raise HTTPException(502, "Google couldn't route that just now")
        return {"distance_m": r.distance_m, "duration_s": r.duration_s,
                "points": [[round(p[0], 6), round(p[1], 6)] for p in r.points],
                "steps": [{"lat": s.start[0], "lng": s.start[1], "distance_m": s.distance_m, "maneuver": s.maneuver,
                           "instruction": s.instruction} for s in r.steps]}

    @app.websocket("/ws")
    async def ws(websocket: WebSocket) -> None:
        d: Deps = websocket.app.state.deps
        # Headers only: query strings leak into access logs and tunnel inspectors. The phone sends
        # Authorization; browsers can't, so the test page offers the subprotocols ["sam", token].
        token = websocket.headers.get("authorization", "").removeprefix("Bearer ").strip()
        offered = [p.strip() for p in websocket.headers.get("sec-websocket-protocol", "").split(",")]
        if not token and len(offered) == 2 and offered[0] == "sam":
            token = offered[1]
        if not secrets.compare_digest(token, d.access_token):
            await websocket.close(code=4401)
            return
        await websocket.accept(subprotocol="sam" if offered[0] == "sam" else None)
        session = Session(
            websocket.send_text, websocket.send_bytes,
            stt=d.stt, llm=d.llm, tts=d.tts, store=d.store,
            navigator=Navigator(d.routes, d.places, d.corridor_km), search=d.search, memory=d.memory, triplog=d.triplog,
            food=d.food, meals=d.meals, turn_end=d.turn_end, hint=d.hint, open_request=d.open_request, turn_llm=d.turn_llm,
            turn_timeout=25.0 if d.turn_llm else 15.0,   # thinking: 2 turns in 198 took over 15 s under load
            early_lookups=d.early_lookups, whatsapp=d.whatsapp, telegram=d.telegram, voices=d.voices, cloner=d.cloner, weather=d.weather,
            shopping=d.shopping, taste=d.taste, pickups=d.pickups, guardian_scale=d.guardian_scale,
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

    app.mount("/web/oww", StaticFiles(directory=ASSETS / "oww", check_dir=False), name="oww")
    app.mount("/web/vad", StaticFiles(directory=ASSETS / "vad", check_dir=False), name="vad")
    app.mount("/web", StaticFiles(directory=WEB_DIR, html=True, check_dir=False), name="web")
    return app


app = create_app()
