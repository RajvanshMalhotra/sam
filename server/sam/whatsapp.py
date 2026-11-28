"""Messages to the driver's own WhatsApp, sent by the server: a trip plan or a place's details, to read later.
Through Meta's WhatsApp Cloud API (once the business is verified) or Twilio's WhatsApp API.
Only to their own number: writing to anyone else needs that person's opt-in and Meta-approved templates.

WhatsApp delivers free text only within 24 h of the driver's last message to Sam's number, so they send it a "hi"
before the drive. Outside that window the send is still accepted here and only fails later, on Meta's side."""
import asyncio

import httpx

GRAPH_URL = "https://graph.facebook.com/v21.0"
MAX_CHARS = 4096   # WhatsApp's limit for a text message

# Meta's error codes, as the reason Sam gives
_REASONS = {190: "token_expired", 131030: "number_not_allowed", 131047: "window_closed", 131026: "undeliverable",
            131031: "account_locked"}


class WhatsAppFailed(Exception):
    def __init__(self, reason: str):
        super().__init__(reason)
        self.reason = reason


class WhatsApp:
    reaches_contacts = False    # Meta: their own number only, until templates are approved

    def __init__(self, http: httpx.AsyncClient, token: str, phone_number_id: str, to: str):
        self._http, self._token, self._from = http, token, phone_number_id
        self._to = "".join(c for c in to if c.isdigit())   # "+91 98xxx" → "9198xxx", as the API wants

    async def send(self, text: str) -> None:
        try:
            response = await self._http.post(
                f"{GRAPH_URL}/{self._from}/messages", headers={"Authorization": f"Bearer {self._token}"}, timeout=10.0,
                json={"messaging_product": "whatsapp", "to": self._to, "type": "text",
                      "text": {"body": text[:MAX_CHARS], "preview_url": True}})
        except httpx.HTTPError:
            raise WhatsAppFailed("unavailable") from None
        if response.status_code >= 400:
            try:
                code = response.json().get("error", {}).get("code")
            except ValueError:
                code = None
            raise WhatsAppFailed(_REASONS.get(code, "unavailable"))


TWILIO_URL = "https://api.twilio.com/2010-04-01/Accounts/{sid}/Messages.json"
TWILIO_SANDBOX = "+14155238886"   # Twilio's shared WhatsApp sandbox number
TWILIO_MAX_CHARS = 1600           # Twilio's limit for one message body

# Twilio's error codes, as the reason Sam gives. Like Meta, a send outside the 24 h window is accepted here and only
# fails later on Twilio's side.
# 21654 "ContentSid Required": free text outside the 24 h window (2026-10-20, before the driver had joined)
_TWILIO_REASONS = {20003: "login_failed", 21608: "number_not_allowed", 63015: "not_joined", 63016: "window_closed",
                   21211: "number_not_allowed", 21654: "window_closed"}


def _whatsapp_number(number: str) -> str:
    digits = "".join(c for c in number if c.isdigit()).lstrip("0")
    return "whatsapp:+" + ("91" + digits if len(digits) == 10 else digits)   # a 10-digit Indian number gets 91


class TwilioWhatsApp:
    """The same messages through Twilio (2026-10-20): Meta won't let an unverified business send at all, and Twilio's
    sandbox needs no verification. Whoever gets them joins it once from WhatsApp ("join <code>" to the sandbox number).
    It reaches their contacts too (2026-11-09): from Sam's WhatsApp, never their own."""
    reaches_contacts = True

    def __init__(self, http: httpx.AsyncClient, account_sid: str, auth_token: str, to: str,
                 sender: str = TWILIO_SANDBOX, poll_s: float = 1.0, polls: int = 8):
        self._http, self._sid, self._token = http, account_sid, auth_token
        self._from = "whatsapp:+" + "".join(c for c in sender if c.isdigit())
        self._to = _whatsapp_number(to)
        self._poll_s, self._polls = poll_s, polls

    async def send(self, text: str, to: str | None = None) -> None:
        """To the driver, or to another number; returns once WhatsApp has it, or raises why not."""
        try:
            response = await self._http.post(
                TWILIO_URL.format(sid=self._sid), auth=(self._sid, self._token), timeout=10.0,
                data={"From": self._from, "To": _whatsapp_number(to) if to else self._to,
                      "Body": text[:TWILIO_MAX_CHARS]})
        except httpx.HTTPError:
            raise WhatsAppFailed("unavailable") from None
        if response.status_code >= 400:
            try:
                body = response.json()
            except ValueError:
                body = {}
            # 20003 is also Twilio's answer until its KYC is done: "Primary compliance profile is not approved"
            if body.get("code") == 20003 and "compliance" in str(body.get("message", "")).lower():
                raise WhatsAppFailed("not_verified")
            raise WhatsAppFailed(_TWILIO_REASONS.get(body.get("code"), "unavailable"))
        sid = response.json().get("sid")
        if sid:
            await self._delivered(sid)

    async def _delivered(self, sid: str) -> None:
        """Twilio takes a message for someone who never joined the sandbox, then fails it a second later: "sent" is
        said only once WhatsApp has it. Still queued after a few seconds counts as on its way."""
        url = TWILIO_URL.format(sid=self._sid).replace(".json", f"/{sid}.json")
        for _ in range(self._polls):
            await asyncio.sleep(self._poll_s)
            try:
                r = await self._http.get(url, auth=(self._sid, self._token), timeout=10.0)
                m = r.json()
            except (httpx.HTTPError, ValueError):
                return
            if m.get("status") in ("sent", "delivered", "read"):
                return
            if m.get("status") in ("failed", "undelivered"):
                raise WhatsAppFailed(_TWILIO_REASONS.get(m.get("error_code"), "unavailable"))
