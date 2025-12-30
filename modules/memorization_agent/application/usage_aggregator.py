from __future__ import annotations

import asyncio
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone, date
import os
from typing import Optional, Sequence

from modules.memorization_agent.adapters.usage_event_store import UsageDailyRecord, UsageEventStore


def _parse_date(raw: Optional[str]) -> Optional[date]:
    if raw is None:
        return None
    txt = str(raw).strip()
    if not txt:
        return None
    try:
        return datetime.fromisoformat(txt).date()
    except Exception:
        return None


def _env_flag(name: str, default: bool = False) -> bool:
    raw = os.getenv(name)
    if raw is None:
        return default
    return raw.strip().lower() in {"1", "true", "yes", "on"}


@dataclass(frozen=True)
class UsageAggregatorConfig:
    enabled: bool = False
    interval_seconds: int = 86400
    days: Optional[int] = 1
    start_date: Optional[date] = None
    end_date: Optional[date] = None

    @classmethod
    def from_env(cls) -> "UsageAggregatorConfig":
        enabled = _env_flag("MEMA_USAGE_AGGREGATE_ENABLED", False)
        interval_raw = os.getenv("MEMA_USAGE_AGGREGATE_INTERVAL_SECONDS", "").strip()
        days_raw = os.getenv("MEMA_USAGE_AGGREGATE_DAYS", "").strip()
        interval = int(interval_raw) if interval_raw else 86400
        days = int(days_raw) if days_raw else 1
        start_date = _parse_date(os.getenv("MEMA_USAGE_AGGREGATE_START_DATE"))
        end_date = _parse_date(os.getenv("MEMA_USAGE_AGGREGATE_END_DATE"))
        return cls(
            enabled=enabled,
            interval_seconds=max(1, interval),
            days=days,
            start_date=start_date,
            end_date=end_date,
        )


class UsageAggregator:
    def __init__(self, store: UsageEventStore, config: UsageAggregatorConfig) -> None:
        self._store = store
        self._config = config

    def resolve_range(self, *, now: Optional[datetime] = None) -> tuple[Optional[date], Optional[date]]:
        now = now or datetime.now(timezone.utc)
        start = self._config.start_date
        end = self._config.end_date
        days = self._config.days
        if days is not None and days > 0:
            end = end or now.date()
            start = start or (end - timedelta(days=days - 1))
        return start, end

    def run_once(self, *, now: Optional[datetime] = None) -> Sequence[UsageDailyRecord]:
        start, end = self.resolve_range(now=now)
        return self._store.aggregate_daily(start_date=start, end_date=end)

    async def run_loop(self, stop_event: asyncio.Event) -> None:
        interval = max(1, int(self._config.interval_seconds))
        while True:
            try:
                self.run_once()
            except Exception:
                pass
            try:
                await asyncio.wait_for(stop_event.wait(), timeout=interval)
            except asyncio.TimeoutError:
                continue
            return


__all__ = [
    "UsageAggregator",
    "UsageAggregatorConfig",
]
