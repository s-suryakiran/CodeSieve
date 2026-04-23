"""Unrelated reporting module.

This file mentions "order" frequently — a naive keyword-similarity RAG
would happily pull it into context when editing OrderService. But it
doesn't actually call anything in service.py, so the dependency graph
should correctly exclude it. This fixture exists to prove that.
"""

from __future__ import annotations

from collections import Counter
from typing import Iterable


def top_skus(order_log: Iterable, n: int = 10) -> list[tuple[str, int]]:
    """Return the top-N SKUs by quantity across a log of orders."""
    c: Counter = Counter()
    for order in order_log:
        for item in order.items:
            c[item.sku] += item.qty
    return c.most_common(n)


def daily_revenue(order_log: Iterable) -> dict[str, float]:
    """Sum revenue by ISO date."""
    out: dict[str, float] = {}
    for order in order_log:
        key = order.placed_at.date().isoformat()
        out[key] = out.get(key, 0.0) + float(order.total)
    return out


def average_order_value(order_log: Iterable) -> float:
    """Mean order total."""
    totals = [float(o.total) for o in order_log]
    return sum(totals) / len(totals) if totals else 0.0
