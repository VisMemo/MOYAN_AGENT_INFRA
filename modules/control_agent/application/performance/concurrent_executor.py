from __future__ import annotations

"""Concurrent executor (skeleton)."""

from dataclasses import dataclass
from typing import Any, Awaitable, Callable, List
import asyncio


Work = Callable[[], Awaitable[Any]]


@dataclass
class ConcurrentExecutor:
    concurrency: int = 4

    async def run_all(self, works: List[Work]) -> List[Any]:
        return await asyncio.gather(*[w() for w in works], return_exceptions=True)

