"""Messages to the driver's own WhatsApp (WhatsApp Cloud API): a trip plan or a place's details, to read later.
Only to their own number: writing to anyone else needs that person's opt-in and Meta-approved templates.

WhatsApp delivers free text only within 24 h of the driver's last message to Sam's number, so they send it a "hi"
before the drive. Outside that window the send is still accepted here and only fails later, on Meta's side."""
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
