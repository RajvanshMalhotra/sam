from sam.adapters.base import ToolCall
from sam.google_places import Place
from sam.navigator import UnknownPlace
from sam.tools import TOOLS, ToolBox

HOTEL = Place(id="ChIJ-hotel", name="Nidhivan Sarovar Portico", location=(27.58, 77.69), rating=4.3, open_now=True,
              address="Vrindavan, Uttar Pradesh")


class Known:
    def place(self, place_id):
        if place_id != HOTEL.id:
            raise UnknownPlace(place_id)
        return HOTEL

    def known_places(self):
        return [HOTEL]


def call(**args):
    return ToolCall(id="1", name="send_email", arguments={"to": "me", "subject": "Vrindavan hotel", **args})


def test_email_is_a_tool_with_a_subject():
    tool = next(t for t in TOOLS if t["function"]["name"] == "send_email")
    assert set(tool["function"]["parameters"]["required"]) == {"to", "subject", "text"}


async def test_an_email_is_written_in_their_mail_app_with_maps_links_and_never_said_sent():
    out = await ToolBox(Known()).run(call(text="Best hotel near Banke Bihari", place_ids=[HOTEL.id]))
    assert (out.phone.action, out.phone.who, out.phone.subject) == ("email", None, "Vrindavan hotel")
    assert "query_place_id=ChIJ-hotel" in out.phone.text and "Nidhivan Sarovar Portico" in out.phone.text
    assert "Send" in out.say and "भेज दिया" not in out.say


async def test_their_words_naming_someone_beat_evons_me():
    box = ToolBox(Known())
    box.said_text = "ye hotel rahul ko mail kar do"
    out = await box.run(call(to="me", text="hotel"))
    assert out.phone.who == "Rahul" and "Rahul" in out.say
