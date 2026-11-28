"""Swiggy Instamart: the groceries they forgot, ordered by voice and paid in cash on delivery.

Sam fills the cart (their saved Home address; for each thing the pack they usually order, from their go-to items, else
the first in stock), reads back what it got, the total and where it goes, offers a couple of other things they usually
buy, and orders only once they say yes: cash on delivery is the one way to pay that needs no
screen. The same Swiggy login as food (scripts/swiggy_login.py), on Swiggy's Instamart MCP server.
Recipe: https://mcp.swiggy.com/builders/docs/build/recipes/order-groceries/
"""
import re
from dataclasses import dataclass, field
from typing import Any, Protocol

from sam.swiggy import BASE, SwiggyUnavailable

IM = f"{BASE}/im"
MAX_ITEMS = 10


class Mcp(Protocol):
    async def tool(self, url: str, name: str, arguments: dict) -> dict: ...


@dataclass(frozen=True)
class Basket:
    address_id: str
    address: str
    items: list[dict]                        # {"name", "quantity", "price"} as the cart has them
    missing: list[str] = field(default_factory=list)   # asked for, not found or not in stock
    total: str | None = None
    cash_on_delivery: bool = False
    warning: str | None = None               # not delivering there, under the ₹99 minimum...
    suggested: list[dict] = field(default_factory=list)   # other things they usually order, offered before ordering


class Instamart:
    def __init__(self, mcp: Mcp):
        self._mcp = mcp

    async def fill(self, wanted: list[str]) -> Basket:
        """The cart, replaced by one pack of each thing they asked for, delivered home."""
        found = await self._mcp.tool(IM, "get_addresses", {})
        addresses = found.get("addresses") or []
        if not addresses:
            raise SwiggyUnavailable("no saved address")
        default = (found.get("resolution") or {}).get("defaultAddressId")
        # "on the way home": the saved Home first, even when the account's default is another (2026-11-10)
        home = (next((a for a in addresses if (a.get("addressCategory") or "").casefold() == "home"), None)
                or next((a for a in addresses if a.get("id") == default), None)
                or addresses[0])
        try:
            usuals = (await self._mcp.tool(IM, "your_go_to_items", {"addressId": home["id"]})).get("products") or []
        except SwiggyUnavailable:
            usuals = []
        picks, missing, usual_spins, matched = [], [], set(), set()
        for thing in [w.strip() for w in wanted if w and w.strip()][:MAX_ITEMS]:
            usual = next((u for u in usuals if id(u) not in matched and _same_thing(thing, u.get("displayName"))), None)
            pack = _first_in_stock([usual]) if usual else None
            if pack:
                matched.add(id(usual))
                usual_spins.add(pack["spinId"])
            else:
                data = await self._mcp.tool(IM, "search_products", {"query": thing, "addressId": home["id"]})
                pack = _first_in_stock(data.get("products") or [])
            if pack:
                picks.append({"spinId": pack["spinId"], "skuId": pack["skuId"], "quantity": 1})
            else:
                missing.append(thing)
        address = home.get("addressLine") or ""
        if not picks:
            return Basket(home["id"], address, [], missing)
        await self._mcp.tool(IM, "update_cart", {"selectedAddressId": home["id"], "items": picks})
        cart = await self._mcp.tool(IM, "get_cart", {})
        pay = await self._mcp.tool(IM, "get_payment_options", {})
        items = [{"name": speakable_pack(" ".join(filter(None, (i.get("itemName"), i.get("itemVariant"))))), "quantity": i.get("quantity", 1),
                  "price": i.get("discountedFinalPrice") or i.get("mrp"), "usual": i.get("spinId") in usual_spins}
                 for i in cart.get("items") or []]
        suggested = []
        for u in usuals:
            pack = _first_in_stock([u]) if id(u) not in matched else None
            if pack and len(suggested) < 2:
                suggested.append({"name": speakable_pack(" ".join(filter(None, (u.get("displayName"), pack.get("quantityDescription"))))),
                                  "price": (pack.get("price") or {}).get("offerPrice")})
        warning = (cart.get("addressWarning") or (cart.get("cartWarning") or {}).get("message")
                   or ("some items can't be delivered there" if cart.get("unserviceableItems") else None))
        total = ((cart.get("billBreakdown") or {}).get("toPay") or {}).get("value") or cart.get("cartTotalAmount")
        return Basket(home["id"], (cart.get("selectedAddressDetails") or {}).get("address") or address, items, missing,
                      total, (pay.get("cod") or {}).get("available") is True, warning, suggested)

    async def order(self, basket: Basket) -> dict:
        """Places it, cash on delivery. Never retried here: a second checkout is how someone gets charged twice."""
        return await self._mcp.tool(IM, "checkout", {"addressId": basket.address_id, "paymentMethod": "COD"})


def _first_in_stock(products: list[dict]) -> dict | None:
    for p in products:
        if p.get("inStock") is False or p.get("isAvail") is False:
            continue
        for v in p.get("variations") or []:
            if v.get("isInStockAndAvailable") and v.get("spinId") and v.get("skuId"):
                return v
    return None


# what they say, in Hindi, as the packs' English names have it
_SAME = {"doodh": "milk", "dudh": "milk", "ande": "egg", "anda": "egg", "dahi": "curd", "chini": "sugar",
         "namak": "salt", "chawal": "rice", "aata": "atta", "makhan": "butter", "makkhan": "butter", "patti": "tea",
         "kela": "banana", "tamatar": "tomato", "aloo": "potato", "pyaaz": "onion", "pyaz": "onion", "sabun": "soap"}
_UNITS = re.compile(r"(?i)^(\d+([.,]\d+)?|kg|kilo|gm|grams?|ml|litres?|liters?|ltr|packets?|packs?|dozen|bottles?|pcs?|pieces?)$")


def _words(text: str | None) -> set[str]:
    out = set()
    for w in re.findall(r"\w+", (text or "").casefold()):
        if len(w) < 3 or _UNITS.match(w):
            continue
        w = _SAME.get(w, w)
        out.add(w[:-1] if w.endswith("s") and len(w) > 3 else w)
    return out


def _same_thing(asked: str, name: str | None) -> bool:
    """"doodh" is their "Amul Gold Full Cream Milk", "aloo" their "Potato (Aloo)"."""
    return bool(_words(asked) & _words(name))


_PACKS = re.compile(r"\s*[x×]\s*(\d+)\s*$", re.IGNORECASE)


def speakable_pack(name: str) -> str:
    """"Atta 5 kg x 2" is two packs of 5 kg: said that way, not "x 2" (2026-11-10)."""
    m = _PACKS.search(name)
    if not m:
        return name
    n = int(m.group(1))
    return f"{name[:m.start()].rstrip()}, {n} pack{'s' if n != 1 else ''}"


def said(basket: Basket) -> dict[str, Any]:
    """What Evon reads back, in plain fields."""
    # the label, not the street: Sam says it aloud and shows it, in cars with others in them and in recordings
    return {"items": basket.items, "not_found": basket.missing, "total": basket.total,
            "deliver_to": "their saved Home address",
            "pay": "cash on delivery" if basket.cash_on_delivery else None, "problem": basket.warning,
            "they_usually_also_buy": basket.suggested}
