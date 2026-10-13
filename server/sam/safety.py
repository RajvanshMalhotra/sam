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
