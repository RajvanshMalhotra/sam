import json

import httpx
import respx

from sam.adapters.base import ToolCall
from sam.google_places import Place
from sam.navigator import UnknownPlace
from sam.tools import TOOLS, ToolBox
from sam.whatsapp import GRAPH_URL, WhatsApp

SEND_URL = f"{GRAPH_URL}/1358891653975595/messages"
HOTEL = Place(id="ChIJ-hotel", name="Nidhivan Sarovar Portico", location=(27.58, 77.69), rating=4.3, open_now=True,
              address="Vrindavan, Uttar Pradesh")


class Known:
    def place(self, place_id):
        if place_id != HOTEL.id:
            raise UnknownPlace(place_id)
        return HOTEL


def call(**args):
    return ToolCall(id="1", name="send_whatsapp", arguments={"to": "me", **args})


@respx.mock
async def test_a_plan_goes_to_the_drivers_own_number_with_maps_links_from_place_ids():
    route = respx.post(SEND_URL).mock(return_value=httpx.Response(200, json={"messages": [{"id": "wamid.1"}]}))
    async with httpx.AsyncClient() as http:
        box = ToolBox(Known(), whatsapp=WhatsApp(http, "EAA-TOKEN", "1358891653975595", "+91 98765 43210"))
        out = await box.run(call(text="Vrindavan, 2 din:\nDin 1: Banke Bihari, Nidhivan", place_ids=[HOTEL.id, "made-up"]))
    sent = route.calls.last.request
    assert sent.headers["Authorization"] == "Bearer EAA-TOKEN"
    body = json.loads(sent.content)
    assert (body["messaging_product"], body["to"], body["type"]) == ("whatsapp", "919876543210", "text")
    text = body["text"]["body"]
    assert text.startswith("Vrindavan, 2 din:\nDin 1: Banke Bihari, Nidhivan")
    assert "Nidhivan Sarovar Portico ⭐ 4.3\nVrindavan, Uttar Pradesh" in text
    assert "query_place_id=ChIJ-hotel" in text and "made-up" not in text     # only places Sam really found
    assert out.result == {"sent_to_whatsapp": {"places": ["Nidhivan Sarovar Portico"]}}
    assert (out.say, out.say_en) == ("WhatsApp पर भेज दिया।", "Sent it to your WhatsApp.")


@respx.mock
async def test_an_expired_token_is_said_plainly_not_reported_as_sent():
    respx.post(SEND_URL).mock(return_value=httpx.Response(401, json={"error": {"code": 190, "message": "expired"}}))
    async with httpx.AsyncClient() as http:
        box = ToolBox(Known(), whatsapp=WhatsApp(http, "EAA-OLD", "1358891653975595", "919876543210"))
        out = await box.run(call(text="plan"))
    assert out.result == {"error": "whatsapp_failed", "reason": "token_expired"}
    assert "expire" in out.say and "bhej diya" not in out.say


@respx.mock
async def test_a_number_not_on_the_test_list_and_a_network_failure_are_told_apart():
    respx.post(SEND_URL).mock(return_value=httpx.Response(400, json={"error": {"code": 131030}}))
    async with httpx.AsyncClient() as http:
        box = ToolBox(Known(), whatsapp=WhatsApp(http, "EAA", "1358891653975595", "919876543210"))
        assert (await box.run(call(text="plan"))).result["reason"] == "number_not_allowed"
    respx.post(SEND_URL).mock(side_effect=httpx.ConnectTimeout("slow"))
    async with httpx.AsyncClient() as http:
        box = ToolBox(Known(), whatsapp=WhatsApp(http, "EAA", "1358891653975595", "919876543210"))
        assert (await box.run(call(text="plan"))).result["reason"] == "unavailable"


async def test_without_whatsapp_set_up_evon_is_told_to_use_a_note():
    out = await ToolBox(Known()).run(call(text="plan"))
    assert out.result["error"] == "whatsapp_not_set_up" and out.say is None


async def test_the_tool_is_offered_only_for_the_drivers_own_whatsapp():
    spec = next(t for t in TOOLS if t["function"]["name"] == "send_whatsapp")["function"]
    assert spec["parameters"]["required"] == ["to", "text"]
    assert "never to anyone else" in spec["description"]


@respx.mock
async def test_a_message_for_someone_else_is_not_sent_and_sam_says_so():
    # "rahul ko bhi whatsapp kar do" went to the driver's WhatsApp as "bhej diya" (2026-10-20)
    route = respx.post(SEND_URL).mock(return_value=httpx.Response(200, json={}))
    async with httpx.AsyncClient() as http:
        box = ToolBox(Known(), whatsapp=WhatsApp(http, "EAA", "1358891653975595", "919876543210"))
        out = await box.run(call(to="Rahul", text="plan"))
    assert not route.called
    assert out.result["error"] == "only_to_the_driver"
    assert "Rahul" in out.say and "forward" in out.say and "भेज दिया" not in out.say


@respx.mock
async def test_their_words_naming_someone_beat_evons_me():
    route = respx.post(SEND_URL).mock(return_value=httpx.Response(200, json={}))
    async with httpx.AsyncClient() as http:
        box = ToolBox(Known(), whatsapp=WhatsApp(http, "EAA", "1358891653975595", "919876543210"))
        box.said_text = "aur ye rahul ko bhi whatsapp kar do"
        out = await box.run(call(to="me", text="plan"))
        assert out.result["error"] == "only_to_the_driver" and "Rahul" in out.say
        for own in ["ye plan mujhe whatsapp pe bhej do", "isko whatsapp kar do", "mere whatsapp pe bhej do"]:
            box.said_text = own
            assert "sent_to_whatsapp" in (await box.run(call(text="plan"))).result, own
    assert route.call_count == 3
