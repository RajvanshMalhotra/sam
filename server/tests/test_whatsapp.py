import json

import httpx
import respx

from sam.adapters.base import ToolCall
from sam.google_places import Place
from sam.navigator import UnknownPlace
from sam.tools import TOOLS, ToolBox
from sam.whatsapp import GRAPH_URL, TWILIO_URL, TwilioWhatsApp, WhatsApp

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


async def test_without_the_api_the_phone_writes_it_in_whatsapp_and_sam_never_says_sent():
    # Meta refuses an unverified business ("Account restricted", 2026-10-20): the phone's own WhatsApp does it
    out = await ToolBox(Known()).run(call(text="Vrindavan plan", place_ids=[HOTEL.id]))
    assert out.phone.action == "whatsapp" and out.phone.who is None
    assert out.phone.text.startswith("Vrindavan plan") and "query_place_id=ChIJ-hotel" in out.phone.text
    assert "तैयार" in out.say and "Send" in out.say and "भेज दिया" not in out.say
    assert "ready" in out.say_en and "sent" not in out.say_en.lower().replace("send", "")


def test_the_tool_says_it_goes_when_they_tap_send():
    spec = next(t for t in TOOLS if t["function"]["name"] == "send_whatsapp")["function"]
    assert spec["parameters"]["required"] == ["to", "text"]
    assert "tap" in spec["description"] and "Send" in spec["description"]


@respx.mock
async def test_a_message_for_someone_else_is_written_on_the_phone_never_sent_by_the_api():
    # "rahul ko bhi whatsapp kar do" went to the driver's WhatsApp as "bhej diya" (2026-10-20)
    route = respx.post(SEND_URL).mock(return_value=httpx.Response(200, json={}))
    async with httpx.AsyncClient() as http:
        box = ToolBox(Known(), whatsapp=WhatsApp(http, "EAA", "1358891653975595", "919876543210"))
        out = await box.run(call(to="Rahul", text="plan"))
    assert not route.called
    assert (out.phone.action, out.phone.who) == ("whatsapp", "Rahul")
    assert "Rahul" in out.say and "भेज दिया" not in out.say


@respx.mock
async def test_their_words_naming_someone_beat_evons_me():
    route = respx.post(SEND_URL).mock(return_value=httpx.Response(200, json={}))
    async with httpx.AsyncClient() as http:
        box = ToolBox(Known(), whatsapp=WhatsApp(http, "EAA", "1358891653975595", "919876543210"))
        box.said_text = "aur ye rahul ko bhi whatsapp kar do"
        out = await box.run(call(to="me", text="plan"))
        assert out.phone.who == "Rahul"
        for own in ["ye plan mujhe whatsapp pe bhej do", "isko whatsapp kar do", "mere whatsapp pe bhej do"]:
            box.said_text = own
            assert "sent_to_whatsapp" in (await box.run(call(text="plan"))).result, own
    assert route.call_count == 3


TWILIO = TWILIO_URL.format(sid="AC123")


@respx.mock
async def test_twilio_sends_the_plan_to_the_drivers_whatsapp_from_the_sandbox():
    route = respx.post(TWILIO).mock(return_value=httpx.Response(201, json={"sid": "SM1", "status": "queued"}))
    async with httpx.AsyncClient() as http:
        box = ToolBox(Known(), whatsapp=TwilioWhatsApp(http, "AC123", "secret", "+91 98765 43210"))
        out = await box.run(call(text="Vrindavan plan", place_ids=[HOTEL.id]))
    sent = route.calls.last.request
    assert sent.headers["Authorization"].startswith("Basic ")
    form = dict(x.split("=", 1) for x in sent.content.decode().split("&"))
    assert form["From"] == "whatsapp%3A%2B14155238886" and form["To"] == "whatsapp%3A%2B919876543210"
    assert "query_place_id%3DChIJ-hotel" in form["Body"]
    assert out.result == {"sent_to_whatsapp": {"places": ["Nidhivan Sarovar Portico"]}} and out.phone is None


@respx.mock
async def test_twilio_failures_are_said_plainly():
    async with httpx.AsyncClient() as http:
        box = ToolBox(Known(), whatsapp=TwilioWhatsApp(http, "AC123", "wrong", "919876543210"))
        respx.post(TWILIO).mock(return_value=httpx.Response(401, json={"code": 20003, "message": "Authenticate"}))
        out = await box.run(call(text="plan"))
        assert out.result["reason"] == "login_failed" and "Twilio" in out.say
        respx.post(TWILIO).mock(return_value=httpx.Response(400, json={"code": 63015}))
        assert (await box.run(call(text="plan"))).result["reason"] == "not_joined"
        respx.post(TWILIO).mock(return_value=httpx.Response(400, json={"code": 21654, "message": "ContentSid Required"}))
        assert (await box.run(call(text="plan"))).result["reason"] == "window_closed"


def test_the_server_picks_its_whatsapp_sender_from_settings():
    from sam.app import whatsapp_from
    from sam.config import Settings
    base = dict(access_token="x" * 16, whatsapp_to="919876543210", twilio_account_sid="AC1", twilio_auth_token="t",
                whatsapp_token="EAA", whatsapp_phone_number_id="1")
    http = httpx.AsyncClient()
    assert isinstance(whatsapp_from(Settings(**base, whatsapp_provider="twilio"), http), TwilioWhatsApp)
    assert isinstance(whatsapp_from(Settings(**base, whatsapp_provider="meta"), http), WhatsApp)
    assert whatsapp_from(Settings(**base, whatsapp_provider="phone"), http) is None   # the phone writes it
    assert whatsapp_from(Settings(**{**base, "twilio_auth_token": ""}, whatsapp_provider="twilio"), http) is None
