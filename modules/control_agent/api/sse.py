from __future__ import annotations

"""SSE publisher skeleton.

Provides a thin abstraction to emit structured events to clients. The concrete
transport will be implemented in Phase 2.
"""

from typing import Any, Dict, Optional


class SSEPublisher:
    """Publish server-sent events to subscribed clients (skeleton)."""

    def __init__(self) -> None:
        self._enabled = True

    async def publish(self, event_type: str, data: Dict[str, Any], *, channel: Optional[str] = None) -> None:
        """Publish an event. No-op in skeleton phase."""
        if not self._enabled:
            return
        # Intentionally no-op for Phase 1
        return

