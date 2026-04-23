"""Pre-flight validation of Order objects."""

from __future__ import annotations

from decimal import Decimal


class ValidationError(ValueError):
    """Raised when an Order fails structural validation."""


def validate_order(order) -> None:
    """Check an order for obvious problems before we try to fulfill it."""
    if not order.id:
        raise ValidationError("missing order id")
    if not order.customer_id:
        raise ValidationError("missing customer id")
    if not order.items:
        raise ValidationError("empty order")

    computed = Decimal(0)
    for item in order.items:
        if item.qty <= 0:
            raise ValidationError(f"bad qty for {item.sku}")
        if item.unit_price < 0:
            raise ValidationError(f"negative price for {item.sku}")
        computed += Decimal(item.qty) * item.unit_price

    if abs(computed - order.total) > Decimal("0.01"):
        raise ValidationError(
            f"total mismatch: claimed {order.total} computed {computed}"
        )
