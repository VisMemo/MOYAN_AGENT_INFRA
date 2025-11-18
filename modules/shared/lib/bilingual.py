from __future__ import annotations

"""
Lightweight bilingual duplication for a small set of domain terms.

Goal: Improve cross-language recall without external services.
Approach: map frequent terms between English<->Chinese and synthesize
an alternate string when obvious mappings are present.

Note: This is heuristic and domain-limited by design. For broader
coverage, plug in a real translator via ctx or provider.
"""

from typing import List, Tuple


EN2ZH: Tuple[Tuple[str, str], ...] = (
    ("living room", "客厅"),
    ("remote control", "遥控器"),
    ("remote", "遥控器"),
    ("television", "电视"),
    ("tv", "电视"),
    ("couch", "沙发"),
    ("sofa", "沙发"),
    ("kitchen", "厨房"),
    ("bathroom", "浴室"),
    ("office", "办公室"),
    ("person", "人物"),
)

ZH2EN: Tuple[Tuple[str, str], ...] = tuple((b, a) for a, b in EN2ZH)


def bilingual_variants(text: str) -> List[str]:
    s = (text or "").strip()
    if not s:
        return []
    low = s.lower()
    out: List[str] = []
    # English → Chinese
    for a, b in EN2ZH:
        if a in low:
            out.append(s.replace(a, b))
    # Chinese → English
    for a, b in ZH2EN:
        if a in s:
            out.append(s.replace(a, b))
    # Dedup preserving order
    seen = set()
    uniq: List[str] = []
    for t in out:
        if t not in seen:
            uniq.append(t)
            seen.add(t)
    return uniq

