"""In-process domain event bus.

Modules publish named events with explicit payload contracts instead of reading each
other's tables. Handlers run synchronously inside the publisher's DB transaction so
that, e.g., a timeline entry is committed atomically with the case that caused it.
"""
from collections import defaultdict
from collections.abc import Callable

_handlers: dict[str, list[Callable]] = defaultdict(list)


def subscribe(event_name: str):
    def register(fn: Callable):
        _handlers[event_name].append(fn)
        return fn
    return register


def publish(db, event_name: str, payload: dict) -> None:
    for handler in _handlers.get(event_name, []):
        handler(db, payload)
    for handler in _handlers.get("*", []):
        handler(db, {"event": event_name, **payload})
