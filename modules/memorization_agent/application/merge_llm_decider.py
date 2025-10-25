from __future__ import annotations

"""
LLM 合并决策注入接口：用于替换规则版相似度的合并建议产生逻辑。

接口
- MergeDecider.decide_batch(existing_entries, new_entries, routing_ctx) -> suggestions
  suggestions: [{new_id, action, target_id, score, reason}]

默认实现 LLMMergeDecider 仅提供占位（依赖 llm_adapter 时可启用），单测中建议注入 Fake 实现。
"""

from typing import Any, Dict, List, Protocol


class MergeDecider(Protocol):
    def decide_batch(self, existing_entries: List[Any], new_entries: List[Any], routing_ctx: Dict[str, Any] | None = None) -> List[Dict[str, Any]]:
        ...


class LLMMergeDecider:
    def __init__(self) -> None:
        try:
            from modules.memory.application.llm_adapter import build_llm_from_config  # type: ignore

            self._adapter = build_llm_from_config("multimodal")
        except Exception:
            self._adapter = None

    def decide_batch(self, existing_entries: List[Any], new_entries: List[Any], routing_ctx: Dict[str, Any] | None = None) -> List[Dict[str, Any]]:
        # 极简安全回退：无适配器则不给建议
        if self._adapter is None:
            return []
        # 压缩上下文，仅传输必要字段，避免隐私内容外泄
        def _min_e(e: Any) -> Dict[str, Any]:
            return {
                "id": getattr(e, "id", None),
                "kind": getattr(e, "kind", None),
                "modality": getattr(e, "modality", None),
                "text": (list(getattr(e, "contents", []) or []) or [None])[0],
                "metadata": getattr(e, "metadata", {}) or {},
            }

        payload = {
            "existing": [_min_e(e) for e in (existing_entries or [])],
            "new": [_min_e(e) for e in (new_entries or [])],
            "rules": "Return JSON {suggestions:[{new_id,action,target_id,score,reason}]} only; action in ['ADD','UPDATE','REINFORCE']",
        }
        try:
            msgs = [
                {"role": "system", "content": "You decide merge suggestions between existing and new memory entries."},
                {"role": "user", "content": str(payload)},
            ]
            raw = self._adapter.generate(msgs, response_format={"type": "json_object"})
            import json

            data = json.loads(raw) if isinstance(raw, str) else {}
            sugg = data.get("suggestions") if isinstance(data, dict) else []
            out: List[Dict[str, Any]] = []
            if isinstance(sugg, list):
                for s in sugg:
                    if not isinstance(s, dict):
                        continue
                    a = str(s.get("action", "")).upper()
                    if a not in ("ADD", "UPDATE", "REINFORCE"):
                        continue
                    out.append({
                        "new_id": s.get("new_id"),
                        "action": a,
                        "target_id": s.get("target_id"),
                        "score": float(s.get("score", 0.0)) if isinstance(s.get("score"), (int, float)) else 0.0,
                        "reason": s.get("reason") or "",
                    })
            return out
        except Exception:
            return []

