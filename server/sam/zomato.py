"""Zomato food by voice: the dishes they ask for, from the restaurant they name or the nearest good match, delivered
to their saved Home address and paid in cash on delivery.

Sam builds the cart and reads it back (restaurant, dishes, total, ETA); it orders only once they say yes. Cash on
delivery is the one way to pay that needs no screen. Same MCP client as Swiggy (sam.swiggy), logged in with
scripts/swiggy_login.py --zomato. Tools: https://mcp-server.zomato.com/mcp (create_cart, checkout_cart, ...).
"""
from dataclasses import dataclass, field
from typing import Any, Protocol

from sam.instamart import _words
from sam.swiggy import SwiggyUnavailable

ZOMATO = "https://mcp-server.zomato.com/mcp"
TOKEN_URL = "https://mcp-server.zomato.com/token"
MAX_DISHES = 8
MAX_EACH = 10


class Mcp(Protocol):
    async def tool(self, url: str, name: str, arguments: dict) -> dict: ...


@dataclass(frozen=True)
class Meal:
    cart_id: str
    restaurant: str
    items: list[dict]                        # {"name", "quantity", "price"} as the cart has them
    missing: list[str] = field(default_factory=list)   # asked for, not on that menu
    total: float | None = None
    eta: str | None = None
    cash_on_delivery: bool = False


_COUNTS = {"ek": 1, "one": 1, "do": 2, "two": 2, "teen": 3, "three": 3, "char": 4, "chaar": 4, "four": 4,
           "paanch": 5, "panch": 5, "five": 5}


def wanted(said: str) -> tuple[str, int]:
    """"2 paneer roll" is two of "paneer roll"; "teen gulab jamun" three."""
    words = said.strip().split()
    if len(words) > 1:
        first = words[0].casefold()
        n = int(first) if first.isdigit() else _COUNTS.get(first)
        if n:
            return " ".join(words[1:]), max(1, min(n, MAX_EACH))
    return said.strip(), 1


def _best(dish: str, menu: list[dict], name_key: str) -> dict | None:
    """The menu item sharing the most words with what they said ("paneer roll" → "Paneer Tikka Kathi Roll")."""
    asked = _words(dish)
    scored = [(len(asked & _words(m.get(name_key))), -len(_words(m.get(name_key))), i) for i, m in enumerate(menu)]
    scored = [s for s in scored if s[0] > 0]
    return menu[max(scored)[2]] if scored else None


def _same_place(named: str, name: str | None) -> bool:
    return bool(_words(named) & _words(name))


class Zomato:
    def __init__(self, mcp: Mcp):
        self._mcp = mcp

    async def fill(self, dishes: list[str], restaurant: str | None = None) -> Meal:
        """A cash-on-delivery cart of their dishes, delivered home. Never orders."""
        asked = [wanted(d) for d in dishes if d and d.strip()][:MAX_DISHES]
        if not asked:
            raise SwiggyUnavailable("no dishes")
        found = await self._mcp.tool(ZOMATO, "get_saved_addresses_for_user", {})
        addresses = found.get("addresses") or []
        if not addresses:
            raise SwiggyUnavailable("no saved address")
        home = next((a for a in addresses if (a.get("label") or "").strip().casefold() == "home"), addresses[0])
        keyword = restaurant.strip() if restaurant and restaurant.strip() else asked[0][0]
        results = (await self._mcp.tool(ZOMATO, "get_restaurants_for_keyword",
                                        {"address_id": home["address_id"], "keyword": keyword, "page_size": 5})).get("results") or []
        open_ = [r for r in results if r.get("serviceability_status", "serviceable") == "serviceable" and r.get("res_id")]
        if restaurant:
            place = next((r for r in open_ if _same_place(restaurant, r.get("name"))), open_[0] if open_ else None)
        else:   # the first that delivers there and has the dish
            place = next((r for r in open_ if _best(asked[0][0], r.get("items") or [], "name")), None)
        if place is None:
            return Meal("", restaurant or "", [], [d for d, _ in asked])
        listing = await self._mcp.tool(ZOMATO, "get_menu_items_listing",
                                       {"res_id": int(place["res_id"]), "address_id": home["address_id"]})
        menu = ((listing.get("data") or listing).get("item_mappings")) or []
        picks, missing = [], []
        for dish, n in asked:
            item = _best(dish, menu, "item_name")
            if item and item.get("variant_id"):
                picks.append({"variant_id": item["variant_id"], "quantity": n})
            else:
                missing.append(dish)
        if not picks:
            return Meal("", place.get("name") or "", [], missing)
        made = await self._mcp.tool(ZOMATO, "create_cart", {"res_id": int(place["res_id"]), "address_id": home["address_id"],
                                                            "payment_type": "cash_on_delivery", "items": picks})
        cart = made.get("cart") or {}
        if not cart.get("cart_id"):
            raise SwiggyUnavailable(f"create_cart: {made.get('message') or 'no cart'}")
        items = [{"name": (i.get("item") or {}).get("name"), "quantity": i.get("quantity", 1),
                  "price": (i.get("item") or {}).get("discounted_price") or (i.get("item") or {}).get("price")}
                 for i in cart.get("items") or []]
        return Meal(cart["cart_id"], cart.get("restaurant_name") or place.get("name") or "", items, missing,
                    cart.get("final_amount"), cart.get("eta") or place.get("eta"),
                    cart.get("payment_method_type") == "cash_on_delivery")

    async def order(self, meal: Meal) -> dict:
        """Places it, cash on delivery. Never retried here: a second checkout is a second order."""
        placed = await self._mcp.tool(ZOMATO, "checkout_cart", {"cart_id": meal.cart_id, "payment_method_type": "cash_on_delivery"})
        if placed.get("success") is False:
            raise SwiggyUnavailable(f"checkout_cart: {placed.get('message') or 'failed'}")
        return placed


def said(meal: Meal) -> dict[str, Any]:
    """What Evon reads back, in plain fields: the label, not the street, as for groceries."""
    total = meal.total
    return {"restaurant": meal.restaurant, "items": meal.items, "not_on_menu": meal.missing,
            "total": f"₹{total:g}" if isinstance(total, (int, float)) else total, "arrives_in": meal.eta,
            "deliver_to": "their saved Home address", "pay": "cash on delivery" if meal.cash_on_delivery else None}
