from __future__ import annotations

from typing import Any, Dict, Optional
import os
import json
import random
import time


import re


class SamplingLogger:
    def __init__(self, path: str, sample_rate: float = 0.1, max_bytes: int = 5_000_000, masking: dict | None = None) -> None:
        self.path = path
        self.sample_rate = float(sample_rate)
        self.max_bytes = int(max_bytes)
        self._last_rotate_check = 0.0
        self._masking = masking or {}

    def log(self, record: Dict[str, Any]) -> None:
        try:
            if self.sample_rate < 1.0 and random.random() > self.sample_rate:
                return
            os.makedirs(os.path.dirname(self.path) or ".", exist_ok=True)
            self._rotate_if_needed()
            with open(self.path, "a", encoding="utf-8") as f:
                masked = self._apply_masking(record)
                f.write(json.dumps(masked, ensure_ascii=False) + "\n")
        except Exception:
            pass

    def _rotate_if_needed(self) -> None:
        now = time.time()
        if (now - self._last_rotate_check) < 1.0:
            return
        self._last_rotate_check = now
        try:
            if os.path.exists(self.path) and os.path.getsize(self.path) > self.max_bytes:
                base = self.path
                ts = int(now)
                new_name = f"{base}.{ts}.gz"
                import gzip, shutil
                with open(base, "rb") as fin, gzip.open(new_name, "wb") as fout:
                    shutil.copyfileobj(fin, fout)
                open(base, "w").close()
        except Exception:
            pass

    # ---- masking helpers ----
    def _apply_masking(self, obj):
        try:
            return self._mask_value(obj)
        except Exception:
            return obj

    def _mask_value(self, v):
        # recursive mask for dict/list/str
        if isinstance(v, dict):
            return {k: self._mask_value(val) for k, val in v.items()}
        if isinstance(v, list):
            return [self._mask_value(x) for x in v]
        if isinstance(v, str):
            return self._mask_string(v)
        return v

    def _mask_string(self, s: str) -> str:
        out = s
        if bool(self._masking.get("mask_face_tags", True)):
            out = re.sub(r"<face_\d+>", "<face_***>", out, flags=re.IGNORECASE)
        if bool(self._masking.get("mask_voice_tags", True)):
            out = re.sub(r"<voice_\d+>", "<voice_***>", out, flags=re.IGNORECASE)
        if bool(self._masking.get("mask_text", False)):
            try:
                max_len = int(self._masking.get("max_len", 64))
            except Exception:
                max_len = 64
            if len(out) > max_len:
                out = out[:max_len] + "…"
        return out
