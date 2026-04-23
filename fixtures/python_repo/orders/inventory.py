"""Inventory availability and reservation."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Protocol, Iterable


class OutOfStockError(Exception):
    """Raised when a SKU does not have enough stock."""


@dataclass
class StockLevel:
    sku: str
    available: int
    reserved: int


class InventoryClient(Protocol):
    def is_available(self, sku: str, qty: int) -> bool: ...
    def reserve(self, order_id: str, items) -> None: ...
    def release(self, order_id: str) -> None: ...


class InMemoryInventory:
    """Simple in-memory implementation, suitable for tests."""

    def __init__(self, initial: dict[str, int] | None = None):
        self._levels: dict[str, StockLevel] = {
            sku: StockLevel(sku=sku, available=qty, reserved=0)
            for sku, qty in (initial or {}).items()
        }
        self._reservations: dict[str, list] = {}

    def is_available(self, sku: str, qty: int) -> bool:
        lvl = self._levels.get(sku)
        return bool(lvl and lvl.available >= qty)

    def reserve(self, order_id: str, items: Iterable) -> None:
        for item in items:
            lvl = self._levels.get(item.sku)
            if not lvl or lvl.available < item.qty:
                raise OutOfStockError(item.sku)
            lvl.available -= item.qty
            lvl.reserved += item.qty
        self._reservations[order_id] = list(items)

    def release(self, order_id: str) -> None:
        items = self._reservations.pop(order_id, [])
        for item in items:
            lvl = self._levels.get(item.sku)
            if not lvl:
                continue
            lvl.available += item.qty
            lvl.reserved -= item.qty
