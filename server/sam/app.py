import logging
import secrets
from contextlib import asynccontextmanager
from dataclasses import dataclass
from pathlib import Path

import httpx
from fastapi import FastAPI, WebSocket, WebSocketDisconnect

from sam.adapters.base import LlmAdapter, SttAdapter, TtsAdapter
from sam.adapters.fake import EchoLlm, FakeStt, FakeTts
from sam.adapters.gnani import GnaniMeter, PrismaStt, TimbreTts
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


def speech_adapters(settings: Settings, http: httpx.AsyncClient) -> tuple[SttAdapter, TtsAdapter]:
    if not settings.gnani_api_key:
        return FakeStt(settings.fake_transcript), FakeTts()
    meter = GnaniMeter(Path(settings.gnani_usage_log), settings.gnani_daily_call_limit)
    return (PrismaStt(http, settings.gnani_api_key, meter, language=settings.stt_language),
            TimbreTts(http, settings.gnani_api_key, meter, Path(settings.tts_cache_dir),
                      voice=settings.tts_voice, language=settings.tts_language))


def create_app(deps: Deps | None = None, settings: Settings | None = None) -> FastAPI:
    settings = settings or Settings()

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        if deps is not None:
            app.state.deps = deps
            yield
            return
        if len(settings.access_token) < 16 or settings.access_token == "dev-token":
            raise RuntimeError("Set SAM_ACCESS_TOKEN (16+ random characters) before starting the server")
        async with httpx.AsyncClient() as http:
            store = await PgTripStore.connect(settings.database_url) if settings.database_url else MemoryTripStore()
            llm = EchoLlm() if settings.use_echo_llm else OpenAICompatLlm(
                settings.llm_base_url, settings.llm_api_key, settings.llm_model)
            stt, tts = speech_adapters(settings, http)
            app.state.deps = Deps(
                stt=stt,
                llm=llm,
                tts=tts,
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
    async def ws(websocket: WebSocket) -> None:
        d: Deps = websocket.app.state.deps
        # Header only: query strings leak into access logs and tunnel inspectors.
        token = websocket.headers.get("authorization", "").removeprefix("Bearer ").strip()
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
