"""The things an account keeps buying, worked out from its order history (read-only).

A purchase is an item on an order that went through and was not cancelled; free gifts are not purchases. Orders are
what a person means by "how often", so two lines of one product in one order count once, with their quantities added.
"""

from __future__ import annotations

from collections import Counter
from datetime import date, datetime
from statistics import median
from typing import Any

from .cart import money
from .orders import bought, not_bought
from .state import HKT
from .units import parse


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
    items: list[dict[str, Any]], orders: list[dict[str, Any]], hits: dict[str, dict[str, Any]], limit: int
) -> tuple[list[dict[str, Any]], list[tuple[list[str], int]]]:
    """The first ``limit`` of ``items`` (from ``summarize``) with listings of one brand in one pack size side by side,
    the family on the most orders first.

    People buy the same case of water from whoever has it, so their most usual product can hide behind several listings
    with a few orders each. Whether two listings are the same product is not decided here: one word in one language, a
    sign or a letter can be the difference (strawberry, SPF50+, size M). Every listing keeps its own numbers, and the
    reader sees both names next to each other. The second value names the families with several listings in the result,
    each with the number of orders that had any of exactly those listings.
    """

    def family(sku: str) -> tuple:
        hit = hits.get(sku) or {}
        brand, size = hit.get("brandEn"), parse(hit.get("packingSpecEn"))
        return (brand.strip().casefold(), size) if isinstance(brand, str) and brand.strip() and size else (sku,)

    def orders_with(ids: list[str]) -> int:
        return sum(not bought_in.isdisjoint(ids) for bought_in in contents)

    contents = [
        {row["id"] for row in order.get("items") or [] if bought(row)}
        for order in orders
        if _moment(order.get("placed")) is not None and not not_bought(order)
    ]
    members: dict[tuple, list[str]] = {}
    for item in items:
        members.setdefault(family(item["id"]), []).append(item["id"])
    first = {f: n for n, f in enumerate(members)}
    rank = {f: (-orders_with(ids), first[f]) for f, ids in members.items()}
    shown = sorted(items, key=lambda i: rank[family(i["id"])])[:limit]  # stable within a family
    together: dict[tuple, list[str]] = {}
    for item in shown:
        together.setdefault(family(item["id"]), []).append(item["id"])
    counts = {f: orders_with(ids) for f, ids in together.items() if len(ids) > 1}
    out = []
    for item in shown:
        n = counts.get(family(item["id"]))
        out.append({**item, "history": item["history"] | ({"orders_with_this_brand_and_pack": n} if n else {})})
    return out, [(together[f], n) for f, n in counts.items()]
