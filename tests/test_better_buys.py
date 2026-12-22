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


def shelved(code, price, name, shelves, pack="", **extra):
    return {**product(code, price, name=name), "packingSpecEn": pack, "subCat2NameEn": shelves, **extra}


def test_every_shelf_of_a_product_counts_whatever_their_order():
    """HKTVmall lists the same toilet paper under one, two or three shelves: the first name alone hid the cheapest."""
    rolls = [shelved(f"DEAR{n}", 40 + n, "Toilet Paper", ["Tissues", "Bathroom Tissues"], "10 rolls") for n in range(4)]
    plain = [shelved(f"MID{n}", 35 + n, "Toilet Paper", ["Bathroom Tissues"], "10 rolls") for n in range(3)]
    cheap = shelved("CHEAP", 25, "Toilet Paper", ["Tissues & Disposables", "Bathroom Tissues"], "10 rolls")
    pocket = shelved("POCKET", 1, "Pocket Tissue, not Toilet Paper", ["Tissues", "Mini Tissues"], "10 rolls")
    found, loose = deals.cheapest("toilet paper", [*rolls, *plain, cheap, pocket])
    assert (
        [h["code"] for h in found][:2] == ["CHEAP", "MID0"] and not loose and "POCKET" not in {h["code"] for h in found}
    )
    for broken in (None, "Milk", [None, 3], {}):
        assert deals.categories({"subCat2NameEn": broken}) == []


def test_between_shelves_everything_shares_none_named_as_asked_is_left_out():
    top = [shelved(f"T{n}", 20 + n, "Fresh Milk", ["Dairy", "Drinks"], "1L") for n in range(10)]
    found, _ = deals.cheapest("milk", [*top, shelved("LOW", 10, "Fresh Milk", ["Dairy"], "1L")])
    assert found[0]["code"] == "LOW" and len(found) == 11
    lows = [shelved(f"LOW{p}", p, "Fresh Milk", ["Dairy"], "1L") for p in (5, 10)]
    thrice = [shelved("THRICE", 12, "Fresh Milk", ["Drinks"], "1L")] * 3
    assert deals.cheapest("milk", [*top, *lows, *thrice])[0][0]["code"] == "LOW5"
    assert deals.cheapest("milk", [top[0], top[0]]) == ([], False)  # HKTVmall repeating itself is no comparison


@pytest.mark.parametrize("stock", [None, 3, {}, {"stockLevelStatus": None}, {"stockLevelStatus": {"code": 5}}])
def test_a_malformed_stock_state_costs_only_that(stock):
    broken = {**sized("ODD", 1, "1L"), "stock": stock}
    assert server.product(broken)["availability"] == "unknown"
    found, _ = deals.cheapest("oat milk", [broken, sized("A", 5, "1L"), sized("B", 4, "1L")])
    assert [h["code"] for h in found] == ["B", "A"]


def test_one_product_alone_is_not_the_cheapest(service, site):
    site.products = {"RYE": sized("RYE", 40, "500g"), "TOAST": sized("TOAST", 12, "")}
    r = service.search([Query(q="oat milk")], "all", 3, "unit_price")
    assert r.results[0]["compared"] == 0 and [n["code"] for n in r.notes] == ["not_compared"]


def test_products_named_as_asked_decide_what_is_compared():
    """Two exact matches among many others were dropped, and "fresh milk" compared milk tea."""
    tea = [shelved(f"TEA{n}", 5 + n, "HK Style Milk Tea", ["Tea"], "1L") for n in range(8)]
    fresh = [shelved("DEAR", 27, "Fresh Milk", ["Milk"], "1L"), shelved("GOOD", 25, "Fresh Milk", ["Milk"], "1L")]
    other = shelved("SKIM", 22, "Skimmed Milk", ["Milk"], "1L")
    found, loose = deals.cheapest("fresh milk", [*tea, *fresh, other])
    assert [h["code"] for h in found] == ["SKIM", "GOOD", "DEAR"] and loose is True
    litter = [shelved(f"L{n}", 20, "Tofu Cat Litter", ["Cat Litter"], "2kg", nameZh="豆腐貓砂") for n in range(5)]
    silken = shelved("SOFT", 9, "Silken Tofu", ["Soya"], "300g", nameZh="硬滑豆腐")
    hard = shelved("HARD", 12, "Hard Tofu", ["Soya"], "300g", nameZh="硬豆腐")
    assert [h["code"] for h in deals.cheapest("硬豆腐", [*litter, silken, hard])[0]] == ["SOFT", "HARD"]
    powder = [shelved(f"P{n}", 5, "Milk Powder", ["Milk"], "500g") for n in range(5)]
    found, _ = deals.cheapest("fresh milk", [*powder, *fresh])
    assert [h["code"] for h in found] == ["GOOD", "DEAR"]  # and the unit they are sold in


def test_one_named_as_asked_is_shown_even_when_its_size_is_unknown(service, site):
    tea = [shelved(f"TEA{n}", 5 + n, "Milk Tea", ["Tea"], "1L") for n in range(5)]
    fresh = shelved("FRESH", 25, "Fresh Milk", ["Milk"])
    skim = [shelved(f"SKIM{n}", 20 + n, "Skimmed Milk", ["Milk"], "1L") for n in range(3)]
    for others, code in ((tea, "not_compared"), ([*tea, *skim], "loose_match")):  # milk tea is never the comparison
        site.search = lambda qs, hits=(*others, fresh): [{"total": 9, "hits": list(hits), "failed": False}]
        r = service.search([Query(q="fresh milk")], "all", 3, "unit_price")
        best = ["SKIM0", "SKIM1"] if code == "loose_match" else ["TEA0", "TEA1"]
        assert [p["id"] for p in r.results[0]["products"]] == [*best, "FRESH"]
        assert [n["code"] for n in r.notes] == [code]


def test_a_search_that_finds_something_else_says_so(service, site):
    """ "firm tofu" found three cat litters without a word."""
    litter = [shelved(f"L{n}", 20, "Tofu Cat Litter", ["Cat Litter"], "2kg") for n in range(3)]
    tofu = shelved("TOFU", 9, "Firm Tofu", ["Soya"], "300g")

    def notes(*hits, sort="relevance"):
        site.search = lambda qs: [{"total": len(hits), "hits": list(hits), "failed": False}]
        return service.search([Query(q="firm tofu")], "all", 3, sort).notes or []

    [note] = notes(*litter)
    assert note["code"] == "check_titles" and "firm tofu" in note["text"]
    assert notes(*litter[:2], tofu) == [] == notes()[1:] and [n["code"] for n in notes(*litter, tofu)] == [
        "check_titles"
    ]
    assert [n["code"] for n in notes(*litter, sort="unit_price")] == ["loose_match"]  # said once


def test_past_purchases_fit_the_search_and_the_most_bought_come_first(service, site):
    """What HKTVmall matches loosely is left out, and a long list shows the one they buy most."""
    butter = [shelved(f"B{n}", 30, "Salted Butter", ["Dairy", "Butter"]) for n in range(10)]
    soap = shelved("SOAP", 20, "Hand Soap", ["Soap"])
    ghee = shelved("GHEE", 60, "Ghee", ["Butter"])
    mine = [shelved(f"M{n}", 30, "Unsalted Butter", ["Butter"]) for n in range(3)]
    times = {"SOAP": 9, "GHEE": 8, "M0": 1, "M1": 2, "M2": 5}

    def before(query, found, bought, queries=1, failed=False):
        answers = [{"total": len(found), "hits": found, "failed": failed}] * queries
        answers += [{"total": len(bought), "hits": bought, "failed": False}] * queries
        site.search = lambda qs: answers
        results = service.search([Query(q=query)] * queries + [], "all", 3, "relevance", times).results
        return [p["id"] for p in results[0].get("bought_before", [])]

    assert before("butter", butter, [soap, *mine, ghee]) == ["M2", "M1", "M0"]
    assert before("butter", butter, [soap, ghee]) == ["GHEE"]  # its name does not say so, its shelf does
    assert before("butter", butter, [soap]) == []
    assert before("butter", butter, [soap, *mine, ghee], queries=15) == ["M2"]
    oils = [shelved(f"OIL{n}", 90, "Avocado Oil", ["Cooking Oil"]) for n in range(10)]
    assert before("avocado", oils, [shelved("M0", 20, "Avocado (2 pcs)", ["Fruits"]), soap]) == ["M0"]
    shop = [{**h, "mainCatNameEn": ["Supermarket"]} for h in butter]
    knife = shelved("SOAP", 60, "Butter Knife", ["Cutlery"], mainCatNameEn=["Housewares"])
    baking = {**mine[0], "subCat2NameEn": ["Baking"], "mainCatNameEn": ["Supermarket", "Housewares"]}
    assert before("butter", shop, [knife, baking]) == ["M0"]  # another shelf of the supermarket, not another department
    unshelved = [{**h, "subCat2NameEn": None} for h in butter]
    assert before("butter", unshelved, [soap, ghee, mine[0]]) == ["M0"]  # without shelves only the name can tell
    other_shelf = shelved("SOAP", 30, "Cooking Butter", ["Baking"])  # bought nine times
    assert before("butter", butter, [*mine, ghee, other_shelf]) == ["SOAP", "M2", "M1"]


def test_a_failed_look_at_past_purchases_is_said(service, site):
    site.search = lambda qs: [
        {"total": 1, "hits": [product("NEW", name="Tea")], "failed": False},
        {"total": 0, "hits": [], "failed": True},
    ]
    [note] = service.search([Query(q="tea")], "all", 3, "relevance", {"A": 1}).notes
    assert note["code"] == "past_purchases_unavailable" and "tea" in note["text"]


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

    assert answers(*(product(c, p, name="Tea") for c, p in (("A", 10), ("B", 11), ("FOREIGN", 1)))) == ["A"]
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
        listing("WATER1", "Example Spring", "12x1.5L", 118),
        listing("WATER2", "EXAMPLE SPRING ", "1.5L x 12", 97),
        listing("TEA", "Example Spring", "500ml", 9),
        listing("ONCE", "Example Dairy", "1L", 9),
    ]
    site.products = {h["code"]: h for h in listings}
    result = service.usual_items(20, 60, 2)
    assert "MILK + ONCE: 4 orders" in result.notes[0]["text"]
    assert [n["code"] for n in result.notes] == ["several_listings"] and "WATER1 + WATER2: 5 orders" in result.notes[0][
        "text"
    ]
    [first, second] = service.usual_items(
        1, 60, 2
    ).products  # one product was asked for: it comes with all its listings
    assert (first["id"], second["id"]) == ("WATER1", "WATER2")
    out = result.products
    # Water is on five orders over two listings, milk on four: the family leads, and no count is merged.
    assert [(p["id"], p["history"]["times_ordered"]) for p in out] == [
        ("WATER1", 3),
        ("WATER2", 3),
        ("MILK", 4),
        ("ONCE", 1),  # alone it is no habit, but it may be the same milk
        ("TEA", 2),
    ]
    assert [p["price"]["cents"] for p in out[:2]] == [11800, 9700]
    together = [p["history"].get("orders_with_this_brand_and_pack") for p in out]
    assert together == [5, 5, 4, 4, None]  # one order had both waters
    site.lookup_fails = True  # without brands every listing stands alone, by its own count
    assert [p["id"] for p in service.usual_items(20, 60, 2).products][0] == "MILK"


def test_a_family_comes_whole_and_its_count_covers_all_of_it():
    hits = {c: {"brandEn": "Example Dairy", "packingSpecEn": "500g"} for c in "ABCD"} | {"EGG": {}}
    days = [("2030-03-01", "A"), ("2030-03-02", "AB"), ("2030-03-03", "B"), ("2030-03-04", "C"), ("2030-03-05", "DD")]
    orders = [bought(day, *((c, 1, 100, {}) for c in codes)) for day, codes in days]
    orders += [bought(f"2030-02-0{n}", ("EGG", 1, 100, {})) for n in range(1, 5)]
    orders.append(bought("2030-03-06", ("A", 1, 100, {}), ("B", 1, 100, {}), status="cancelled"))
    orders.append(bought("2030-03-07", ("A", 0, 0, {"free_gift": True})))
    orders.append({**bought("2030-03-08", ("A", 1, 100, {})), "placed": None})

    def usually(min_orders, limit):
        rows, families = usual.by_family(usual.summarize(orders, date(2030, 3, 9), 1), orders, hits, min_orders, limit)
        together = [r["history"].get("orders_with_this_brand_and_pack") for r in rows]
        return [r["id"] for r in rows], together, [(sorted(ids), n) for ids, n in families]

    whole = [(["A", "B", "C", "D"], 5)]  # the cancelled, gift and undated ones count for nothing
    ids, together, families = usually(5, 9)
    assert sorted(ids) == ["A", "B", "C", "D"] and together == [5, 5, 5, 5] and families == whole
    ids, together, families = usually(2, 2)
    assert ids[-1] == "EGG" and together == [5, 5, 5, 5, None] and families == whole
    assert usually(2, 1)[2] == whole and usually(6, 9) == ([], [], [])


def test_a_staple_from_a_new_seller_every_time_is_still_usual(service, site):
    sellers = [f"WATER{n}" for n in range(4)]
    _history(site, 4, ["X"])
    for order, code in zip(site.orders["completed"], sellers, strict=True):
        site.order_entries[order["code"]] = [
            {"product": {"code": code}, "productName": code, "quantity": 1, "entryPrice": "$ 9"}
        ]
    site.products = {
        c: {**product(c, name=c), "brandEn": "Example Spring", "packingSpecEn": "1.5L x 12"} for c in sellers
    }
    out = service.usual_items(20, 60, 2)
    assert {p["id"] for p in out.products} == set(sellers)
    assert {p["history"]["orders_with_this_brand_and_pack"] for p in out.products} == {4}
    assert service.usual_items(20, 60, 5).products == []


def test_unlike_things_of_a_no_name_brand_are_no_habit():
    """A mug, a towel and a lamp of one no-name brand, each "1pcs", are three products bought once."""

    def usually(**hits):
        orders = [bought(f"2030-03-0{n + 1}", (c, 1, 100, {})) for n, c in enumerate(hits)]
        found = {c: {"brandEn": b, "packingSpecEn": p, "subCat2NameEn": s} for c, (b, p, s) in hits.items()}
        rows, families = usual.by_family(usual.summarize(orders, date(2030, 3, 9), 1), orders, found, 2, 9)
        return {r["id"] for r in rows}, [n for _, n in families]

    one = "1pcs"
    assert usually(MUG=("Any", one, ["Mugs"]), TOWEL=("Any", one, ["Towels"]), LAMP=("Any", one, ["Lamps"])) == (
        set(),
        [],
    )
    assert usually(A=("Any", one, ["Lamps"]), B=("Any", one, ["Lamps"])) == (set(), [])
    soap, drink, tea = ["Soap"], ["Drinks", "Tea"], ["Tea"]
    mixed = usually(A=("X", "500ml", soap), B=("X", "500ml", drink), C=("X", "500ml", tea), D=("X", "500ml", soap))
    assert mixed[0] == {"A", "B", "C", "D"} and mixed[1] == [2, 2]
    assert usually(A=("X", "500ml", soap), B=("X", "500ml", drink)) == (set(), [])


def test_flavours_never_push_out_another_product_and_the_answer_stays_bounded():
    def drink(n):
        return {"brandEn": "Example Soy", "packingSpecEn": "250ml x 6"}

    flavours = [f"SOY{n}" for n in range(3)]
    orders = [bought(f"2030-03-0{n + 1}", (flavours[n % 3], 1, 100, {})) for n in range(6)]
    orders += [bought(f"2030-02-0{n + 1}", ("MILK", 1, 100, {})) for n in range(5)]
    hits = {c: drink(c) for c in flavours}
    rows, _ = usual.by_family(usual.summarize(orders, date(2030, 3, 9), 1), orders, hits, 2, 2)
    assert [r["id"] for r in rows][-1] == "MILK" and len(rows) == 4
    many = [bought("2030-03-01", *((f"F{f}_{n}", 1, 100, {}) for f in range(5) for n in range(30)))] * 2
    hits = {f"F{f}_{n}": {"brandEn": f"Brand {f}", "packingSpecEn": "1L"} for f in range(5) for n in range(30)}
    rows, families = usual.by_family(usual.summarize(many, date(2030, 3, 9), 1), many, hits, 2, 50)
    assert len(rows) == 90 <= usual.MAX_LISTINGS and [len(ids) for ids, _ in families] == [30, 30, 30]
    huge = [bought("2030-03-01", *((f"F0_{n}", 1, 100, {}) for n in range(130)))] * 2
    hits = {f"F0_{n}": {"brandEn": "Brand", "packingSpecEn": "1L"} for n in range(130)}
    rows, _ = usual.by_family(usual.summarize(huge, date(2030, 3, 9), 1), huge, hits, 2, 1)
    assert len(rows) == usual.MAX_LISTINGS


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
