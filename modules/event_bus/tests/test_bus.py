from __future__ import annotations

from typing import List

from modules.event_bus import bus as event_bus


def test_subscribe_publish_and_clear() -> None:
    captured: List[dict] = []
    event = "memory_ready"

    event_bus.clear(event)
    event_bus.subscribe(event, lambda payload: captured.append(payload))

    event_bus.publish(event, {"k": 1})
    assert captured == [{"k": 1}]

    event_bus.clear(event)
    captured.clear()
    event_bus.publish(event, {"k": 2})
    assert captured == []  # no handler after clear


def test_handler_exception_is_swallowed_and_others_run() -> None:
    hits: List[int] = []
    event = "test.crash"

    def bad(_: dict) -> None:
        raise RuntimeError("boom")

    def good(_: dict) -> None:
        hits.append(1)

    event_bus.clear(event)
    event_bus.subscribe(event, bad)
    event_bus.subscribe(event, good)

    # publish should not raise and other handlers still run
    event_bus.publish(event, {})
    assert hits == [1]

