from __future__ import annotations

"""
Label normalization helpers for diagnostic-friendly recall.

Rules: map common synonyms/variants to a canonical English form to improve term matching.
This module is intentionally small and local — no network calls.
"""

from typing import Dict


_CANON: Dict[str, str] = {
    # English variants
    "sofa": "couch",
    "livingroom": "living room",
    "tv": "tv",
    "t.v.": "tv",
    "television": "tv",
    "remote control": "remote",
    # Chinese common
    "沙发": "couch",
    "客厅": "living room",
    "电视": "tv",
    "遥控器": "remote",
}


def normalize_label(label: str) -> str:
    s = (label or "").strip().lower()
    if not s:
        return label
    return _CANON.get(s, s)

