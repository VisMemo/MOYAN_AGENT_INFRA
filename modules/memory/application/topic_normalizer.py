from __future__ import annotations

import re
from functools import lru_cache
from dataclasses import dataclass
from typing import List, Optional


_SPACE_RE = re.compile(r"\s+")
_SLASH_RE = re.compile(r"/+")
_TOKEN_RE = re.compile(r"[\s/._-]+")


@dataclass
class TopicNormalization:
    topic_id: Optional[str]
    topic_path: Optional[str]
    tags: Optional[List[str]]
    keywords: Optional[List[str]]


def _has_non_ascii(text: str) -> bool:
    return any(ord(ch) > 127 for ch in text)


def _normalize_ascii(text: str) -> str:
    cleaned = []
    for ch in text:
        if ch.isalnum() or ch in {" ", "/", "-", "_", "."}:
            cleaned.append(ch.lower())
        else:
            cleaned.append(" ")
    return _SPACE_RE.sub(" ", "".join(cleaned)).strip()


@lru_cache(maxsize=1024)
def _normalize_topic_text_cached(raw: str) -> TopicNormalization:
    if _has_non_ascii(raw):
        base = _SPACE_RE.sub(" ", raw).strip()
        topic_path = _SLASH_RE.sub("/", base.replace(" ", "/")).strip("/")
        tokens = [t for t in _TOKEN_RE.split(base) if t]
    else:
        base = _normalize_ascii(raw)
        topic_path = _SLASH_RE.sub("/", base.replace(" ", "/")).strip("/")
        tokens = [t for t in _TOKEN_RE.split(base) if t]

    if not topic_path:
        return TopicNormalization(None, None, None, None)

    uniq: List[str] = []
    seen = set()
    for tok in tokens:
        if tok in seen:
            continue
        seen.add(tok)
        uniq.append(tok)
        if len(uniq) >= 8:
            break

    return TopicNormalization(
        topic_id=topic_path,
        topic_path=topic_path,
        tags=uniq or None,
        keywords=uniq or None,
    )


def normalize_topic_text(topic_text: Optional[str]) -> TopicNormalization:
    raw = (topic_text or "").strip()
    if not raw:
        return TopicNormalization(None, None, None, None)
    cached = _normalize_topic_text_cached(raw)
    if cached.tags is None and cached.keywords is None:
        return cached
    return TopicNormalization(
        topic_id=cached.topic_id,
        topic_path=cached.topic_path,
        tags=list(cached.tags) if cached.tags else None,
        keywords=list(cached.keywords) if cached.keywords else None,
    )
