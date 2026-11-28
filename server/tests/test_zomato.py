"""Food from Zomato by voice: the dishes they asked for, from the restaurant they named (or the best match near
home), read back with the total, and ordered cash on delivery only on their spoken yes."""
from sam.adapters.base import ToolCall
from sam.swiggy import SwiggyUnavailable
from sam.tools import ToolBox
from sam.zomato import ZOMATO, Zomato, wanted

from test_tools import StubNavigator

ADDRESSES = {"addresses": [{"address_id": "w1", "location_name": "NIT Kurukshetra", "label": "Work"},
                           {"address_id": "h1", "location_name": "A196 Rohini, Delhi", "label": "Home"}]}
ROLL = {"name": "Paneer Tikka Kathi Roll", "variant_id": "v_roll", "price": 299.0}
BIRYANI = {"name": "Classic Subz-e-Biryani (Veg Dum Biryani)", "variant_id": "v_biryani", "price": 399.0}
BEHROUZ = {"res_id": 18, "name": "Behrouz Biryani", "rating": 4.4, "eta": "35–40 min",
           "serviceability_status": "serviceable", "items": [BIRYANI]}
SHUT = {"res_id": 9, "name": "Biryani Blues", "serviceability_status": "not_serviceable", "items": [BIRYANI]}
LISTING = {"data": {"res_id": 18, "item_mappings": [
    {"item_name": "Paneer Tikka Kathi Roll", "variant_id": "v_roll"},
    {"item_name": "Classic Subz-e-Biryani (Veg Dum Biryani)", "variant_id": "v_biryani"},
    {"item_name": "Gulab Jamun (2 pcs)", "variant_id": "v_jamun"}]}}


def cart(items):
    return {"success": True, "cart": {"cart_id": "c1", "restaurant_name": "Behrouz Biryani", "final_amount": 255.0,
                                      "eta": "30 - 35 mins", "payment_method_type": "cash_on_delivery",
                                      "items": [{"item": {"name": n, "discounted_price": p}, "quantity": q} for n, p, q in items]}}


class FakeZomato:
    def __init__(self, results=(SHUT, BEHROUZ), checkout_ok=True):
        self.calls: list[tuple[str, dict]] = []
        self.results, self.checkout_ok = list(results), checkout_ok

    async def tool(self, url, name, arguments):
        assert url == ZOMATO
        self.calls.append((name, arguments))
        if name == "get_saved_addresses_for_user":
            return ADDRESSES
        if name == "get_restaurants_for_keyword":
            return {"results": self.results}
        if name == "get_menu_items_listing":
            return LISTING
        if name == "create_cart":
            names = {"v_roll": ("Paneer Tikka Kathi Roll", 199.0), "v_biryani": ("Classic Subz-e-Biryani", 399.0),
                     "v_jamun": ("Gulab Jamun", 99.0)}
            return cart([(*names[i["variant_id"]], i["quantity"]) for i in arguments["items"]])
        if name == "checkout_cart":
            if not self.checkout_ok:
                raise SwiggyUnavailable("checkout_cart: restaurant closed")
            return {"success": True, "order_id": "z42", "message": "Order placed"}
        return {}


def call(name, **args):
    return ToolCall(id="c1", name=name, arguments=args)


def test_the_amount_they_say_is_the_quantity():
    assert wanted("2 paneer roll") == ("paneer roll", 2)
    assert wanted("ek biryani") == ("biryani", 1)
    assert wanted("teen gulab jamun") == ("gulab jamun", 3)
    assert wanted("biryani") == ("biryani", 1)


async def test_the_named_restaurant_gets_a_cash_cart_of_their_dishes_for_home_and_nothing_is_ordered():
    z = FakeZomato()
    basket = await Zomato(z).fill(["2 paneer roll", "biryani", "pizza"], restaurant="Behrouz")
    assert ("get_restaurants_for_keyword", {"address_id": "h1", "keyword": "Behrouz", "page_size": 5}) in z.calls
    made = next(a for n, a in z.calls if n == "create_cart")
    assert made == {"res_id": 18, "address_id": "h1", "payment_type": "cash_on_delivery",
                    "items": [{"variant_id": "v_roll", "quantity": 2}, {"variant_id": "v_biryani", "quantity": 1}]}
    assert basket.restaurant == "Behrouz Biryani" and basket.total == 255.0 and basket.eta == "30 - 35 mins"
    assert basket.missing == ["pizza"]
    assert basket.items[0] == {"name": "Paneer Tikka Kathi Roll", "quantity": 2, "price": 199.0}
    assert "checkout_cart" not in [n for n, _ in z.calls]


async def test_without_a_restaurant_the_first_open_one_serving_the_dish_is_used():
    z = FakeZomato()
    basket = await Zomato(z).fill(["veg biryani"])
    assert ("get_restaurants_for_keyword", {"address_id": "h1", "keyword": "veg biryani", "page_size": 5}) in z.calls
    assert next(a for n, a in z.calls if n == "create_cart")["res_id"] == 18     # Biryani Blues doesn't deliver there
    assert basket.restaurant == "Behrouz Biryani"


async def test_nothing_matching_makes_no_cart():
    z = FakeZomato(results=[SHUT])
    basket = await Zomato(z).fill(["biryani"])
    assert basket.items == [] and basket.missing == ["biryani"] and "create_cart" not in [n for n, _ in z.calls]


async def test_ordering_food_waits_for_their_yes_and_happens_once():
    z = FakeZomato()
    tb = ToolBox(StubNavigator(), meals=Zomato(z))
    tb.said_text = "Behrouz se do paneer roll mangwa do"
    out = await tb.run(call("order_food", dishes=["2 paneer roll"], restaurant="Behrouz"))
    assert out.result["ordered"] is False and out.result["order"]["total"] == "₹255"
    assert out.result["order"]["restaurant"] == "Behrouz Biryani" and out.result["order"]["pay"] == "cash on delivery"
    assert "place_food_order" in out.result["note"]
    tb.said_text = "ruko ek minute"
    assert (await tb.run(call("place_food_order"))).result["error"] == "not_confirmed"
    tb.said_text = "haan order kar do"
    placed = await tb.run(call("place_food_order"))
    assert placed.result["ordered"] is True and placed.result["order_id"] == "z42"
    assert ("checkout_cart", {"cart_id": "c1", "payment_method_type": "cash_on_delivery"}) in z.calls
    assert (await tb.run(call("place_food_order"))).result["error"] == "no_order"
    assert [n for n, _ in z.calls].count("checkout_cart") == 1


async def test_a_failed_checkout_is_never_retried():
    z = FakeZomato(checkout_ok=False)
    tb = ToolBox(StubNavigator(), meals=Zomato(z))
    await tb.run(call("order_food", dishes=["biryani"]))
    tb.said_text = "haan"
    out = await tb.run(call("place_food_order"))
    assert out.result["ordered"] is False and "Zomato app" in out.result["note"]
    tb.said_text = "haan"
    await tb.run(call("place_food_order"))
    assert [n for n, _ in z.calls].count("checkout_cart") == 1


async def test_without_a_zomato_login_sam_says_so():
    class LoggedOut:
        async def tool(self, url, name, arguments):
            raise SwiggyUnavailable("not logged in")
    tb = ToolBox(StubNavigator(), meals=Zomato(LoggedOut()))
    out = await tb.run(call("order_food", dishes=["biryani"]))
    assert out.result["ordered"] is False and "isn't connected" in out.result["note"]
