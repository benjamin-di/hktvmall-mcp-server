"""Finding the better buy from fields HKTVmall's search already sends: multi-buy offers, its own price comparison with
two other supermarkets, and unit prices compared within one kind of product.
"""

from __future__ import annotations

import html
import re
import time
from collections import Counter
from datetime import datetime, timedelta
from typing import Any

from .cart import in_stock, money, stock_code, store_closed
from .site import cents
from .state import HKT
from .units import ratio

DEAL_CHARS = 160
# HKTVmall's product page calls the two supermarkets it compares with "Supermarket A" and "Supermarket B" and names
# neither, so nor does this. Its list has further codes whose price is for a merely similar product: never shown.
SUPERMARKETS = {"PP": "Supermarket A", "WE": "Supermarket B"}
MAX_PRICE_AGE = timedelta(days=14)  # HKTVmall records most of these daily; an old one is not "now cheaper elsewhere"
MIN_NAMED = 3  # fewer comparable products than this, named as asked, are too few to call one the cheapest
WORD = re.compile(r"[a-z0-9]+")
CJK = re.compile(r"[\u3400-\u9fff]+")
KIND_SAMPLE = 10  # the best matches that decide which kind of product a search is about


def multi_buy(hit: dict[str, Any], now: float | None = None) -> str | None:
    """A running "buy X, get Y" offer in HKTVmall's words; what it needs and gives is decided at checkout."""
    offer = hit.get("thresholdPromotionEn")
    if not isinstance(offer, dict):
        return None
    now_ms = (time.time() if now is None else now) * 1000
    start, end = offer.get("startTime"), offer.get("endTime")
    if not (_number(start) and _number(end) and start <= now_ms <= end):  # not known to be running: not advertised
        return None
    text = offer.get("name") or offer.get("label")
    if not isinstance(text, str):
        return None
    return plain(text)[:DEAL_CHARS] or None


def plain(text: str) -> str:
    """HKTVmall's text without its markup and entities, on one line."""
    return re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", text))).strip()


def _number(value: Any) -> bool:
    return isinstance(value, int | float) and not isinstance(value, bool)


def other_supermarkets(hit: dict[str, Any], now: float | None = None) -> list[dict[str, Any]]:
    """The same product's recent price at the two supermarkets HKTVmall compares with, and the day it was recorded.
    An extra: whatever is wrong with an entry leaves that entry out, never the product."""
    today = datetime.fromtimestamp(time.time() if now is None else now, HKT).date()
    rows, out = hit.get("kaPriceList"), []
    for row in rows if isinstance(rows, list) else []:
        code = row.get("code") if isinstance(row, dict) else None
        store = SUPERMARKETS.get(code) if isinstance(code, str) else None
        value = row.get("priceValue") if store else None
        if not _number(value) or not 0 < value < 1_000_000:
            continue
        try:
            recorded = datetime.strptime(str(row.get("recordDate")), "%d/%m/%Y").date()
        except ValueError:
            continue
        if not timedelta(0) <= today - recorded <= MAX_PRICE_AGE:
            continue
        out.append({"store": store, "price": money(round(value * 100)), "recorded": recorded.isoformat()})
    return out


def cheaper_at(hit: dict[str, Any], price: int | None, now: float | None = None) -> dict[str, Any] | None:
    """The cheapest of them, only when it is below HKTVmall's price."""
    cheaper = [o for o in other_supermarkets(hit, now) if price and o["price"]["cents"] < price]
    return min(cheaper, key=lambda o: o["price"]["cents"]) if cheaper else None


def _forms(word: str) -> set[str]:
    """A word and its possible singulars ("cookies" -> cookie; "tomatoes" -> tomato; "berries" -> berry)."""
    forms = {word}
    if len(word) > 3 and word.endswith("s") and not word.endswith("ss"):
        forms.add(word[:-1])
        if word.endswith("es"):
            forms.add(word[:-2])
        if word.endswith("ies"):
            forms.add(word[:-3] + "y")
    return forms


def named(query: str, hit: dict[str, Any]) -> bool:
    """Whether the product's name or brand says every word searched for. HKTVmall also matches descriptions and near
    words, so "fresh milk" finds papaya milk and "instant coffee" canned coffee."""
    english = " ".join(str(hit.get(k) or "") for k in ("nameEn", "brandEn")).lower()
    chinese = str(hit.get("nameZh") or "") + english
    words = set().union(*(_forms(w) for w in WORD.findall(english)), set())
    asked = query.lower()
    return all(_forms(w) & words for w in WORD.findall(asked)) and all(c in chinese for c in CJK.findall(asked))


def cheapest(query: str, hits: list[dict[str, Any]]) -> tuple[list[dict[str, Any]], bool]:
    """``cheapest_per_unit`` among the products named as asked, or, when too few of those compare, among all matches.
    The flag says that some of the result are not named as asked, so the reader has to check what they are."""
    exact = cheapest_per_unit([h for h in hits if named(query, h)])
    if len(exact) >= MIN_NAMED:
        return exact, False
    every = cheapest_per_unit(hits)
    return every, any(not named(query, h) for h in every)


def cheapest_per_unit(hits: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """The hits that can be compared, lowest unit price first.

    A search for "oat milk" also matches oat biscuits, and a price per 100 g says nothing about one per 100 ml. So
    only products of the kind the best matches are, buyable now, with a unit price in the most common unit, compete.
    Without a known kind nothing is compared.
    """
    kinds = Counter(k for h in hits[:KIND_SAMPLE] if (k := _kind(h)))
    if not kinds:
        return []
    kind = kinds.most_common(1)[0][0]
    hits = [h for h in hits if _kind(h) == kind]
    priced = []
    for h in hits:
        if not buyable(h):
            continue
        each = ratio(
            cents(h.get("sellingPrice")), h.get("packingSpecEn")
        )  # unrounded: 2.6 and 3.4 cents both show as 3
        if each:
            priced.append((*each, h))
    if not priced:
        return []
    per = Counter(p for _, p, _ in priced).most_common(1)[0][0]
    return [h for _, _, h in sorted((x for x in priced if x[1] == per), key=lambda x: x[0])]


def buyable(hit: dict[str, Any]) -> bool:
    """Known to be for sale now: HKTVmall says it is in stock and its shop is open."""
    return stock_code(hit) is not None and in_stock(hit) and not store_closed(hit)


def _kind(hit: dict[str, Any]) -> str | None:
    names = hit.get("subCat2NameEn")
    return names[0] if isinstance(names, list) and names and isinstance(names[0], str) else None
