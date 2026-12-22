"""Unit prices from HKTVmall's pack size (``packingSpecEn``), only when the size is unambiguous.

On the results of 60 everyday searches about half the products got a unit price: more than a third state no pack size
at all (most fresh fruit and vegetables), and of the stated ones it read three in four and refused the rest
(tests/fixtures/pack_sizes.json pins every branch). The pack size, not the title, is the source: titles drop
multipliers ("Full Case 1L" is ``12x1L``). Ranges, mixed packs ("530ml+530g"), alternatives ("1L / 1000ml"), two
measures and free text are refused, because a wrong unit price misleads more than a missing one.
"""

from __future__ import annotations

import re
from typing import Any

MEASURES = {
    "ml": ("ml", 1),
    "milliliters": ("ml", 1),
    "l": ("ml", 1000),
    "ltr": ("ml", 1000),
    "litre": ("ml", 1000),
    "liter": ("ml", 1000),
    "g": ("g", 1),
    "gm": ("g", 1),
    "kg": ("g", 1000),
}
# Counted things that become a unit of their own. A tablet, a capsule and a pod are each one dose or wash, and sellers
# write the same product as "50pcs", "50 tablets" or "50 capsules", so all of them are pieces and compare.
COUNT_UNIT = {
    **dict.fromkeys(("roll", "rolls"), "roll"),
    **dict.fromkeys(("sheet", "sheets"), "sheet"),
    **dict.fromkeys(("pc", "pcs", "piece", "pieces", "eggs"), "piece"),
    **dict.fromkeys(("tablet", "tablets", "tab", "tabs", "capsule", "capsules", "pill", "pills"), "piece"),
    **dict.fromkeys(("pod", "pods", "softgel", "softgels"), "piece"),
}
# Containers only multiply what is in them ("90g x 5 packs"); a bare "3 bags" says nothing about the content.
COUNTS = {"pack", "packs", "pk", "bag", "bags", "bottle", "bottles", "can", "cans", "box", "boxes"} | set(COUNT_UNIT)
AMBIGUOUS = re.compile(r"[+~/]|\d\s*-\s*\d")
PART = re.compile(r"(\d+(?:\.\d+)?)\s*([a-z]+)?\.?", re.I)
TIMES = re.compile(r"\s*[x×*]\s*(?=\d)", re.I)  # only before a number: "3 boxes" holds no multiplication
# The size in brackets, alone or after how it is cut: "6-slice (230g)". Anything else beside the brackets
# may be another size or a multiplier ("6-pack (250ml)", "(250ml) x 6", "500g (250g)") and is refused.
PAREN = re.compile(r"(?:\d+-slices?\s*)?\((\d+(?:\.\d+)?)\s*(ml|l|g|kg)\)", re.I)
SUFFIX = re.compile(r"\s*\b(?:family\s+)?pack$", re.I)
PREFIX = re.compile(r"^box\s+of\s+", re.I)


def parse(spec: str | None) -> tuple[str, float] | None:
    """('ml'|'g', total) or ('roll'|'sheet'|'piece', count), or None when the size is not certain."""
    if not isinstance(spec, str) or not spec or AMBIGUOUS.search(spec):
        return None
    s = PREFIX.sub("", SUFFIX.sub("", spec.strip()))
    paren = PAREN.fullmatch(s)
    if paren:
        s = paren.group(1) + paren.group(2)
    parts = [p.strip() for p in TIMES.split(s) if p.strip()]
    measure: tuple[str, float] | None = None
    multiplier, counted = 1.0, None
    for part in parts:
        m = PART.fullmatch(part)
        if not m:
            return None
        n, unit = float(m.group(1)), (m.group(2) or "").lower()
        if n <= 0:
            return None
        if unit in MEASURES:
            if measure:
                return None
            base, factor = MEASURES[unit]
            measure = (base, n * factor)
        elif unit in COUNTS or unit == "":
            multiplier *= n
            if unit in COUNT_UNIT:
                if counted and counted != COUNT_UNIT[unit]:
                    return None  # "10 rolls x 200 sheets": per roll or per sheet?
                counted = COUNT_UNIT[unit]
        else:
            return None
    if measure:
        return measure[0], measure[1] * multiplier
    if counted and len(parts) <= 2:
        return counted, multiplier
    return None


def ratio(cents: int | None, spec: str | None) -> tuple[float, str] | None:
    """The unrounded unit price in cents and its unit, for comparing; None when price or size is not certain."""
    size = parse(spec)
    if not size or not cents:
        return None
    base, qty = size
    if base in ("ml", "g"):
        return cents * 100 / qty, f"100{base}"
    if base == "sheet":  # one sheet costs a few cents: too little to show or compare
        return cents * 100 / qty, "100 sheets"
    return cents / qty, base


def unit_price(cents: int | None, spec: str | None) -> dict[str, Any] | None:
    """{cents, per} per 100ml, 100g, 100 sheets, roll or piece; None when the price or the size is not certain."""
    each = ratio(cents, spec)
    return {"cents": round(each[0]), "per": each[1]} if each else None
