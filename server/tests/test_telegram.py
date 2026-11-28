import json

import httpx
import respx

from sam.adapters.base import ToolCall
from sam.google_places import Place
from sam.navigator import UnknownPlace
from sam.telegram import TELEGRAM_URL, Telegram
from sam.tools import TOOLS, ToolBox

HOTEL = Place(id="ChIJ-hotel", name="Maa Gayatri Dham", location=(27.58, 77.69), rating=4.8, open_now=True,
              address="Raman Reti, Vrindavan")
SEND = TELEGRAM_URL.format(token="123:ABC", method="sendMessage")


class Known:
    def place(self, place_id):
        if place_id != HOTEL.id:
            raise UnknownPlace(place_id)
        return HOTEL

    def known_places(self):
        return [HOTEL]


def call(**args):
    return ToolCall(id="1", name="send_telegram", arguments={"text": "Vrindavan hotel", **args})


def test_telegram_is_a_tool():
    assert "send_telegram" in [t["function"]["name"] for t in TOOLS]


@respx.mock
async def test_the_best_hotel_goes_to_their_telegram_with_its_maps_link():
    route = respx.post(SEND).mock(return_value=httpx.Response(200, json={"ok": True, "result": {"message_id": 7}}))
    async with httpx.AsyncClient() as http:
        box = ToolBox(Known(), telegram=Telegram(http, "123:ABC", "555"))
        out = await box.run(call(place_ids=[HOTEL.id]))
    body = json.loads(route.calls.last.request.content)
    assert body["chat_id"] == "555" and "Maa Gayatri Dham" in body["text"]
    assert "query_place_id=ChIJ-hotel" in body["text"]
    assert out.result == {"sent_to_telegram": {"places": ["Maa Gayatri Dham"]}} and "Telegram" in out.say


@respx.mock
async def test_a_chat_that_never_started_the_bot_is_said_plainly():
    respx.post(SEND).mock(return_value=httpx.Response(403, json={
        "ok": False, "error_code": 403, "description": "Forbidden: bot can't initiate conversation with a user"}))
    async with httpx.AsyncClient() as http:
        out = await ToolBox(Known(), telegram=Telegram(http, "123:ABC", "555")).run(call())
    assert out.result["reason"] == "not_started" and "start" in out.say.lower()


async def test_without_a_bot_sam_says_telegram_isnt_set_up():
    out = await ToolBox(Known()).run(call())
    assert out.result["error"] == "telegram_not_set_up"


def test_the_server_sets_up_telegram_from_settings():
    from sam.app import telegram_from
    from sam.config import Settings
    http = httpx.AsyncClient()
    assert telegram_from(Settings(telegram_bot_token="", telegram_chat_id=""), http) is None
    assert isinstance(telegram_from(Settings(telegram_bot_token="123:ABC", telegram_chat_id="555"), http), Telegram)
