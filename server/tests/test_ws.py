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
