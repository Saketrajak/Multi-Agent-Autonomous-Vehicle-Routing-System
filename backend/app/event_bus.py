"""Asynchronous event-driven Pub/Sub EventBus for multi-agent coordination."""

import asyncio
from collections import defaultdict, deque
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
from typing import Any, Awaitable, Callable


@dataclass
class AgentEvent:
    topic: str
    source: str
    payload: dict[str, Any]
    timestamp: str


EventHandler = Callable[[AgentEvent], Awaitable[None]]


class AsyncEventBus:
    """In-process asyncio event bus enabling decoupled V2V & agent-to-agent coordination."""

    def __init__(self, history_size: int = 150) -> None:
        self._subscribers: dict[str, list[EventHandler]] = defaultdict(list)
        self._history: deque[AgentEvent] = deque(maxlen=history_size)

    def subscribe(self, topic: str, handler: EventHandler) -> None:
        self._subscribers[topic].append(handler)

    async def publish(self, topic: str, source: str, payload: dict[str, Any]) -> AgentEvent:
        event = AgentEvent(
            topic=topic,
            source=source,
            payload=payload,
            timestamp=datetime.now(timezone.utc).isoformat(),
        )
        self._history.append(event)
        handlers = list(self._subscribers.get(topic, [])) + list(self._subscribers.get("*", []))
        if handlers:
            await asyncio.gather(*(h(event) for h in handlers), return_exceptions=True)
        return event

    def recent_events(self, limit: int = 30) -> list[dict[str, Any]]:
        return [asdict(e) for e in list(self._history)[-limit:]][::-1]


_event_bus = AsyncEventBus()


def get_event_bus() -> AsyncEventBus:
    """Return global AsyncEventBus singleton."""
    return _event_bus
