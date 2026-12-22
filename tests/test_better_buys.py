"""Usual items, cheaper alternatives, offers and the comparison with other supermarkets."""

import asyncio
import json
import re
from datetime import date
from pathlib import Path
from types import SimpleNamespace

import pytest
from conftest import product
from fastmcp import Client

from hktvmall_mcp import deals, errors, server, usual
from hktvmall_mcp.errors import HktvError
from hktvmall_mcp.server import Query

FIXTURES = Path(__file__).parent / "fixtures"
MARCH_2030 = 1_898_726_400.0  # inside the fixture offer's window


@pytest.fixture(autouse=True)
def march_2030(monkeypatch):
    """The comparison and offer clock, at the date the fixtures were "recorded"."""
    monkeypatch.setattr(deals, "time", SimpleNamespace(time=lambda: MARCH_2030))


def milk():
    hits = json.loads((FIXTURES / "search_hits.json").read_text(encoding="utf-8"))
    return next(h for h in hits if h["code"] == "H9990001_S_20000001B")


def test_an_offer_is_shown_only_while_it_runs():
    assert deals.multi_buy(milk(), MARCH_2030) == "Buy $60 of selected products, get a free Example Oat Drink"
    assert deals.multi_buy(milk(), 1_897_000_000.0) is None and deals.multi_buy(milk(), 1_900_000_000.0) is None
    window = {"startTime": 0, "endTime": 9e15}
    for bad in (
        None,
        [],
        {"name": 3, **window},
        {"name": "<br>", **window},
        {"name": "FREE"},
        {"name": "FREE", "startTime": "1000", "endTime": "2000"},
    ):
        assert deals.multi_buy({"thresholdPromotionEn": bad}) is None
    assert deals.multi_buy({"thresholdPromotionEn": {"name": "FREE", **window}}) == "FREE"


def test_other_supermarkets_are_named_as_hktvmall_names_them_and_similar_products_are_left_out():
    assert deals.other_supermarkets(milk()) == [
        {"store": "Supermarket A", "price": {"cents": 3150, "display": "HK$31.50"}, "recorded": "2030-03-02"},
        {"store": "Supermarket B", "price": {"cents": 1890, "display": "HK$18.90"}, "recorded": "2030-03-01"},
    ]
    assert deals.cheaper_at(milk(), 2000)["store"] == "Supermarket B"
    assert deals.cheaper_at(milk(), 1890) is None and deals.cheaper_at(milk(), None) is None
    day = {"recordDate": "02/03/2030"}
    broken = [
        None,
        {"code": "PP"},
        {"code": ["PP"], "priceValue": 5, **day},
        {"code": "PP", "priceValue": 0, **day},
        {"code": "PP", "priceValue": 1e308, **day},
        {"code": "PP", "priceValue": 10**310, **day},
        {"code": "PP", "priceValue": float("nan"), **day},
        {"code": "WE", "priceValue": 5, "recordDate": ""},
    ]
    for value in (broken, 1, "x", {}):
        assert deals.other_supermarkets({"kaPriceList": value}) == []


def test_an_old_price_elsewhere_is_not_quoted():
    assert len(deals.other_supermarkets(milk(), MARCH_2030)) == 2
    assert deals.other_supermarkets(milk(), MARCH_2030 + 86400 * 60) == []
    assert deals.cheaper_at(milk(), 2000, MARCH_2030 + 86400 * 60) is None
    assert deals.other_supermarkets(milk(), MARCH_2030 - 86400 * 9) == []  # nor one dated in the future


def test_search_stays_lean_and_details_carry_the_whole_comparison():
    lean, full = server.product(milk()), server.product(milk(), details=True)
    assert "other_supermarkets" not in lean and len(full["other_supermarkets"]) == 2 and "cheaper_at" not in full
    assert lean["sold"] == "1K+ Sold"


def test_a_product_nobody_rated_has_no_rating():
    assert "rating" not in server.product({**product("A"), "averageRating": 0.0, "numberOfReviews": 0})
    assert server.product({**product("A"), "averageRating": 4.5, "numberOfReviews": 2})["rating"] == 4.5


def test_a_summary_is_plain_text():
    hit = {**product("A"), "summaryEn": "Smooth&nbsp;and <b>creamy</b>\n taste"}
    assert server.product(hit, details=True)["summary"] == "Smooth and creamy taste"


def sized(code, price, pack, kind="Milk", stock="inStock", **extra):
    return {**product(code, price, stock, "oat milk"), "packingSpecEn": pack, "subCat2NameEn": [kind], **extra}


def test_cheapest_per_unit_compares_like_with_like(service, site):
    site.products = {
        h["code"]: h
        for h in (
            sized("DEAR", 30, "1L"),
            sized("CASE", 60, "1L x 4"),
            sized("MID", 20, "1000ml"),
            {**sized("NOSTOCKINFO", 1, "1L"), "stock": None},
            sized("GONE", 1, "1L", stock="outOfStock"),
            sized("SHUT", 1, "1L", storeClosedStatus=1),
            sized("POWDER", 1, "500g"),
            sized("BISCUIT", 1, "1L", kind="Snacks"),
            sized("UNCLEAR", 1, "Assorted"),
        )
    }
    row = service.search([Query(q="oat milk")], "supermarket", 2, "unit_price").results[0]
    assert [p["id"] for p in row["products"]] == ["CASE", "MID"] and row["compared"] == 3
    assert site.searches[0][0]["limit"] == server.POOL  # a wider pool than what is returned


def test_without_a_known_kind_nothing_is_compared():
    unknown = [{**sized(f"U{n}", 9, "Assorted"), "subCat2NameEn": None} for n in range(10)]
    assert deals.cheapest_per_unit([*unknown, sized("MILK", 20, "1L"), sized("SOAP", 5, "1L", kind="Soap")]) == []


def test_unit_prices_that_look_equal_are_still_ordered():
    dear, cheap = sized("DEAR", 10.4, "10 pcs"), sized("CHEAP", 9.6, "10 pcs")
    assert server.product(dear)["price_per_unit"] == {"cents": 104, "per": "piece"}
    tiny = [sized("DEAR", 0.34, "10 pcs"), sized("CHEAP", 0.26, "10 pcs")]
    assert [h["code"] for h in deals.cheapest_per_unit(tiny)] == ["CHEAP", "DEAR"]
    assert [h["code"] for h in deals.cheapest_per_unit([dear, cheap])] == ["CHEAP", "DEAR"]
    assert server.product(sized("S", 34, "1000 sheets"))["price_per_unit"] == {"cents": 340, "per": "100 sheets"}


def test_missing_stock_is_unknown_not_available():
    assert server.product({**product("A"), "stock": None})["availability"] == "unknown"


def test_unit_price_search_bounds_the_pool_for_a_long_list(service, site):
    service.search([Query(q="egg")] * 25, "all", 3, "unit_price")
    assert sum(q["limit"] for q in site.searches[0]) <= server.MAX_POOL


def test_nothing_comparable_is_said_not_guessed(service, site):
    site.products = {"A": sized("A", 5, "Assorted")}
    row = service.search([Query(q="oat milk")], "supermarket", 3, "unit_price").results[0]
    assert [p["id"] for p in row["products"]] == ["A"] and row["compared"] == 0  # HKTVmall's order, and says so
    [note] = service.search([Query(q="oat milk")], "supermarket", 3, "unit_price").notes
    assert note["code"] == "not_compared" and "oat milk" in note["text"]


def test_a_product_counts_as_named_only_when_every_word_is_there():
    hit = {"nameEn": "Free-range Fresh Eggs (10 pcs)", "nameZh": "走地鮮雞蛋", "brandEn": "Example Farm"}
    for q in ("egg", "fresh eggs", "Example farm eggs", "雞蛋", "eggs 雞蛋"):
        assert deals.named(q, hit), q
    for q in ("quail eggs", "鵪鶉蛋", "eggplant"):
        assert not deals.named(q, hit), q
    for q, name in (("tomatoes", "Cherry Tomato"), ("cookies", "Oat Cookie"), ("berries", "Goji Berry")):
        assert deals.named(q, {"nameEn": name}), q


def test_the_cheapest_is_named_as_asked_when_enough_are(service, site):
    fresh = [{**sized(f"FRESH{n}", 20 + n, "1L"), "nameEn": "Fresh Milk"} for n in range(3)]
    papaya = {**sized("PAPAYA", 5, "1L"), "nameEn": "Papaya Milk"}
    assert [h["code"] for h in deals.cheapest("fresh milk", [papaya, *fresh])[0]] == ["FRESH0", "FRESH1", "FRESH2"]
    few, loose = deals.cheapest("fresh milk", [papaya, *fresh[:2]])
    assert few[0]["code"] == "PAPAYA" and loose is True  # too few to compare: all of them, and said so
    site.products = {h["code"]: {**h, "nameEn": h["nameEn"] + " oat"} for h in [papaya, *fresh[:2]]}
    r = service.search([Query(q="milk oat"), Query(q="fresh milk")], "supermarket", 1, "unit_price")
    assert [n["code"] for n in r.notes or []] == []  # the first is named in full; the fake finds nothing for the second


def test_cheaper_others_never_hide_the_cheapest_one_named_as_asked(service, site):
    def milk(code, price, name, **extra):
        return {**sized(code, price, "1L"), "nameEn": name, **extra}

    farm, hill = milk("FARM", 45, "Farm Fresh Milk"), milk("HILL", 22, "Hill Fresh Milk")
    papaya = [milk(f"P{n}", 5 + n, "Papaya Milk") for n in range(3)]
    gone = milk("GONE", 1, "Lake Fresh Milk", stock={"stockLevelStatus": {"code": "outOfStock"}})

    def ids(per_query, *hits):
        site.search = lambda qs: [{"total": len(hits), "hits": list(hits), "failed": False}]
        r = service.search([Query(q="fresh milk")], "all", per_query, "unit_price")
        assert [n["code"] for n in r.notes] == ["loose_match"]
        return [p["id"] for p in r.results[0]["products"]]

    assert ids(3, gone, farm, hill, *papaya) == ["P0", "P1", "HILL"]
    assert ids(1, gone, farm, hill, papaya[0]) == ["HILL"]
    assert ids(1, farm, hill, milk("P9", 30, "Papaya Milk")) == ["HILL"]
    assert ids(2, gone, papaya[0], papaya[1]) == ["P0", "P1"]  # what is sold out is no answer to "cheapest"


def test_what_was_bought_before_is_found_wherever_it_ranks(service, site):
    names = {f"M{n}": "Oat Milk" for n in range(30)} | {
        "MINE": "Oat Milk Barista",
        "OLD": "Oat Milk Gone",
        "SOAP": "Soap",
    }
    site.products = {c: product(c, 10, "outOfStock" if c == "OLD" else "inStock", n) for c, n in names.items()}
    bought = {"MINE": 4, "OLD": 9, "SOAP": 20, "NOT_SOLD": 3}
    r = service.search([Query(q="oat milk"), Query(q="tea")], "supermarket", 2, "relevance", bought)
    milk, tea = r.results
    assert [p["id"] for p in milk["products"]] == ["M0", "M1"]  # HKTVmall's own order is left alone
    assert [(p["id"], p["times_bought"], p["availability"]) for p in milk["bought_before"]] == [
        ("OLD", 9, "out_of_stock"),
        ("MINE", 4, "in_stock"),
    ]
    assert "bought_before" not in tea and len(site.searches) == 2  # one request, and one to widen "tea"
    assert [q.get("codes") for q in site.searches[0][2:]] == [["SOAP", "OLD", "MINE", "NOT_SOLD"]] * 2
    plain = service.search([Query(q="oat milk")], "supermarket", 2)
    assert "bought_before" not in plain.results[0] and len(site.searches[-1]) == 1


def test_past_purchases_respect_the_price_limit_and_ignore_foreign_or_failed_answers(service, site):
    def answers(*mine, failed=False):
        site.search = lambda qs: [
            {"total": 1, "hits": [product("NEW", 5)], "failed": False},
            {"total": len(mine), "hits": list(mine), "failed": failed},
        ]
        [row] = service.search([Query(q="tea", max_price_cents=1000)], "all", 3, "relevance", {"A": 1, "B": 1}).results
        assert [p["id"] for p in row["products"]] == ["NEW"]
        return [p["id"] for p in row.get("bought_before", [])]

    assert answers(product("A", 10), product("B", 11), product("FOREIGN", 1)) == ["A"]
    assert answers(failed=True) == []


def test_a_call_never_answers_with_more_than_the_promised_number_of_products(service, site):
    site.products = {f"T{n}": product(f"T{n}", name="Tea") for n in range(30)}
    mine = {f"T{n}": 1 for n in range(9)}
    for queries in (1, 2, 5, 9, 10, 13, 25):
        for bought in (mine, None):
            r = service.search([Query(q="tea")] * queries, "all", 10, "relevance", bought)
            shown = sum(len(x["products"]) + len(x.get("bought_before", [])) for x in r.results)
            assert shown <= server.MAX_HITS and all(x["products"] for x in r.results), queries
            assert all(bool(x.get("bought_before")) == bool(bought) for x in r.results)
    three = service.search([Query(q="tea")] * 25, "all", 3, "relevance", mine)  # the default stays whole
    assert three.notes is None and all(len(x["products"]) == 3 for x in three.results)


def test_a_malformed_price_list_costs_only_the_list_price():
    for bad in ([None], 7, {"a": 1}, None):
        view = server.product({**product("A"), "priceList": bad})
        assert view["price"]["cents"] == 1000 and "list_price" not in view


def test_an_order_that_did_not_go_through_is_no_purchase():
    from hktvmall_mcp import orders

    failed = bought("2030-03-01", ("TEA", 1, 100, {}), status="error")
    went_through = bought("2030-03-02", ("TEA", 1, 100, {}))
    [row] = usual.summarize([failed, went_through, failed], date(2030, 3, 9), 1)
    assert row["history"]["times_ordered"] == 1 and row["history"]["first_bought"] == "2030-03-02"
    assert [orders.not_bought({"status": s}) for s in ("error", "cancelled", "completed", "processing", None)] == [
        True,
        True,
        False,
        False,
        False,
    ]


def _list_reads(service, site, offset=0):
    before = len([c for c in site.calls if c[0] == "order_list"])
    r = service.recent_orders(50, offset, items=False)
    return len([c for c in site.calls if c[0] == "order_list"]) - before, [o["order"] for o in r.orders], r


def test_older_order_pages_are_read_once_until_the_list_moves(service, site, monkeypatch):
    monkeypatch.setattr(service.session, "identity", lambda generation=None: "ann@example.com")
    _history(site, 28, ["EGG"])
    first, second = _list_reads(service, site), _list_reads(service, site)
    assert (first[0], second[0]) == (6, 1) and first[1] == second[1] and len(first[1]) == 28
    site.orders["completed"][0] = {**site.orders["completed"][0], "statusDisplay": "error"}
    assert _list_reads(service, site)[2].orders[0]["status"] == "error"  # the first page is always the fresh one
    newest = {**site.orders["completed"][1], "code": "H0000000099"}
    site.orders["completed"].insert(0, newest)
    reads, found, _ = _list_reads(service, site)
    assert reads == 6 and found == ["H0000000099", *first[1]]
    site.orders["completed"].insert(7, {**newest, "code": "H0000000098"})  # one that completed late, further down
    reads, found, _ = _list_reads(service, site)
    assert reads == 6 and found.index("H0000000098") == 7 and len(found) == 30


def test_order_pages_are_kept_for_the_proven_account_only(service, site, monkeypatch):
    who = {"email": "ann@example.com"}
    monkeypatch.setattr(service.session, "identity", lambda generation=None: who["email"])
    _history(site, 12, ["EGG"])
    assert [_list_reads(service, site)[0] for _ in range(2)] == [3, 1]
    for other in ("bob@example.com", None, "ann@example.com"):
        who["email"] = other
        assert _list_reads(service, site)[0] == 3, other


def test_an_order_completing_while_the_list_is_read_is_counted_once(service, site, monkeypatch):
    from conftest import FakeAccount

    _history(site, 9, ["EGG"])
    site.orders["processing"] = [{**site.orders["completed"].pop(0), "statusDisplay": "processing"}]
    real, moved = FakeAccount.order_list, []

    def order_list(self, page, processing_page=0):
        if page == 1 and not moved:
            moved.append(self.site.orders["processing"].pop())
            self.site.orders["completed"].insert(0, {**moved[0], "statusDisplay": "completed"})
        return real(self, page, processing_page)

    monkeypatch.setattr(FakeAccount, "order_list", order_list)
    _, found, r = _list_reads(service, site)
    assert moved and len(found) == len(set(found)) == r.total_orders == 9 and r.notes is None


def test_a_list_that_never_holds_still_is_a_retryable_error(service, site, monkeypatch):
    from conftest import FakeAccount

    _history(site, 9, ["EGG"])
    real = FakeAccount.order_list

    def order_list(self, page, processing_page=0):
        self.site.orders["completed"].insert(
            0, {**self.site.orders["completed"][0], "code": f"N{len(self.site.calls)}"}
        )
        return real(self, page, processing_page)

    monkeypatch.setattr(FakeAccount, "order_list", order_list)
    with pytest.raises(HktvError) as err:
        service.recent_orders(50, items=False)
    assert err.value.code == "upstream_error"


@pytest.mark.parametrize("offset", [0, 5])
def test_a_page_that_repeats_an_order_is_read_again_and_never_kept(service, site, monkeypatch, offset):
    from conftest import FakeAccount

    monkeypatch.setattr(service.session, "identity", lambda generation=None: "ann@example.com")
    _history(site, 10, ["EGG"])
    real, slips = FakeAccount.order_list, [1]

    def order_list(self, page, processing_page=0):
        got = real(self, page, processing_page)
        if page == 1 and slips and slips.pop():
            return {**got, "completed": self.site.orders["completed"][4:9]}  # the total does not give it away
        return got

    monkeypatch.setattr(FakeAccount, "order_list", order_list)
    everything = [o["code"] for o in site.orders["completed"]]
    for _ in range(2):
        _, found, r = _list_reads(service, site, offset)
        assert found == everything[offset:] and r.notes is None and r.next_offset is None


@pytest.mark.parametrize("kind", ["completed", "processing"])
def test_a_short_first_page_never_vouches_for_a_later_one(service, site, monkeypatch, kind):
    from conftest import FakeAccount

    monkeypatch.setattr(service.session, "identity", lambda generation=None: "ann@example.com")
    _history(site, 10, ["EGG"])
    if kind == "processing":
        rows = [{**o, "statusDisplay": "processing"} for o in site.orders["completed"]]
        site.orders = {"processing": rows, "completed": []}
    everything = [o["code"] for o in site.orders[kind]]
    assert _list_reads(service, site)[1] == everything
    real, faulty = FakeAccount.order_list, {"on": True}

    def order_list(self, page, processing_page=0):
        got = real(self, page, processing_page)
        rows = self.site.orders[kind]
        if faulty["on"]:  # the first page lost its last order, so the second starts one early
            got[kind] = rows[4:9] if (page if kind == "completed" else processing_page) else rows[:4]
        return got

    monkeypatch.setattr(FakeAccount, "order_list", order_list)
    for offset in (0, 5):  # not even the first four are certain: say so instead of guessing
        with pytest.raises(HktvError) as err:
            service.recent_orders(5, offset, items=False)
        assert err.value.code == "upstream_error" and err.value.payload()["retryable"] is True
    faulty["on"] = False
    assert _list_reads(service, site, 5)[1] == everything[5:]


def test_every_window_of_a_history_is_exact(service, site, monkeypatch):
    monkeypatch.setattr(service.session, "identity", lambda generation=None: "ann@example.com")
    for busy, done in ((0, 0), (0, 5), (3, 0), (6, 11), (5, 10)):
        _history(site, busy + done, ["EGG"])
        rows = site.orders["completed"]
        site.orders = {
            "processing": [{**o, "statusDisplay": "processing"} for o in rows[:busy]],
            "completed": rows[busy:],
        }
        for offset in range(busy + done + 2):
            for limit in (1, 4, 5, 6, 50):
                r = service.recent_orders(limit, offset, items=False)
                assert [o["order"] for o in r.orders] == [o["code"] for o in rows[offset : offset + limit]]
                end = offset + len(r.orders)
                assert r.notes is None and r.next_offset == (end if r.orders and end < len(rows) else None)


@pytest.mark.parametrize("bad", [[], [None] * 4, [{"statusDisplay": "completed"}] * 4])
def test_a_short_or_broken_page_is_said_never_kept_and_heals(service, site, monkeypatch, bad):
    from conftest import FakeAccount

    monkeypatch.setattr(service.session, "identity", lambda generation=None: "ann@example.com")
    _history(site, 9, ["EGG"])
    real, broken = FakeAccount.order_list, {"on": True}

    def order_list(self, page, processing_page=0):
        got = real(self, page, processing_page)
        return {**got, "completed": bad} if page == 1 and broken["on"] else got

    monkeypatch.setattr(FakeAccount, "order_list", order_list)
    _, found, r = _list_reads(service, site)
    assert len(found) == 5 and r.next_offset == 5 and [n["code"] for n in r.notes] == ["orders_missing"]
    assert "orders_missing" in {n["code"] for n in service.usual_items(5, 60, 2).notes}
    with pytest.raises(HktvError):
        service.recent_orders(5, 5, items=False)  # nothing at all is no answer
    broken["on"] = False
    _, found, r = _list_reads(service, site)
    assert len(found) == 9 and r.notes is None


def test_listings_of_one_brand_and_pack_come_together_with_their_own_numbers(service, site):
    def listing(code, brand, pack, price):
        return {**product(code, price, name=code), "brandEn": brand, "packingSpecEn": pack}

    _history(site, 7, ["X"])
    on = {"MILK": range(4), "WATER1": (0, 1, 4), "WATER2": (4, 5, 6), "TEA": (0, 1), "ONCE": (2,)}
    for n, order in enumerate(site.orders["completed"]):
        site.order_entries[order["code"]] = [
            {"product": {"code": c}, "productName": c, "quantity": 1, "entryPrice": "$ 9"} for c in on if n in on[c]
        ]
    listings = [
        listing("MILK", "Example Dairy", "1L", 20),
        listing("WATER1", "Example Spring", "12x750ml", 228),
        listing("WATER2", "EXAMPLE SPRING ", "750ml x 12", 196),
        listing("TEA", "Example Spring", "500ml", 9),
        listing("ONCE", "Example Dairy", "1L", 9),
    ]
    site.products = {h["code"]: h for h in listings}
    result = service.usual_items(20, 60, 2)
    assert [n["code"] for n in result.notes] == ["several_listings"] and "WATER1 + WATER2: 5 orders" in result.notes[0][
        "text"
    ]
    assert service.usual_items(1, 60, 2).notes is None  # nothing is said about a listing that is not shown
    out = result.products
    # Water is on five orders over two listings, milk on four: the family leads, and no count is merged.
    assert [(p["id"], p["history"]["times_ordered"]) for p in out] == [
        ("WATER1", 3),
        ("WATER2", 3),
        ("MILK", 4),
        ("TEA", 2),
    ]
    assert [p["price"]["cents"] for p in out[:2]] == [22800, 19600]
    together = [p["history"].get("orders_with_this_brand_and_pack") for p in out]
    assert together == [5, 5, None, None]  # one order had both; milk has one listing in the result
    site.lookup_fails = True  # without brands every listing stands alone, by its own count
    assert [p["id"] for p in service.usual_items(20, 60, 2).products][0] == "MILK"


def test_the_combined_count_covers_exactly_the_listings_shown():
    hits = {c: {"brandEn": "Example Dairy", "packingSpecEn": "500g"} for c in "ABCD"} | {"EGG": {}}
    days = [("2030-03-01", "A"), ("2030-03-02", "AB"), ("2030-03-03", "B"), ("2030-03-04", "C"), ("2030-03-05", "DD")]
    orders = [bought(day, *((c, 1, 100, {}) for c in codes)) for day, codes in days]
    orders += [bought(f"2030-02-0{n}", ("EGG", 1, 100, {})) for n in range(1, 5)]
    orders.append(bought("2030-03-06", ("A", 1, 100, {}), ("B", 1, 100, {}), status="cancelled"))
    orders.append(bought("2030-03-07", ("A", 0, 0, {"free_gift": True})))
    orders.append({**bought("2030-03-08", ("A", 1, 100, {})), "placed": None})

    def usually(min_orders, limit):
        rows, families = usual.by_family(usual.summarize(orders, date(2030, 3, 9), min_orders), orders, hits, limit)
        together = [r["history"].get("orders_with_this_brand_and_pack") for r in rows]
        return [r["id"] for r in rows], together, [(sorted(ids), n) for ids, n in families]

    # C and D are on one order each: below min_orders they are not shown, so they are not counted either.
    assert usually(2, 9) == (["EGG", "B", "A"], [None, 3, 3], [(["A", "B"], 3)])
    assert usually(2, 2) == (["EGG", "B"], [None, None], [])  # the other half is cut off: nothing to add up
    ids, together, families = usually(1, 9)
    assert ids[-1] == "EGG" and together == [5, 5, 5, 5, None] and families == [(["A", "B", "C", "D"], 5)]
    ids, _, [(shown, count)] = usually(1, 3)
    assert sorted(ids) == shown and count == len([1 for _, codes in days if set(codes) & set(shown)])


def test_orders_say_when_an_english_title_is_shared_by_several_products(service, site):
    _history(site, 3, ["X"])
    named = (("S1", "Set Yoghurt"), ("S2", "Set Yoghurt "), ("S1", "Set Yoghurt"))
    for order, (code, title) in zip(site.orders["completed"], named, strict=True):
        line = {"product": {"code": code}, "productName": title, "quantity": 1, "entryPrice": "$ 9"}
        site.order_entries[order["code"]] = [line, {**line, "product": {"code": "EGG"}, "productName": "Eggs"}]
    [note] = service.recent_orders(5).notes
    assert note["code"] == "same_title" and "Set Yoghurt (S1, S2)" in note["text"] and "Eggs" not in note["text"]
    assert service.recent_orders(5, items=False).notes is None and service.recent_orders(1).notes is None


def test_a_malformed_pack_size_or_brand_costs_only_what_it_says(service, site):
    broken = {**product("EGG"), "packingSpecEn": 750, "brandEn": ["x"]}
    view = server.product(broken)
    assert view["price"]["cents"] == 1000 and "price_per_unit" not in view
    _history(site, 2, ["EGG"])
    site.products = {"EGG": broken}
    assert service.usual_items(20, 60, 2).products[0]["history"]["times_ordered"] == 2


def test_the_order_cache_counts_one_accounts_purchases_and_survives_a_restart(tmp_path):
    from hktvmall_mcp.orders import ItemCache

    path = tmp_path / "orders.json"
    line = {"id": "A", "title": "a", "quantity": 1, "line_total": None}
    cache = ItemCache(path)
    gift, gone = {**line, "id": "GIFT", "free_gift": True}, {**line, "id": "C", "status": "cancelled"}
    cache.put("1", [line, line, gift, gone], "ann@example.com")
    cache.put("2", [line], "ann@example.com")
    cache.put("3", [line], "ann@example.com", cancelled=True)
    cache.put("4", [line])  # nobody's: seen while the sign-in was unproven
    for c in (cache, ItemCache(path)):
        assert c.times_bought("ann@example.com") == {"A": 2}
        assert c.times_bought("bob@example.com") == {} == c.times_bought(None)
    assert "ann" not in path.read_text()
    cache.mark({"2": True, "4": False, "unknown": False}, "ann@example.com")
    assert ItemCache(path).times_bought("ann@example.com") == {"A": 2}  # 2 was cancelled, 4 turned out to be theirs


def test_orders_an_older_release_kept_count_once_the_order_list_shows_them(tmp_path):
    from hktvmall_mcp.orders import ItemCache

    path = tmp_path / "orders.json"
    path.write_text('{"orders": {"9": [{"id": "A", "quantity": 1}]}, "marks": {"9": ["x"], "8": 3}}')
    cache = ItemCache(path)
    assert cache.get("9") and cache.times_bought("ann@example.com") == {}
    cache.mark({"9": False}, None)
    assert cache.times_bought("ann@example.com") == {}
    cache.mark({"9": False}, "ann@example.com")
    assert cache.times_bought("ann@example.com") == {"A": 1}


def test_purchases_belong_to_the_account_signed_in_now(service, site, monkeypatch):
    who = {"email": "ann@example.com"}
    monkeypatch.setattr(service.session, "identity", lambda generation=None: who["email"])
    _history(site, 2, ["EGG"])
    whole = {"summaryList": [{"isCancelled": True}]}
    site.orders["completed"].append({**site.orders["completed"][0], "code": "H0000000099", **whole})
    site.order_entries["H0000000099"] = site.order_entries["H0000000000"]
    service.recent_orders(10)
    assert service.purchases() == {"EGG": 2}  # not the cancelled one, on the very first read
    for other in ("bob@example.com", None):
        who["email"] = other
        assert service.purchases() == {}


def test_a_session_names_its_account_only_while_it_is_proven(service, clock):
    from tests_support import EMAIL, publish_snapshot

    session = service.session
    assert session.identity() is None
    publish_snapshot(service.settings.snapshot_path, clock())
    assert session.identity() is None  # not proven yet
    session.checkout_client()
    session.mark("live", 1)
    assert session.identity() == session.identity(1) == EMAIL.casefold() and session.identity(2) is None
    session.mark("dead", 1)
    assert session.identity() is None


def bought(day, *items, status="completed", deliveries=()):
    rows = [
        {"id": i, "title": f"{i} {day}", "quantity": q, "line_total": {"cents": c, "display": ""}, **x}
        for i, q, c, x in items
    ]
    return {"placed": f"{day}T23:30:00+08:00", "status": status, "deliveries": list(deliveries), "items": rows}


def test_usual_items_count_orders_quantities_and_rhythm():
    orders = [
        bought("2030-03-01", ("MILK", 2, 5000, {}), ("GIFT", 1, 0, {"free_gift": True})),
        bought("2030-02-19", ("MILK", 1, 2600, {}), ("MILK", 1, 2600, {}), ("ONCE", 1, 100, {})),
        bought("2030-02-12", ("MILK", 4, 9000, {}), ("GIFT", 1, 0, {"free_gift": True})),
        bought("2030-02-11", ("MILK", 9, 9000, {}), status="cancelled"),
        bought("2030-02-10", ("MILK", 9, 9000, {}), deliveries=[{"status": "cancelled"}]),
        bought("2030-02-09", ("MILK", 9, 9000, {"status": "cancelled"})),
    ]
    assert usual.summarize(orders, date(2030, 3, 11), 2) == [
        {
            "id": "MILK",
            "title": "MILK 2030-03-01",
            "history": {
                "times_ordered": 3,
                "usual_quantity": 2,
                "first_bought": "2030-02-12",
                "last_bought": "2030-03-01",
                "days_since_last": 10,
                "usual_days_between": 8,
                "last_unit_paid": {"cents": 2500, "display": "HK$25.00"},
            },
        }
    ]
    assert {r["id"] for r in usual.summarize(orders, date(2030, 3, 11), 1)} == {"MILK", "ONCE"}
    assert usual.summarize([{"placed": None, "items": orders[0]["items"]}], date(2030, 3, 11), 1) == []


def test_the_later_of_two_orders_on_one_day_is_the_latest():
    def at(hour, quantity, cents):
        item = {"id": "A", "title": f"at {hour}", "quantity": quantity, "line_total": {"cents": cents}}
        return {"placed": f"2030-03-01T{hour}:00:00+08:00", "status": "completed", "items": [item]}

    for orders in ([at(19, 3, 3000), at(10, 1, 1500)], [at(10, 1, 1500), at(19, 3, 3000)]):
        [row] = usual.summarize(orders, date(2030, 3, 1), 2)
        assert row["title"] == "at 19" and row["history"]["usual_quantity"] == 3
        assert row["history"]["last_unit_paid"]["cents"] == 1000 and "usual_days_between" not in row["history"]


def _history(site, count, items):
    site.orders["completed"] = [
        {"code": f"H00000000{n:02d}", "placed": f"2030-03-{28 - n:02d}T10:00:00+08:00", "statusDisplay": "completed"}
        for n in range(count)
    ]
    site.order_entries = {
        o["code"]: [{"product": {"code": c}, "productName": c, "quantity": 1, "entryPrice": "$ 9.00"} for c in items]
        for o in site.orders["completed"]
    }


def test_usual_items_carry_todays_price_and_say_what_is_no_longer_sold(service, site):
    _history(site, 3, ["EGG", "OLD"])
    out = service.usual_items(20, 60, 2)
    rows = {p["id"]: p for p in out.products}
    assert rows["EGG"]["price"]["cents"] == 2450 and rows["EGG"]["history"]["times_ordered"] == 3
    assert rows["OLD"]["availability"] == "not_found" and rows["OLD"]["title"] == "OLD"
    assert out.orders_read == out.total_orders == 3 and out.notes is None


def test_usual_items_without_prices_never_call_anything_unsold(service, site):
    _history(site, 3, ["EGG"])
    for site.lookup_fails, site.products, site.search_up in ((True, {}, True), (False, {}, False)):
        out = service.usual_items(20, 60, 2)
        assert "availability" not in out.products[0] and out.notes[0]["code"] == "prices_unavailable"


def test_usual_items_read_ten_new_order_pages_a_call_and_say_so(service, site):
    _history(site, 14, ["EGG"])
    first = service.usual_items(20, 60, 2)
    assert first.orders_read == 10 and first.total_orders == 14 and first.notes[0]["code"] == "more_to_read"
    second = service.usual_items(20, 60, 2)
    assert second.orders_read == 14 and second.notes is None
    assert second.products[0]["history"]["times_ordered"] == 14


def test_calling_again_gets_past_orders_still_on_their_way(service, site, clock):
    _history(site, 12, ["EGG"])
    site.orders["processing"] = [{**o, "statusDisplay": "processing"} for o in site.orders["completed"][:10]]
    site.orders["completed"] = site.orders["completed"][10:]
    assert service.usual_items(20, 60, 2).orders_read == 10
    again = service.usual_items(20, 60, 2)
    assert again.orders_read == 12 and again.notes is None
    reads = len([c for c in site.calls if c[0] == "order_entries"])
    clock.now += server.OPEN_ORDER_TTL  # they can still change, so they are read again later
    service.usual_items(20, 60, 2)
    assert len([c for c in site.calls if c[0] == "order_entries"]) > reads


def test_an_order_that_completed_meanwhile_is_read_again(service, site):
    _history(site, 2, ["EGG"])
    done = site.orders["completed"]
    site.orders = {"processing": [{**done[0], "statusDisplay": "processing"}], "completed": done[1:]}
    assert service.usual_items(20, 60, 2).products[0]["history"]["times_ordered"] == 2
    site.orders = {"processing": [], "completed": done}
    site.order_entries[done[0]["code"]][0] = {**site.order_entries[done[0]["code"]][0], "statusCode": "CANCELLED"}
    assert service.usual_items(20, 60, 2).products == []


def test_an_account_without_orders_has_no_usual_items(service, site):
    out = service.usual_items(20, 60, 2)
    assert out.products == [] and out.total_orders == 0 and out.notes is None


def test_texts_name_tools_without_a_prefix_a_gateway_may_replace(service):
    async def go():
        async with Client(server.create_server(service)) as c:
            return [json.dumps([t.description, t.input_schema, t.output_schema]) for t in await c.list_tools()]

    for text in [*asyncio.run(go()), server.INSTRUCTIONS, *errors.NEXT_STEP.values()]:
        assert not re.search(r"hktv_[a-z]", text), text
