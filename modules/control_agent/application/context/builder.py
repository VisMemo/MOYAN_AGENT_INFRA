from __future__ import annotations

"""Context builder (skeleton): retrieve + assemble + budget."""

from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional
import json
from collections import OrderedDict

from control_agent.ports.memory_port import MemoryPort
from control_agent.ports.memory_port import SearchFilters  # type: ignore[attr-defined]
from control_agent.application.context.sliding_window import SlidingWindow, WindowConfig
from control_agent.application.context.state_anchor import StateAnchorStore
from control_agent.application.prompt_pack import build_prefix_message
from control_agent.application.context.summarizer import build_state_snapshot
from control_agent.types.policy import ModePolicy, LLMProfile, PromptPack
from control_agent.observability.context_metrics import (
    get_metrics,
    RETRIEVAL_CARD_BYTES,
    TAIL_HISTORY_N_EFFECTIVE,
)


@dataclass
class ContextBuilder:
    max_tokens: int = 8000
    default_topk: int = 8
    window: SlidingWindow = field(default_factory=lambda: SlidingWindow(config=WindowConfig()))
    anchors: StateAnchorStore = field(default_factory=StateAnchorStore)
    epoch_n: int = 5
    _epoch_counters: Dict[str, int] = field(default_factory=dict)
    anchor_ttl_sec: int = 3600
    anchor_max_bytes: int = 2048
    include_textual_memory_hint: bool = False

    async def build(
        self,
        *,
        intent_text: str,
        user_id: List[str],
        memory_port: MemoryPort,
        memory_domain: Optional[str] = None,
        run_id: Optional[str] = None,
        history: Optional[List[Dict[str, Any]]] = None,
        topk: Optional[int] = None,
        policy: Optional[ModePolicy] = None,
        profile: Optional[LLMProfile] = None,
        prompts: Optional[PromptPack] = None,
        domain_plugin: Optional[Any] = None,
        agent_domain: Optional[str] = None,
    ) -> List[Dict[str, Any]]:
        """Build LLM context with three-key scoped memory and sliding window.

        Returns messages list suitable for LLMPort.chat().
        """
        filters = SearchFilters(
            user_id=user_id,
            memory_domain=memory_domain,
            run_id=run_id,
        )
        sr = await memory_port.search(
            intent_text,
            topk=topk or self.default_topk,
            filters=filters,
            expand_graph=True,
        )

        messages: List[Dict[str, Any]] = []
        # -1) Prefix assembly via PromptPack (deterministic)
        if prompts is not None and policy is not None:
            messages.append(build_prefix_message(prompts=prompts, policy=policy, agent_domain=agent_domain))
        # 0) 注入状态锚点（Prefix 冻结区的代理表现，以 system JSON 卡片形式注入；保持确定性）
        if agent_domain:
            anchor = self.anchors.get(agent_domain)
            if anchor is not None and not anchor.is_expired(self.anchor_ttl_sec):
                messages.append({"role": "system", "content": anchor.to_card(max_bytes=self.anchor_max_bytes)})
        # 基于检索结果构造记忆提示
        # 1) 为兼容既有测试，保留简短文本形式
        if sr.hints and self.include_textual_memory_hint:
            messages.append({"role": "system", "content": f"相关记忆: {sr.hints}"})
        # 2) 在策略允许检索时，注入确定性 JSON 单卡片（Tail-only）
        if policy is None or policy.enable_retrieval:
            card = OrderedDict(
                [
                    ("context_card", OrderedDict([
                        ("sources", ["memory.search"]),
                        ("time_range", "auto"),
                        ("confidence", 1.0 if bool(sr.hints) else 0.0),
                        ("highlights", [sr.hints] if sr.hints else []),
                    ])),
                ]
            )
            card_text = json.dumps(card, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
            messages.append({
                "role": "system",
                "content": card_text,
            })
            try:
                get_metrics().observe(RETRIEVAL_CARD_BYTES, len(card_text.encode("utf-8")))
            except Exception:
                pass

        # 领域插件 Tail-only 注入（强制忽略任何 prefix 片段）
        if domain_plugin is not None and hasattr(domain_plugin, "tail_injection"):
            try:
                inj = await domain_plugin.tail_injection(
                    {"user_id": user_id, "memory_domain": memory_domain, "run_id": run_id, "intent_text": intent_text},
                    {},
                )
                for m in inj or []:
                    if isinstance(m, dict) and m.get("meta", {}).get("segment") == "prefix":
                        continue
                    if isinstance(m, dict):
                        messages.append({"role": m.get("role", "system"), "content": str(m.get("content", ""))})
            except Exception:
                pass

        # 历史对话（应用滑窗占位）
        if history:
            # 根据策略裁剪最近 N 轮
            n = policy.tail_history_n if policy else 4
            trimmed = history[-n:]
            try:
                get_metrics().set_gauge(TAIL_HISTORY_N_EFFECTIVE, float(n))
            except Exception:
                pass
            messages.extend(await self.window.apply(trimmed))

        return messages

    # ---- Anchor Epoch Management ----
    def _should_update_anchor(self, domain: str, plan: Any, assessment: Any, policy: Optional[ModePolicy], force: bool) -> bool:
        if force:
            return True
        cnt = self._epoch_counters.get(domain, 0) + 1
        self._epoch_counters[domain] = cnt
        many_actions = hasattr(plan, "actions") and len(getattr(plan, "actions", [])) >= 3
        requires_conf = getattr(assessment, "requires_confirmation", False)
        return (cnt % max(1, self.epoch_n) == 0) or many_actions or requires_conf

    def maybe_update_anchor(self, *, agent_domain: str, plan: Any, assessment: Any, policy: Optional[ModePolicy], exec_results: Optional[list] = None, force: bool = False) -> None:
        if not agent_domain:
            return
        if not self._should_update_anchor(agent_domain, plan, assessment, policy, force):
            return
        # Snapshot: keep deterministic small set (no timestamps)
        actions = []
        for a in getattr(plan, "actions", [])[:5]:
            actions.append({"name": getattr(a, "name", ""), "target": getattr(a, "target", "")})
        prev = self.anchors.get(agent_domain)
        snapshot = build_state_snapshot(
            plan=plan,
            exec_results=exec_results,
            prev_snapshot=(prev.snapshot if prev else None),
            policy=policy,
            requires_confirmation=getattr(assessment, "requires_confirmation", False),
        )
        self.anchors.set(agent_domain, snapshot)
