from __future__ import annotations

import asyncio
from typing import AsyncIterator, Dict, Any, DefaultDict
from collections import defaultdict


class EventBus:
    def __init__(self) -> None:
        self._subs: DefaultDict[str, asyncio.Queue] = defaultdict(asyncio.Queue)

    async def publish(self, job_id: str, event: Dict[str, Any]) -> None:
        q = self._subs[job_id]
        await q.put(event)

    async def subscribe(self, job_id: str) -> AsyncIterator[Dict[str, Any]]:
        q = self._subs[job_id]
        while True:
            ev = await q.get()
            yield ev

