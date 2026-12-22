"""Sixty everyday searches against the real HKTVmall, as a guest: how good are the answers?

    uv run python evals/live_search.py

Six paced requests; prints a table and keeps nothing. The searches are what a household writes on a list, in English
and Chinese. Exits 1 when "cheapest" is not: when a product named as asked, on the same shelf, buyable and sold in the
same unit costs less than the one the search puts first. The rest is for reading: how many products get a unit price,
and which searches are flagged as finding something else.
"""

from __future__ import annotations

import sys
import tempfile
from pathlib import Path

from hktvmall_mcp import deals
from hktvmall_mcp.server import POOL
from hktvmall_mcp.session import LocalSession
from hktvmall_mcp.site import Site, Transport, cents
from hktvmall_mcp.state import StateStore
from hktvmall_mcp.units import ratio

ENGLISH = (
    "olive oil, water, firm tofu, eggs, fresh milk, chicken breast, toilet paper, bananas, dishwasher tablets, "
    "greek yogurt, basmati rice, oat milk, butter, spring onion, laundry detergent, garlic, ginger, tomatoes, "
    "potatoes, onions, carrots, lemons, avocado, salmon fillet, minced beef, bread, pasta, soy sauce, sparkling water, "
    "kitchen roll"
)
CHINESE = (
    "橄欖油 水 硬豆腐 雞蛋 鮮奶 雞胸肉 廁紙 香蕉 洗碗機洗滌片 希臘乳酪 印度香米 燕麥奶 牛油 蔥 洗衣液 "
    "蒜頭 薑 番茄 薯仔 洋蔥 紅蘿蔔 檸檬 牛油果 三文魚柳 免治牛肉 麵包 意粉 豉油 有氣礦泉水 廚房紙"
)
BATCH = 10


def each(hit):
    return ratio(cents(hit.get("sellingPrice")), hit.get("packingSpecEn"))


def beaten(query, hits, first):
    """The cheaper product that should have come first, looked for without the search's own idea of a shelf."""
    price, unit = each(first)
    shelves = set(deals.categories(first))
    for h in hits:
        if deals.named(query, h) and deals.buyable(h) and shelves & set(deals.categories(h)):
            other = each(h)
            if other and other[1] == unit and other[0] < price:
                return h
    return None


def main() -> int:
    queries = [*ENGLISH.split(", "), *CHINESE.split()]
    with tempfile.TemporaryDirectory(prefix="hktv-live-") as tmp:
        site = Site(Transport(StateStore(Path(tmp), budget=40)), LocalSession(Path(tmp) / "session.json"))
        answers = []
        for n in range(0, len(queries), BATCH):
            batch = queries[n : n + BATCH]
            answers += site.search([{"q": q, "zone": "supermarket", "limit": POOL} for q in batch])
    wrong, flagged, uncompared = [], [], []
    products = {h["code"]: h for a in answers for h in a["hits"]}
    for query, answer in zip(queries, answers, strict=True):
        hits = answer["hits"]
        if answer["failed"] or not hits:
            print(f"{query}: no answer")
            continue
        if not any(deals.named(query, h) for h in hits[:3]):
            flagged.append(query)
        found, loose = deals.cheapest(query, hits)
        if not found:
            uncompared.append(query)
            continue
        price, unit = each(found[0])
        better = beaten(query, hits, found[0])
        wrong += [query] if better else []
        mark = f"  BEATEN BY {better['nameEn'][:50]}" if better else "  (loose)" if loose else ""
        print(f"{query}: {len(found)} compared, {price / 100:.2f} per {unit}, {found[0]['nameEn'][:50]}{mark}")
    priced = sum(bool(each(h)) for h in products.values())
    print(f"\n{priced} of {len(products)} products have a unit price")
    print(f"flagged as something else: {', '.join(flagged) or 'none'}")
    print(f"not compared: {', '.join(uncompared) or 'none'}")
    print(f"wrong cheapest: {', '.join(wrong) or 'none'}")
    return 1 if wrong else 0


if __name__ == "__main__":
    sys.exit(main())
