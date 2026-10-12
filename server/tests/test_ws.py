import pytest
from fastapi.testclient import TestClient
from starlette.websockets import WebSocketDisconnect

from sam.adapters.fake import EchoLlm, FakeStt, FakeTts
from sam.app import Deps, create_app
from sam.config import Settings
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


AUTH = {"Authorization": "Bearer secret"}


def test_rejects_wrong_token():
    with client() as c:
        with pytest.raises(WebSocketDisconnect):
            with c.websocket_connect("/ws", headers={"Authorization": "Bearer wrong"}) as ws:
                ws.send_json({"type": "trip.start", "user_id": "intruder"})
                ws.receive_json()  # an accepted connection would answer mode.changed here


def test_rejects_token_in_query_string():
    """Query strings end up in access logs and tunnel inspectors; only the header counts."""
    with client() as c:
        with pytest.raises(WebSocketDisconnect):
            with c.websocket_connect("/ws?token=secret") as ws:
                ws.send_json({"type": "trip.start", "user_id": "intruder"})
                ws.receive_json()  # an accepted connection would answer mode.changed here


def test_refuses_to_start_without_a_strong_token():
    app = create_app(settings=Settings(_env_file=None, access_token="dev-token"))
    with pytest.raises(RuntimeError, match="SAM_ACCESS_TOKEN"):
        with TestClient(app):
            pass


def test_typed_question_gets_spoken_reply():
    with client() as c, c.websocket_connect("/ws", headers=AUTH) as ws:
        ws.send_json({"type": "trip.start", "user_id": "u1"})
        assert ws.receive_json() == {"type": "mode.changed", "mode": "simple"}
        ws.send_json({"type": "debug.text", "text": "chai"})
        start = ws.receive_json()
        assert start["type"] == "utterance.start" and start["text"] == "Aapne kaha: chai."
        assert len(ws.receive_bytes()) == 6400
        assert ws.receive_json()["type"] == "utterance.end"
        assert ws.receive_json()["type"] == "debug.latency"


def test_browser_sends_token_as_websocket_subprotocol():
    """Browsers can't set headers on a WebSocket; the test page offers ["sam", token] instead."""
    with client() as c:
        with c.websocket_connect("/ws", subprotocols=["sam", "secret"]) as ws:
            assert ws.accepted_subprotocol == "sam"
            ws.send_json({"type": "trip.start", "user_id": "browser"})
            assert ws.receive_json()["type"] == "mode.changed"


def test_rejects_wrong_subprotocol_token():
    with client() as c:
        with pytest.raises(WebSocketDisconnect):
            with c.websocket_connect("/ws", subprotocols=["sam", "wrong"]) as ws:
                ws.send_json({"type": "trip.start", "user_id": "intruder"})
                ws.receive_json()


def test_serves_the_test_page_and_wake_word_models():
    with client() as c:
        page = c.get("/web/")
        assert page.status_code == 200 and "Hey Sam" in page.text
        assert c.get("/web/oww/hey_sam.onnx").status_code == 200
        assert c.get("/web/vad/silero_vad.onnx").status_code == 200
