"""Order history for re-ordering: read-only, and only what a re-order needs.

An order's page carries the address, payment and vouchers too; only its item lines are read (site.py), and
only product, quantity and the line total reach a tool result. ``entryPrice`` is the line total paid (the lines sum
to the order total), ``FREE`` marks a gift line.
"""

from __future__ import annotations

import hashlib
import json
import logging
import threading
from collections import Counter
from pathlib import Path
from typing import Any

from .cart import _amount, money
from .fsio import atomic_write_json

log = logging.getLogger(__name__)
FREE = "FREE"
ITEM_KEYS = frozenset({"id", "title", "quantity", "line_total", "free_gift", "status"})


class ItemCache:
    """Completed orders' items, kept as ``orders.json`` beside the account's state: a completed order never changes,
    so its potentially large page is read once rather than after every restart. It holds only what a tool result shows
    (``item``'s keys) and goes with the account's directory when the account is disconnected.

    An order counts as a purchase only with a ``mark``: whose account it was seen in (a digest of the email) and
    whether it was cancelled or failed as a whole, which its item lines do not say. On a personal computer
    somebody else may sign in next, and orders kept by an older release carry no mark until the order list shows them
    again."""

    def __init__(self, path: Path, limit: int = 1000) -> None:
        self.path, self.limit = path, limit
        self._lock = threading.Lock()
        self._marks: dict[str, list[Any]] = {}  # number -> [account digest, cancelled]
        self._orders = self._load()

    def _load(self) -> dict[str, list[dict[str, Any]]]:
        try:
            data = json.loads(self.path.read_text(encoding="utf-8"))
        except FileNotFoundError:
            return {}
        except (OSError, ValueError) as exc:
            log.warning("orders.json unreadable (%s); starting empty", type(exc).__name__)
            return {}
        orders = data.get("orders") if isinstance(data, dict) else None
        if not isinstance(orders, dict):
            return {}
        marks = data.get("marks")
        self._marks = {
            number: mark
            for number, mark in (marks.items() if isinstance(marks, dict) else ())
            if isinstance(mark, list) and [type(v) for v in mark] == [str, bool]
        }
        return {
            str(number): rows
            for number, rows in orders.items()
            if isinstance(rows, list) and all(isinstance(r, dict) and set(r) <= ITEM_KEYS for r in rows)
        }

    def get(self, number: str) -> list[dict[str, Any]] | None:
        with self._lock:
            return self._orders.get(number)

    def put(self, number: str, rows: list[dict[str, Any]], account: str | None = None, cancelled: bool = False) -> None:
        with self._lock:
            self._orders[number] = rows
            self._marks.pop(number, None)
            if account:
                self._marks[number] = [_digest(account), cancelled]
            while len(self._orders) > self.limit:
                self._orders.pop(next(iter(self._orders)))  # the oldest read first
            self._save()

    def mark(self, seen: dict[str, bool], account: str | None) -> None:
        """Note that ``account``'s order list shows these orders, each with whether it was cancelled as a whole."""
        if not account:
            return
        digest = _digest(account)
        with self._lock:
            new = {n: [digest, c] for n, c in seen.items() if n in self._orders and self._marks.get(n) != [digest, c]}
            if new:
                self._marks |= new
                self._save()

    def times_bought(self, account: str | None) -> dict[str, int]:
        """In how many of ``account``'s kept orders each product was bought; free gifts and cancelled ones are not."""
        if not account:
            return {}
        mine = [_digest(account), False]
        with self._lock:
            return dict(
                Counter(
                    sku
                    for number, rows in self._orders.items()
                    if self._marks.get(number) == mine
                    for sku in {r["id"] for r in rows if bought(r)}
                )
            )

    def _save(self) -> None:
        self._marks = {n: m for n, m in self._marks.items() if n in self._orders}
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            atomic_write_json(self.path, {"orders": self._orders, "marks": self._marks})
        except OSError as exc:  # still cached in memory
            log.error("could not persist orders.json (%s)", type(exc).__name__)


def _digest(account: str) -> str:
    return hashlib.sha256(account.encode()).hexdigest()[:16]


def bought(row: dict[str, Any]) -> bool:
    """Whether an item line (``item``) is a purchase: not a free gift and not cancelled."""
    return (
        isinstance(row.get("id"), str)
        and not row.get("free_gift")
        and "cancel" not in str(row.get("status") or "")
        and isinstance(row.get("quantity"), int)
        and row["quantity"] > 0
    )


def not_bought(order: dict[str, Any]) -> bool:
    """Whether nothing came of an order (``view``) as a whole: it was cancelled, or its status is "error". HKTVmall
    lists a checkout that did not go through with that status and no delivery, often beside the repeat that did."""
    status, deliveries = str(order.get("status") or "").lower(), order.get("deliveries") or []
    return any(word in status for word in ("cancel", "error", "fail")) or (
        bool(deliveries) and all(d.get("status") == "cancelled" for d in deliveries)
    )


def item(entry: dict[str, Any]) -> dict[str, Any]:
    product = entry.get("product") or {}
    paid = entry.get("entryPrice")
    gift = isinstance(paid, str) and paid.strip().upper() == FREE
    row: dict[str, Any] = {
        "id": product.get("code"),
        "title": entry.get("productName") or product.get("name"),
        "quantity": entry.get("quantity"),
        "line_total": money(0 if gift else _amount(paid)),
    }
    if gift:
        row["free_gift"] = True  # came with a promotion; adding it again is a paid item or not possible
    status = str(entry.get("statusCode") or "")
    if status and status != "ORDER_COMPLETE":
        row["status"] = status.lower()
    return row


def delivery(batch: dict[str, Any]) -> dict[str, Any]:
    """One delivery batch of an order (summaryList): when, and whether it arrived."""
    if batch.get("isCancelled"):
        status = "cancelled"
    elif batch.get("isDelivered"):
        status = "delivered"
    elif batch.get("isRescheduled"):
        status = "rescheduled"
    else:
        status = "scheduled"
    row = {"date": batch.get("deliveryDate") or batch.get("deliveryDateText"), "status": status}
    if batch.get("isPickup"):
        row["pickup"] = True
    if batch.get("deliveredByMsg"):
        row["by"] = batch["deliveredByMsg"]
    return row


def view(summary: dict[str, Any], items: list[dict[str, Any]] | None) -> dict[str, Any]:
    """One order; ``items`` None for a summary (the order list alone, without reading the order's page)."""
    total = summary.get("total") or {}
    row = {
        "order": summary.get("code"),
        "placed": summary.get("placed"),
        "status": summary.get("statusDisplay"),
        "total": money(_amount(total)),
        "deliveries": [delivery(b) for b in summary.get("summaryList") or [] if isinstance(b, dict)],
    }
    if items is not None:
        row["items"] = items
    return row


def shared_titles(shown: list[dict[str, Any]]) -> list[str]:
    """Titles that several product ids in these orders (``view``) share, each with its ids."""
    ids: dict[str, list[str]] = {}
    for order in shown:
        for row in order.get("items") or []:
            title, sku = row.get("title"), row.get("id")
            if isinstance(title, str) and isinstance(sku, str) and sku not in ids.setdefault(title.strip(), []):
                ids[title.strip()].append(sku)
    return [f"{title} ({', '.join(skus)})" for title, skus in ids.items() if len(skus) > 1]
