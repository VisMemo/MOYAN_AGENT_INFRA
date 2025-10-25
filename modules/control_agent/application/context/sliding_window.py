from __future__ import annotations

"""Multimodal sliding window (skeleton)."""

from dataclasses import dataclass
from enum import Enum
from typing import Any, Dict, List, Tuple
from control_agent.observability.context_metrics import (
    get_metrics,
    CONTEXT_COMPACTIONS_TOTAL,
)


class ModalityType(str, Enum):
    TEXT = "text"
    IMAGE = "image"
    AUDIO = "audio"
    VIDEO = "video"
    TOOL_RESULT = "tool_result"


@dataclass
class WindowConfig:
    # multimodal caps
    max_images: int = 3
    max_audio: int = 1
    # text budgeting (roughly chars ~ tokens)
    max_text_chars: int = 2000
    # optional token-based budgeting (opt-in)
    budget_mode: str = "chars"  # 'chars' | 'tokens'
    max_tokens_budget: int = 0  # used when budget_mode == 'tokens'
    token_chars_per_token: int = 4  # rough estimate
    # keep last K messages unmodified
    preserve_last_k_full: int = 2
    # minimal chars for compressed snippet (first+last)
    min_compress_chars: int = 80
    # allow inserting a system notice when truncation occurs
    add_truncation_notice: bool = True


@dataclass
class SlidingWindow:
    config: WindowConfig

    async def apply(self, messages: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
        """Apply a budget-aware sliding window on tail history.

        Rules:
        - Preserve the last K messages fully (config.preserve_last_k_full)
        - Enforce max_text_chars for the rest by compressing or dropping oldest
        - Cap multimodal attachments (images/audio) per message
        - Keep order stable (oldest → newest); optionally add a system notice if truncated
        """
        if not messages:
            return messages

        cfg = self.config

        # Helper to cap multimodal attachments
        def _cap_modalities(m: Dict[str, Any]) -> Dict[str, Any]:
            capped = dict(m)
            if isinstance(capped.get("images"), list) and cfg.max_images >= 0:
                capped["images"] = capped["images"][: cfg.max_images]
            if isinstance(capped.get("audio"), list) and cfg.max_audio >= 0:
                capped["audio"] = capped["audio"][: cfg.max_audio]
            return capped

        # Helper to compress a long text content deterministically
        def _compress_text(s: str, target: int) -> Tuple[str, int]:
            if target <= 0:
                return "", len(s)
            if len(s) <= target:
                return s, 0
            # iterative fit to ensure final length <= target (including marker)
            head = max(16, target // 2)
            tail = max(16, target - head)
            while head > 8 and tail > 8:
                omitted = max(0, len(s) - (head + tail))
                candidate = f"{s[:head].strip()}\n\n[...省略{omitted}字...]\n\n{s[-tail:].strip()}"
                if len(candidate) <= target:
                    return candidate, omitted
                # shrink both ends proportionally
                head -= 2
                tail = max(8, tail - 2)
            # last resort: hard slice
            hard = (s[: max(0, target - 3)] + "...").strip()
            omitted = max(0, len(s) - len(hard))
            return hard, omitted

        n = len(messages)
        if n <= cfg.preserve_last_k_full:
            # only cap modalities, no budgeting needed
            return [_cap_modalities(m) for m in messages]

        # First pass: mark last K as preserved, process older ones under budget
        preserved = messages[-cfg.preserve_last_k_full :]
        older = messages[: n - cfg.preserve_last_k_full]

        # budget for older messages only
        if cfg.budget_mode == "tokens" and cfg.max_tokens_budget > 0:
            # convert to approx char budget
            budget = max(0, cfg.max_tokens_budget * max(1, int(cfg.token_chars_per_token)))
        else:
            budget = max(0, cfg.max_text_chars)
        used = 0
        out_older: List[Dict[str, Any]] = []
        truncated_count = 0

        for m in older:
            m2 = _cap_modalities(m)
            content = m2.get("content", "")
            if not isinstance(content, str):
                # non-text content does not count to text budget here
                out_older.append(m2)
                continue
            length = len(content)
            if used + length <= budget:
                out_older.append(m2)
                used += length
            else:
                # try compression if allowed by min_compress_chars
                remain = max(0, budget - used)
                if remain >= cfg.min_compress_chars:
                    new_text, omitted = _compress_text(content, remain)
                    m3 = dict(m2)
                    m3["content"] = new_text
                    out_older.append(m3)
                    used = budget  # budget exhausted
                    truncated_count += 1 if omitted > 0 else 0
                else:
                    # drop this and any following older messages
                    truncated_count += 1
                    break

        # Reassemble preserving order: (maybe notice) + out_older + preserved
        out: List[Dict[str, Any]] = []
        if cfg.add_truncation_notice and truncated_count > 0:
            out.append({
                "role": "system",
                "content": f"[history truncated: {truncated_count} older messages compressed/omitted]",
            })
        # Emit compaction metrics
        if truncated_count > 0:
            try:
                get_metrics().inc(CONTEXT_COMPACTIONS_TOTAL, truncated_count)
            except Exception:
                pass
        out.extend(out_older)
        out.extend([_cap_modalities(m) for m in preserved])
        return out
