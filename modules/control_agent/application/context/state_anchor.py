from __future__ import annotations

from dataclasses import dataclass, field
from typing import Dict, Any, Optional
from collections import OrderedDict
import json
import time


@dataclass
class StateAnchor:
    domain: str
    snapshot: Dict[str, Any]
    version: str = "1.0"
    created_at: float = field(default_factory=lambda: time.time())

    def is_expired(self, ttl_sec: int) -> bool:
        if ttl_sec <= 0:
            return True
        return (time.time() - self.created_at) > ttl_sec

    def _prune_snapshot(self, max_bytes: int) -> Dict[str, Any]:
        # Make a shallow copy and prune oversized fields deterministically
        snap = dict(self.snapshot)
        # Trim strings
        for k, v in list(snap.items()):
            if isinstance(v, str) and len(v) > 128:
                snap[k] = v[:128]
        # Trim arrays common fields
        if isinstance(snap.get("last_plan"), list):
            lp = snap["last_plan"]
            if len(lp) > 5:
                snap["last_plan"] = lp[:5]
        if isinstance(snap.get("last_results"), list):
            lr = snap["last_results"]
            if len(lr) > 5:
                snap["last_results"] = lr[:5]
        # First attempt
        text = self._to_json(snap)
        if len(text.encode("utf-8")) <= max_bytes:
            return snap
        # Aggressive prune: keep only counts + policy
        pruned = {
            "policy": snap.get("policy", {}),
            "counts": {
                "plan": len(snap.get("last_plan", []) or []),
                "results": len(snap.get("last_results", []) or []),
            },
        }
        return pruned

    def _to_json(self, snapshot_obj: Dict[str, Any]) -> str:
        card = OrderedDict([
            ("state_anchor", OrderedDict([
                ("domain", self.domain),
                ("version", self.version),
                ("snapshot", snapshot_obj),
            ]))
        ])
        return json.dumps(card, ensure_ascii=False, sort_keys=True, separators=(",", ":"))

    def to_card(self, *, max_bytes: Optional[int] = None) -> str:
        snap = self.snapshot
        if max_bytes is not None and max_bytes > 0:
            snap = self._prune_snapshot(max_bytes)
            text = self._to_json(snap)
            # If still too large, keep truncating by shrinking strings to 64
            if len(text.encode("utf-8")) > max_bytes:
                short = {}
                for k, v in snap.items():
                    if isinstance(v, str) and len(v) > 64:
                        short[k] = v[:64]
                    else:
                        short[k] = v
                text = self._to_json(short)
            return text
        return self._to_json(snap)


@dataclass
class StateAnchorStore:
    anchors: Dict[str, StateAnchor] = field(default_factory=dict)

    def set(self, domain: str, snapshot: Dict[str, Any], *, created_at: Optional[float] = None) -> None:
        anchor = StateAnchor(domain=domain, snapshot=snapshot)
        if created_at is not None:
            anchor.created_at = created_at
        self.anchors[domain] = anchor

    def get(self, domain: str) -> StateAnchor | None:
        return self.anchors.get(domain)
