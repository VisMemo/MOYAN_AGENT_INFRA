from __future__ import annotations

"""Async HTTP client (skeleton)."""

from typing import Any, Dict


class AsyncHTTPClient:
    async def get(self, url: str) -> Dict[str, Any]:
        return {"status": 200}

