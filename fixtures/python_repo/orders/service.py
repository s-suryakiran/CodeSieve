"""Order placement & fulfillment service.

This module owns the end-to-end flow:

    place_order -> validate_order -> check_inventory -> charge_payment
                -> reserve_stock -> emit_events

Each of these is a focal point at different times. The developer might
be editing `place_order` today and `reserve_stock` tomorrow; CodeSieve
should pick the right subset of context for each.
"""

from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal
from typing import Iterable

from orders.inventory import InventoryClient, OutOfStockError
from orders.payments import PaymentProcessor, PaymentDeclined
from orders.validation import validate_order, ValidationError
from orders.events import EventBus


@dataclass
class LineItem:
    sku: str
    qty: int
    unit_price: Decimal


@dataclass
class Order:
    id: str
    customer_id: str
    items: list[LineItem]
    total: Decimal


class OrderService:
    """Main orchestrator. Instances are safe to share across threads
    provided the injected clients are themselves thread-safe."""

    def __init__(self, inventory: InventoryClient,
                 payments: PaymentProcessor,
                 events: EventBus) -> None:
        self.inventory = inventory
        self.payments = payments
        self.events = events

    def place_order(self, order: Order) -> str:
        """Place an order. Returns a confirmation id.

        This is the hot path. It composes the lower-level primitives in
        a specific sequence so that partial failures leave the system
        in a recoverable state.
        """
        validate_order(order)
        for item in order.items:
            if not self.inventory.is_available(item.sku, item.qty):
                raise OutOfStockError(item.sku)

        charge_id = self.payments.charge(
            customer_id=order.customer_id,
            amount=order.total,
            idempotency_key=f"order:{order.id}",
        )

        try:
            self.inventory.reserve(order.id, order.items)
        except Exception:
            # Payment already captured; refund before bubbling up so
            # the customer isn't left with a charge against nothing.
            self.payments.refund(charge_id)
            raise

        self.events.publish("order.placed", {
            "order_id": order.id,
            "customer_id": order.customer_id,
            "charge_id": charge_id,
        })
        return charge_id

    def cancel_order(self, order_id: str) -> None:
        """Cancel an already-placed order."""
        self.inventory.release(order_id)
        self.events.publish("order.cancelled", {"order_id": order_id})

    def refund_order(self, order_id: str, charge_id: str) -> None:
        """Refund an already-charged order."""
        self.payments.refund(charge_id)
        self.events.publish("order.refunded", {
            "order_id": order_id,
            "charge_id": charge_id,
        })

    def bulk_place(self, orders: Iterable[Order]) -> list[str]:
        """Place a batch of orders. Stops on the first failure."""
        ids: list[str] = []
        for o in orders:
            ids.append(self.place_order(o))
        return ids
