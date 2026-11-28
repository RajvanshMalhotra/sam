from sam.adapters.base import ToolCall
from sam.instamart import IM, Instamart
from sam.swiggy import SwiggyUnavailable
from sam.tools import ToolBox

from test_tools import StubNavigator

HOME = {"id": "a2", "addressLine": "12 Sector 7, Kurukshetra", "addressCategory": "Home"}
WORK = {"id": "a1", "addressLine": "NIT Kurukshetra", "addressCategory": "Work"}
MILK = {"displayName": "Amul Taaza Milk", "inStock": True, "isAvail": True, "variations": [
    {"spinId": "s0", "skuId": "k0", "isInStockAndAvailable": False},
    {"spinId": "s1", "skuId": "k1", "isInStockAndAvailable": True, "displayName": "Amul Taaza", "quantityDescription": "1 l"}]}
GONE = {"displayName": "Old Bread", "inStock": False, "variations": [{"spinId": "x", "skuId": "y", "isInStockAndAvailable": True}]}
CART = {"items": [{"itemName": "Amul Taaza Milk", "itemVariant": "1 l", "quantity": 1, "discountedFinalPrice": "68"}],
        "billBreakdown": {"toPay": {"label": "To pay", "value": "₹107"}},
        "selectedAddressDetails": {"address": "12 Sector 7, Kurukshetra"}}


class FakeMcp:
    def __init__(self, cod=True, addresses=(WORK, HOME), cart=CART, fail_checkout=False):
        self.calls: list[tuple[str, dict]] = []
        self.cod, self.addresses, self.cart, self.fail_checkout = cod, list(addresses), cart, fail_checkout

    async def tool(self, url, name, arguments):
        assert url == IM
        self.calls.append((name, arguments))
        if name == "get_addresses":
            return {"addresses": self.addresses, "resolution": {}}
        if name == "search_products":
            return {"products": [MILK] if "doodh" in arguments["query"] else [GONE]}
        if name == "get_cart":
            return self.cart
        if name == "get_payment_options":
            return {"cod": {"available": self.cod, "id": "COD"}}
        if name == "checkout":
            if self.fail_checkout:
                raise SwiggyUnavailable("checkout: address not serviceable")
            return {"orderId": "o9", "status": "CONFIRMED", "paymentMethod": "COD"}
        return {}


def call(name, **args):
    return ToolCall(id="c1", name=name, arguments=args)


async def test_the_cart_gets_one_in_stock_pack_of_each_thing_delivered_home():
    mcp = FakeMcp()
    basket = await Instamart(mcp).fill(["1 litre doodh", "bread"])
    update = next(a for n, a in mcp.calls if n == "update_cart")
    assert update == {"selectedAddressId": "a2", "items": [{"spinId": "s1", "skuId": "k1", "quantity": 1}]}
    assert ("search_products", {"query": "1 litre doodh", "addressId": "a2"}) in mcp.calls
    assert basket.missing == ["bread"] and basket.total == "₹107" and basket.cash_on_delivery
    assert basket.items == [{"name": "Amul Taaza Milk 1 l", "quantity": 1, "price": "68", "usual": False}]
    assert "checkout" not in [n for n, _ in mcp.calls]          # filling never orders


async def test_filling_reads_the_cart_back_and_ordering_waits_for_their_yes():
    mcp = FakeMcp()
    tb = ToolBox(StubNavigator(), groceries=Instamart(mcp))
    tb.said_text = "ghar ke liye doodh mangwa do instamart se"
    out = await tb.run(call("order_groceries", items=["doodh"]))
    assert out.result["cart"]["total"] == "₹107" and out.result["cart"]["pay"] == "cash on delivery"
    assert "place_grocery_order" in out.result["note"]
    tb.said_text = "ruko"
    refused = await tb.run(call("place_grocery_order"))
    assert refused.result["error"] == "not_confirmed" and "checkout" not in [n for n, _ in mcp.calls]
    tb.said_text = "haan order kar do"
    placed = await tb.run(call("place_grocery_order"))
    assert placed.result["ordered"] is True and placed.result["order_id"] == "o9"
    assert ("checkout", {"addressId": "a2", "paymentMethod": "COD"}) in mcp.calls
    again = await tb.run(call("place_grocery_order"))         # the cart is gone: never a second order
    assert again.result["error"] == "no_cart" and [n for n, _ in mcp.calls].count("checkout") == 1


async def test_no_cash_on_delivery_or_a_problem_means_no_order():
    tb = ToolBox(StubNavigator(), groceries=Instamart(FakeMcp(cod=False)))
    await tb.run(call("order_groceries", items=["doodh"]))
    tb.said_text = "haan"
    assert (await tb.run(call("place_grocery_order"))).result["error"] == "no_cash_on_delivery"
    tb = ToolBox(StubNavigator(), groceries=Instamart(FakeMcp(cart={**CART, "addressWarning": "Not serviceable"})))
    await tb.run(call("order_groceries", items=["doodh"]))
    tb.said_text = "haan"
    assert (await tb.run(call("place_grocery_order"))).result["error"] == "cart_problem"


async def test_a_failed_checkout_is_said_plainly_and_never_retried():
    mcp = FakeMcp(fail_checkout=True)
    tb = ToolBox(StubNavigator(), groceries=Instamart(mcp))
    await tb.run(call("order_groceries", items=["doodh"]))
    tb.said_text = "haan kar do"
    out = await tb.run(call("place_grocery_order"))
    assert out.result["ordered"] is False and "Swiggy app" in out.result["note"]
    assert (await tb.run(call("place_grocery_order"))).result["error"] == "no_cart"


async def test_without_instamart_the_things_go_on_the_list_for_blinkit_and_zepto(tmp_path):
    from sam.shopping import ShoppingLists
    tb = ToolBox(StubNavigator(), shopping=ShoppingLists(tmp_path), user=lambda: "u")
    out = await tb.run(call("order_groceries", items=["doodh"]))
    assert out.result["ordered"] is False and out.phone.action == "shopping"


async def test_order_words_make_a_list_add_an_instamart_cart_when_it_is_connected(tmp_path):
    from sam.shopping import ShoppingLists
    mcp = FakeMcp()    # Evon kept "doodh aur bread mangwa do" on the list (2026-11-10 eval)
    tb = ToolBox(StubNavigator(), groceries=Instamart(mcp), shopping=ShoppingLists(tmp_path), user=lambda: "u")
    tb.said_text = "ghar jaate hue yaad aaya, doodh aur bread khatam hai, mangwa do na"
    out = await tb.run(call("shopping_list", action="add", items=["doodh", "bread"]))
    assert "cart" in out.result and "update_cart" in [n for n, _ in mcp.calls]
    tb.said_text = "blinkit pe maggi daal do list mein"
    assert "cart" not in (await tb.run(call("shopping_list", action="add", items=["maggi"]))).result


async def test_groceries_go_home_even_when_another_address_is_the_default():
    mcp = FakeMcp()

    async def addresses(url, name, arguments, real=mcp.tool):
        if name == "get_addresses":     # the account's default was an "Other" address (2026-11-10, real Instamart)
            return {"addresses": [WORK, HOME], "resolution": {"defaultAddressId": "a1"}}
        return await real(url, name, arguments)
    mcp.tool = addresses
    assert (await Instamart(mcp).fill(["doodh"])).address_id == "a2"


ATTA = {"displayName": "Aashirvaad Select Sharbati Atta", "inStock": True, "isAvail": True, "variations": [
    {"spinId": "g1", "skuId": "gk1", "isInStockAndAvailable": True, "quantityDescription": "5 kg"}]}
PANEER = {"displayName": "Mother Dairy Fresh Paneer", "inStock": True, "isAvail": True, "variations": [
    {"spinId": "g2", "skuId": "gk2", "isInStockAndAvailable": True, "quantityDescription": "200 g",
     "price": {"offerPrice": 100}}]}
USUAL_MILK = {"displayName": "Amul Gold Full Cream Milk", "inStock": True, "isAvail": True, "variations": [
    {"spinId": "g3", "skuId": "gk3", "isInStockAndAvailable": True, "quantityDescription": "1 l"}]}


class GoToMcp(FakeMcp):
    async def tool(self, url, name, arguments):
        if name == "your_go_to_items":
            self.calls.append((name, arguments))
            return {"products": [ATTA, USUAL_MILK, PANEER]}
        if name == "get_cart":
            self.calls.append((name, arguments))
            picked = next(a for n, a in self.calls if n == "update_cart")["items"]
            return {**CART, "items": [{"spinId": i["spinId"], "itemName": i["spinId"], "quantity": 1} for i in picked]}
        return await super().tool(url, name, arguments)


async def test_their_usual_pack_wins_and_two_other_usuals_are_offered():
    mcp = GoToMcp()
    basket = await Instamart(mcp).fill(["doodh"])
    update = next(a for n, a in mcp.calls if n == "update_cart")
    assert update["items"] == [{"spinId": "g3", "skuId": "gk3", "quantity": 1}]     # Amul Gold, not the first search hit
    assert "search_products" not in [n for n, _ in mcp.calls]
    assert basket.items[0]["usual"] is True
    assert [s["name"] for s in basket.suggested] == ["Aashirvaad Select Sharbati Atta 5 kg", "Mother Dairy Fresh Paneer 200 g"]


async def test_a_usual_they_say_yes_to_goes_in_by_its_name():
    mcp = GoToMcp()
    basket = await Instamart(mcp).fill(["doodh", "paneer"])
    assert [i["spinId"] for i in next(a for n, a in mcp.calls if n == "update_cart")["items"]] == ["g3", "g2"]
    assert all(i["usual"] for i in basket.items) and [s["name"] for s in basket.suggested] == ["Aashirvaad Select Sharbati Atta 5 kg"]


async def test_the_read_back_names_the_home_address_not_the_street():
    from sam.instamart import said    # a recording would show the street aloud (2026-11-10)
    basket = await Instamart(FakeMcp()).fill(["doodh"])
    assert said(basket)["deliver_to"] == "their saved Home address" and "Sector" not in str(said(basket))


def test_pack_counts_are_said_as_packs_not_x():
    from sam.instamart import speakable_pack    # "165 g x 2" was read out as "x 2" (2026-11-10)
    assert speakable_pack("Winkies Swiss Roll Chocolate Cake 165 g x 2") == "Winkies Swiss Roll Chocolate Cake 165 g, 2 packs"
    assert speakable_pack("Aashirvaad Atta 5 kg x 2") == "Aashirvaad Atta 5 kg, 2 packs"
    assert speakable_pack("Amul Taaza Milk 1 l") == "Amul Taaza Milk 1 l"
    assert speakable_pack("Potato (Aloo) 1 kg x 3") == "Potato (Aloo) 1 kg, 3 packs"


async def test_the_read_back_ends_with_cash_on_delivery_and_the_question():
    tb = ToolBox(StubNavigator(), groceries=Instamart(GoToMcp()))
    out = await tb.run(call("order_groceries", items=["doodh"]))
    note = out.result["note"]
    assert note.index("they_usually_also_buy") < note.index("cash on delivery") and note.rstrip().endswith("place_grocery_order after they say yes.")
    assert all(" x " not in s["name"] for s in out.result["cart"]["they_usually_also_buy"])
