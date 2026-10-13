"""Safety lines that never depend on the LLM.

A driver saying they are sleepy gets a fixed, firm "stop and rest" first; only then is Evon asked to
find the nearest place to stop. (Evon once answered "सोना मना नहीं है, लेकिन अभी तो चलना है".)
"""
import re

DROWSY = ("आपकी safety सबसे ज़रूरी है। अगली safe जगह पर गाड़ी रोकिए और पंद्रह-बीस minute आराम कर लीजिए। "
          "मैं पास में रुकने की जगह देखती हूँ।")
DROWSY_HINT = ("SAFETY: the driver just said they are sleepy, and was already told to stop and rest. Do not "
               "encourage driving on. Find the nearest place to stop (chai, dhaba or petrol pump) and say it in "
               "one sentence.")

_DROWSY = re.compile(
    r"\b(neend|nee?nd|nind|sleepy|drowsy|dozing|jhapki|jhapaki|uungh|oongh)\b"
    r"|aankh(?:en|ein|e)?\s+(?:band|bhaari|bhari|lag)"
    r"|thak\s*(?:gaya|gayi|gaye|chuka|chuki)"
    r"|नींद|झपकी|आँखें\s*बंद|थक\s*गया|थक\s*गई",
    re.IGNORECASE)
# "neend ke liye hotel" is planning a night's stay, not a driver nodding off
_PLANNING = re.compile(r"\b(hotel|room|kal|tomorrow|book)\b", re.IGNORECASE)


def is_drowsy(text: str) -> bool:
    return bool(_DROWSY.search(text)) and not _PLANNING.search(text)


# ---- SOS -------------------------------------------------------------------
# A spoken SOS starts the phone's 10-second cancellable countdown (then SMS + a call to the emergency
# contacts). Like the sleepy line it is a fixed phrase list, never the LLM: the model can't misread it,
# skip it, or be talked out of it. The countdown and its Cancel button are the net for a misfire, so the
# list leans towards firing, but talk *about* emergencies must not set it off:
#   - "emergency exit / lane / number / contact / hospital…" names a thing; it isn't a call for help;
#   - "in case of emergency", "emergency mein kya karein" is hypothetical;
#   - "aage accident ho gaya hai" is someone else's accident (traffic news), not ours;
#   - "paise bachao" saves money; only "mujhe / koi bachao" (or "bachao bachao") is a cry for help;
#   - "help karo" is too common ("route mein help karo"); help must be *sent* or *called*.
SOS = ("SOS शुरू हो रहा है। दस second में आपके emergency contacts को location भेजकर call करूँगी। "
       "गलती से हुआ हो तो screen पर Cancel दबाइए।")

_EMERGENCY_THING = (r"exit|exits|lane|light|lights|brake|brakes|number|numbers|contact|contacts|kit|room|ward|"
                    r"hospital|service|services|wala|wali|mein|me|ke|ki|ka")
_SOS_PHRASE = re.compile(
    r"\bs(?:\.\s?|\s)?o(?:\.\s?|\s)?s\b"                                    # SOS, S.O.S, s o s
    r"|एसओएस|एस\s*ओ\s*एस"
    rf"|\bemergency\b(?!\s+(?:{_EMERGENCY_THING})\b)|इमरजेंसी\s*(?:है|हो)|आपातकाल"
    r"|\b(?:madad|help)\s+(?:bhejo|bhejiye|bhej\s+do|bulao|bulaiye|bula\s+do)\b|\bsend\s+help\b"
    r"|मदद\s*(?:भेजो|भेजिए|भेज\s*दो|बुलाओ|बुलाइए)"
    r"|\bambulance\s+(?:bulao|bulaiye|bula\s+do|bhejo|bhejiye|chahiye)\b|\bcall\s+an?\s+ambulance\b"
    r"|एम्बुलेंस\s*(?:बुलाओ|बुलाइए|भेजो|चाहिए)"
    r"|\b(?:mujhe|hume|humein|hamein|koi)\s+bachao\b|\bbachao\s+bachao\b|बचाओ",
    re.IGNORECASE)
_OUR_ACCIDENT = re.compile(
    r"\b(?:accident|crash)\s+(?:ho\s*gaya|ho\s*gayi|hogaya|hogayi|hua\s+hai)\b"
    r"|(?:एक्सीडेंट|दुर्घटना)\s*(?:हो\s*गया|हो\s*गई|हुआ\s*है)"
    r"|\b(?:we(?:'ve|\s+have)?\s+(?:had\s+an\s+accident|crashed)|met\s+with\s+an\s+accident)\b",
    re.IGNORECASE)
_ELSEWHERE = re.compile(r"\b(?:aage|aagey|saamne|samne|wahan|vahan|udhar|kisi\s+ka|kisi\s+ki|news|khabar)\b"
                        r"|आगे|सामने|वहाँ", re.IGNORECASE)
# "no emergency", "SOS mat bhejo", "in case of emergency": the words are there, the call for help isn't
_NOT_SOS = re.compile(
    r"\b(?:sos|emergency)\s+(?:nahi|nahin|mat|not)\b|\b(?:no|not\s+an?)\s+emergency\b"
    r"|\bin\s+(?:case\s+of\s+(?:an?\s+)?|an?\s+)emergency\b|इमरजेंसी\s*नहीं",
    re.IGNORECASE)


def is_sos(text: str) -> bool:
    if _NOT_SOS.search(text):
        return False
    return bool(_SOS_PHRASE.search(text)) or (bool(_OUR_ACCIDENT.search(text)) and not _ELSEWHERE.search(text))
