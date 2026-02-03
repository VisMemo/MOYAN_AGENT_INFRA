from __future__ import annotations

import os
from dataclasses import dataclass
from typing import Dict, List, Optional, Tuple

from modules.memory.application.topic_normalizer import TopicNormalization, normalize_topic_text


@dataclass
class TopicRegistryEntry:
    topic_id: str
    topic_path: Optional[str]
    tags: List[str]


class TopicRegistry:
    def __init__(self, *, max_per_scope: int = 2000, min_similarity: float = 0.7) -> None:
        self._max_per_scope = max(100, int(max_per_scope))
        self._min_similarity = float(min_similarity)
        self._by_scope: Dict[Tuple[str, str], List[TopicRegistryEntry]] = {}

    def register(self, *, tenant_id: str, memory_domain: str, normalization: TopicNormalization) -> None:
        topic_id = (normalization.topic_id or "").strip()
        if not topic_id:
            return
        scope = (str(tenant_id), str(memory_domain))
        tags = [t for t in (normalization.tags or []) if t]
        entry = TopicRegistryEntry(topic_id=topic_id, topic_path=normalization.topic_path, tags=tags)
        bucket = self._by_scope.setdefault(scope, [])
        if any(e.topic_id == topic_id for e in bucket):
            return
        bucket.append(entry)
        if len(bucket) > self._max_per_scope:
            del bucket[: len(bucket) - self._max_per_scope]

    def match(self, *, tenant_id: str, memory_domain: str, topic_text: str) -> Optional[TopicNormalization]:
        normalized = normalize_topic_text(topic_text)
        if not normalized.topic_id:
            return None
        scope = (str(tenant_id), str(memory_domain))
        bucket = self._by_scope.get(scope) or []
        if not bucket:
            return None
        query_tags = set(normalized.tags or [])
        if not query_tags:
            return None
        best: Optional[TopicRegistryEntry] = None
        best_score = 0.0
        for entry in bucket:
            if not entry.tags:
                continue
            tags = set(entry.tags)
            inter = len(query_tags & tags)
            union = len(query_tags | tags) or 1
            score = inter / union
            if score > best_score:
                best_score = score
                best = entry
        if not best or best_score < self._min_similarity:
            return None
        return TopicNormalization(
            topic_id=best.topic_id,
            topic_path=best.topic_path or best.topic_id,
            tags=list(best.tags),
            keywords=list(best.tags),
        )


_REGISTRY: Optional[TopicRegistry] = None


def get_topic_registry() -> Optional[TopicRegistry]:
    enabled = str(os.getenv("MEMORY_TOPIC_REGISTRY_ENABLED", "")).strip().lower() in {"1", "true", "yes", "on"}
    if not enabled:
        return None
    global _REGISTRY
    if _REGISTRY is None:
        max_per_scope = int(os.getenv("MEMORY_TOPIC_REGISTRY_MAX", "2000"))
        min_similarity = float(os.getenv("MEMORY_TOPIC_REGISTRY_MIN_SIM", "0.7"))
        _REGISTRY = TopicRegistry(max_per_scope=max_per_scope, min_similarity=min_similarity)
    return _REGISTRY
