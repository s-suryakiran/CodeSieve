"""Event bus abstraction used by OrderService to emit domain events."""

from __future__ import annotations

from typing import Any, Callable


class EventBus:
    """In-process pub/sub. Production would back this with Kafka/NATS."""

    def __init__(self):
        self._subs: dict[str, list[Callable[[dict[str, Any]], None]]] = {}

    def subscribe(self, topic: str,
                  handler: Callable[[dict[str, Any]], None]) -> None:
        self._subs.setdefault(topic, []).append(handler)

    def publish(self, topic: str, payload: dict[str, Any]) -> None:
        for h in self._subs.get(topic, []):
            try:
                h(payload)
            except Exception:
                # Event handlers must not break the producer.
                pass
