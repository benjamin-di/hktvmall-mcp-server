"""The things an account keeps buying, worked out from its order history (read-only).

A purchase is an item on an order that went through and was not cancelled; free gifts are not purchases. Orders are
what a person means by "how often", so two lines of one product in one order count once, with their quantities added.
"""

from __future__ import annotations

from collections import Counter
from datetime import date, datetime
from itertools import count
from statistics import median
from typing import Any

from .cart import money
from .deals import categories
from .orders import bought, not_bought
from .state import HKT
from .units import parse

MAX_LISTINGS = 100  # in one answer, whatever the number of families asked for


def _moment(placed: Any) -> datetime | None:
    try:
        moment = datetime.fromisoformat(str(placed))
    except ValueError:
        return None
    return moment.astimezone(HKT) if moment.tzinfo else moment.replace(tzinfo=HKT)


def summarize(orders: list[dict[str, Any]], today: date, min_orders: int) -> list[dict[str, Any]]:
    """``orders`` (orders.view with items) -> products bought in at least ``min_orders`` of them, most often first."""
    seen: dict[str, list[tuple[datetime, int, int | None]]] = {}
    titles: dict[str, tuple[datetime, str | None]] = {}
    for order in orders:
        moment = _moment(order.get("placed"))
        if moment is None or not_bought(order):
            continue
        in_order: dict[str, tuple[int, int | None]] = {}
        for row in filter(bought, order.get("items") or []):
            quantity, paid = in_order.get(row["id"], (0, 0))
            line = (row.get("line_total") or {}).get("cents")
            in_order[row["id"]] = (
                quantity + row["quantity"],
                None if paid is None or line is None else paid + line,
            )
            if row["id"] not in titles or moment > titles[row["id"]][0]:
                titles[row["id"]] = (moment, row.get("title"))
        for sku, (quantity, paid) in in_order.items():
            seen.setdefault(sku, []).append((moment, quantity, paid))
    out = []
    for sku, buys in seen.items():
        if len(buys) < min_orders:
            continue
        buys.sort(key=lambda b: b[0])
        _, quantity, paid = buys[-1]
        days = sorted({moment.date() for moment, _, _ in buys})
        counts = Counter(q for _, q, _ in buys)
        top = max(counts.values())
        # The most common quantity; when several are equally common, the most recent of them.
        usual = next(q for _, q, _ in reversed(buys) if counts[q] == top)
        gaps = [(b - a).days for a, b in zip(days, days[1:], strict=False)]
        history: dict[str, Any] = {
            "times_ordered": len(buys),
            "usual_quantity": usual,
            "first_bought": days[0].isoformat(),
            "last_bought": days[-1].isoformat(),
            "days_since_last": max(0, (today - days[-1]).days),
        }
        if gaps:
            history["usual_days_between"] = round(median(gaps))
        if paid is not None:
            history["last_unit_paid"] = money(round(paid / quantity))
        out.append({"id": sku, "title": titles[sku][1], "history": history})
    out.sort(key=lambda p: (-p["history"]["times_ordered"], p["history"]["days_since_last"], p["id"]))
    return out


def by_family(
    items: list[dict[str, Any]],
    orders: list[dict[str, Any]],
    hits: dict[str, dict[str, Any]],
    min_orders: int,
    limit: int,
) -> tuple[list[dict[str, Any]], list[tuple[list[str], int]]]:
    """``items`` (from ``summarize``, however rarely bought) as families: the listings of one brand in one pack size on
    one shelf, side by side. The ``limit`` families on the most orders, at least ``min_orders`` together, the most
    usual first.

    People buy the same bag of rice from whoever has it, so their most usual product can hide behind several listings
    with an order or two each. A family counts once towards ``limit`` and always comes whole (up to MAX_LISTINGS in
    all), so its flavours never push out another product and its count is never of a part. Whether two listings are
    the same product is not decided here: one word in one language, a sign or a letter can be the difference
    (strawberry, SPF50+, size M). But a mug and a lamp of one no-name brand, both "1pcs", are not even alike:
    a family shares a category, and one piece is no pack size. Every listing keeps its own numbers, and the reader
    sees both names next to each other. The second value names the families with several listings, each with the
    number of orders that had any.
    """

    def make(sku: str) -> tuple:
        hit = hits.get(sku) or {}
        brand, size = hit.get("brandEn"), parse(hit.get("packingSpecEn"))
        if not isinstance(brand, str) or not brand.strip() or not size or size == ("piece", 1):
            return (sku,)
        return brand.strip().casefold(), size

    def orders_with(ids: list[str]) -> int:
        return sum(not bought_in.isdisjoint(ids) for bought_in in contents)

    contents = [
        {row["id"] for row in order.get("items") or [] if bought(row)}
        for order in orders
        if _moment(order.get("placed")) is not None and not not_bought(order)
    ]
    members: dict[tuple, list[str]] = {}
    for item in items:
        shelves = set(categories(hits.get(item["id"]) or {}))
        for n in count():  # the first group of this brand and pack on one of its shelves, or a new one
            group = members.setdefault((*make(item["id"]), n), [])
            theirs = {c for sku in group for c in categories(hits.get(sku) or {})}
            if not group or not shelves or not theirs or shelves & theirs:
                group.append(item["id"])
                break
    first = {f: n for n, f in enumerate(members)}
    counts = {f: orders_with(ids) for f, ids in members.items()}
    usual = sorted((f for f in members if counts[f] >= min_orders), key=lambda f: (-counts[f], first[f]))[:limit]
    by_id = {item["id"]: item for item in items}
    out: list[dict[str, Any]] = []
    several = []
    for f in usual:
        ids = members[f][:MAX_LISTINGS]  # nobody has bought a hundred; if they did, it counts those shown
        if len(out) + len(ids) > MAX_LISTINGS:
            break
        counts[f] = orders_with(ids)
        together = {"orders_with_this_brand_and_pack": counts[f]} if len(ids) > 1 else {}
        out += [{**by_id[i], "history": by_id[i]["history"] | together} for i in ids]
        if together:
            several.append((ids, counts[f]))
    return out, several
