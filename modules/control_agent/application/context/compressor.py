from __future__ import annotations

"""Auto compressor (skeleton)."""

from dataclasses import dataclass
from typing import Any, Dict, List


@dataclass
class AutoCompressor:
    budget_ratio: float = 0.8

    async def compact(self, messages: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
        return messages

