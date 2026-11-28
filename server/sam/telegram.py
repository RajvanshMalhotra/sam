"""Messages to the driver's own Telegram, from Sam's bot: a trip plan or a hotel to read later (2026-11-10).

No business verification, unlike WhatsApp: the driver sends the bot /start once, and the bot may write to that chat
from then on. A bot can't write first to anyone, so it reaches only the driver, never their contacts."""
import httpx

TELEGRAM_URL = "https://api.telegram.org/bot{token}/{method}"
MAX_CHARS = 4096   # Telegram's limit for one message


class TelegramFailed(Exception):
    def __init__(self, reason: str):
        super().__init__(reason)
        self.reason = reason


class Telegram:
    def __init__(self, http: httpx.AsyncClient, token: str, chat_id: str):
        self._http, self._token, self._chat = http, token, str(chat_id).strip()

    async def send(self, text: str) -> None:
        try:
            r = await self._http.post(TELEGRAM_URL.format(token=self._token, method="sendMessage"), timeout=10.0,
                                      json={"chat_id": self._chat, "text": text[:MAX_CHARS]})
        except httpx.HTTPError:
            raise TelegramFailed("unavailable") from None
        if r.status_code == 200:
            return
        try:
            why = str(r.json().get("description", "")).lower()
        except ValueError:
            why = ""
        if r.status_code == 401:
            raise TelegramFailed("bad_token")
        if r.status_code == 403 or "chat not found" in why:
            raise TelegramFailed("not_started")   # they haven't sent the bot /start, or blocked it
        raise TelegramFailed("unavailable")


async def chat_ids(http: httpx.AsyncClient, token: str) -> list[tuple[str, str]]:
    """Who has written to the bot lately, as (chat id, name): run once after the driver sends it /start."""
    r = await http.get(TELEGRAM_URL.format(token=token, method="getUpdates"), timeout=10.0)
    seen = {}
    for u in r.json().get("result", []):
        chat = (u.get("message") or {}).get("chat") or {}
        if chat.get("id") is not None:
            seen[str(chat["id"])] = " ".join(filter(None, [chat.get("first_name"), chat.get("last_name")])) or "?"
    return list(seen.items())


if __name__ == "__main__":   # python -m sam.telegram: prints the chat id to put in SAM_TELEGRAM_CHAT_ID
    import asyncio

    from sam.config import Settings

    async def main():
        async with httpx.AsyncClient() as http:
            for chat, name in await chat_ids(http, Settings().telegram_bot_token):
                print(chat, name)
    asyncio.run(main())
