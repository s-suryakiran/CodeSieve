"""Payment processing abstractions."""

from __future__ import annotations

from decimal import Decimal
from typing import Protocol
import uuid


class PaymentDeclined(Exception):
    """Raised when the card issuer rejects a charge."""


class PaymentProcessor(Protocol):
    def charge(self, customer_id: str, amount: Decimal,
               idempotency_key: str) -> str: ...
    def refund(self, charge_id: str) -> None: ...


class FakeStripe:
    """Test double. Always succeeds unless `decline_next` is set."""

    def __init__(self):
        self.charges: dict[str, Decimal] = {}
        self.decline_next = False

    def charge(self, customer_id: str, amount: Decimal,
               idempotency_key: str) -> str:
        if self.decline_next:
            self.decline_next = False
            raise PaymentDeclined("card declined")
        charge_id = f"ch_{uuid.uuid4().hex[:12]}"
        self.charges[charge_id] = amount
        return charge_id

    def refund(self, charge_id: str) -> None:
        self.charges.pop(charge_id, None)
