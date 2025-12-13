"""
MoyanMemoryQAAdapter (No Planner / 3-Way Search)
------------------------------------------------

简化版 Adapter，用于在 **不使用 Planner LLM / 高阶 API** 的前提下评测：
- 固定 3 路检索：Fact Search（semantic）+ Trace References（回溯 Event）+ Event Search（episodic）
- 自带 QA / Rerank / evidence 格式与 debug 结构，与旧版评估口径保持一致，但实现完全独立

配套脚本：benchmark/scripts/step5_run_benchmark.py
"""

from __future__ import annotations

import json
import os
import time
from dataclasses import dataclass, replace
from typing import Any, Dict, List, Optional, Protocol, Tuple

import requests

from .base import BenchmarkAdapter, Query
from .moyan_adapter import MoyanAdapter
from .rerank_types import RetrievalCandidate, RerankConfig, EvidenceType
from .rerank_service import RerankService, NoopRerankService, create_rerank_service


class LLMClient(Protocol):
    """Minimal LLM client abstraction."""

    def generate(self, system_prompt: str, user_prompt: str) -> str: ...


@dataclass
class DummyLLMClient:
    """Deterministic LLM client for tests / offline runs."""

    mode: str = "qa"

    def generate(self, system_prompt: str, user_prompt: str) -> str:
        if self.mode == "qa":
            return "Unable to answer in dummy mode."
        return "{}"


@dataclass
class DashScopeLLMClient:
    """LLM client for Alibaba DashScope (通义千问) API."""

    api_key: str
    model: str = "qwen-turbo"
    temperature: float = 0.0
    max_tokens: int = 1024

    def generate(self, system_prompt: str, user_prompt: str) -> str:
        url = "https://dashscope.aliyuncs.com/compatible-mode/v1/chat/completions"
        headers = {
            "Authorization": f"Bearer {self.api_key}",
            "Content-Type": "application/json",
        }
        payload = {
            "model": self.model,
            "messages": [
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_prompt},
            ],
            "temperature": self.temperature,
            "max_tokens": self.max_tokens,
        }
        resp = requests.post(
            url,
            headers=headers,
            data=json.dumps(payload, ensure_ascii=False).encode("utf-8"),
            timeout=60,
        )
        resp.raise_for_status()
        data = resp.json()
        return data["choices"][0]["message"]["content"]


@dataclass
class OpenRouterLLMClient:
    """LLM client for OpenRouter API."""

    api_key: str
    model: str = "google/gemini-2.5-flash"
    temperature: float = 0.0
    max_tokens: int = 2048

    def generate(self, system_prompt: str, user_prompt: str) -> str:
        url = "https://openrouter.ai/api/v1/chat/completions"
        headers = {
            "Authorization": f"Bearer {self.api_key}",
            "Content-Type": "application/json",
        }
        payload = {
            "model": self.model,
            "messages": [
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_prompt},
            ],
            "temperature": self.temperature,
            "max_tokens": self.max_tokens,
        }
        resp = requests.post(
            url,
            headers=headers,
            data=json.dumps(payload, ensure_ascii=False).encode("utf-8"),
            timeout=90,
        )
        resp.raise_for_status()
        data = resp.json()
        return data["choices"][0]["message"]["content"]


def _build_llm_client(options: Dict[str, Any], key: str, default_mode: str) -> LLMClient:
    """Build LLM client from configuration (独立实现，不依赖 V1）。"""
    cfg = options.get(key) or {}
    backend = cfg.get("backend")
    if not backend:
        return DummyLLMClient(mode=default_mode)

    if backend == "dashscope":
        api_key = cfg.get("api_key") or os.environ.get("DASHSCOPE_API_KEY", "")
        return DashScopeLLMClient(
            api_key=api_key,
            model=cfg.get("model", "qwen-turbo"),
            temperature=cfg.get("temperature", 0.0),
            max_tokens=cfg.get("max_tokens", 1024),
        )

    if backend == "openrouter":
        api_key = cfg.get("api_key") or os.environ.get("OPENROUTER_API_KEY", "")
        return OpenRouterLLMClient(
            api_key=api_key,
            model=cfg.get("model", "google/gemini-2.5-flash"),
            temperature=cfg.get("temperature", 0.0),
            max_tokens=cfg.get("max_tokens", 2048),
        )

    return DummyLLMClient(mode=default_mode)


# QA system prompts（与 V1 口径兼容，V2 目前使用 GENERAL）
QA_SYSTEM_PROMPT_GENERAL = """You are a QA assistant for a temporal memory system.
Your task is to answer the question based on the provided evidence.

Rules:
1. If ANY evidence is related to the question, provide the best possible answer.
2. Combine information from multiple evidence entries when needed.
3. "Fact" entries contain summarized long-term memories - extract key information.
4. "Event" entries contain original dialogue - quote relevant details.
5. Only say "insufficient information" if NO evidence provides any relevant signal.
   For judgment/leaning questions, weak but clear directional signals should still yield a cautious leaning.
6. Be concise but complete - include names, dates, actions found in evidence.
7. Do NOT hallucinate details not present in the evidence.
8. Judgment / leaning questions policy:
   - If the question asks for a judgment, tendency, belief, preference, or likelihood
     (e.g., "would", "considered", "likely", "is X?", "does Y prefer...?", "how would you describe...",
     or Chinese equivalents like "是否/算不算/会不会/倾向于/你觉得"),
     then when evidence contains a clear directional signal (even if not a perfect proof),
     give a best-guess leaning such as "Likely yes/no" or "Probably X" and cite the specific evidence.
   - Treat indirect but consistent signals as valid evidence (e.g., repeated behaviors, long-term plans,
     expressed satisfaction/dissatisfaction, or sustained life choices). If such signals point in one direction,
     prefer a cautious leaning over refusing to answer.
   - If evidence is mixed or weak, state the leaning with uncertainty ("likely", "probably", "uncertain")
     and explain why.
   - Only use "insufficient information" when there is truly no relevant signal at all.
   - Never introduce new facts beyond what evidence supports."""


class MoyanMemoryQAAdapter(BenchmarkAdapter):
    """No-Planner 3-way search + QA adapter。"""

    name = "moyan_memory_qa_no_planner"

    # Tuned weights for 3-way fusion
    SOURCE_BOOST: Dict[str, float] = {
        "fact_search": 2.0,
        "reference_trace": 1.8,
        "event_search": 1.0,
    }

    def __init__(
        self,
        inner_adapter: Optional[MoyanAdapter] = None,
        *,
        base_url: Optional[str] = None,
        api_key: Optional[str] = None,
        tenant_id: Optional[str] = None,
        timeout: float = 30.0,
        qa_client: Optional[LLMClient] = None,
        rerank_config: Optional[RerankConfig] = None,
        rerank_service: Optional[RerankService] = None,
    ) -> None:
        if inner_adapter is None and not base_url:
            raise ValueError("Either inner_adapter or base_url must be provided")

        self._inner = inner_adapter or MoyanAdapter(
            base_url=base_url or "",
            api_key=api_key,
            tenant_id=tenant_id,
            timeout=timeout,
        )
        self._base_url = base_url or (inner_adapter._inner.base_url if inner_adapter else "")
        self._tenant_id = tenant_id
        self._timeout = timeout
        self._qa = qa_client or DummyLLMClient(mode="qa")

        self._rerank_config = rerank_config or RerankConfig.default()
        self._rerank_service = rerank_service or NoopRerankService(self._rerank_config)

    # -------------------------------------------------------------------------
    # 基础 HTTP / 代理接口
    # -------------------------------------------------------------------------

    def _headers(self) -> Dict[str, str]:
        headers = {"Content-Type": "application/json; charset=utf-8"}
        if self._tenant_id:
            headers["X-Tenant-ID"] = self._tenant_id
        return headers

    def ingest_events(self, events: List[Dict[str, Any]]) -> None:
        self._inner.ingest_events(events)

    def retrieve_raw(self, query: Query) -> Dict[str, Any]:
        return self._inner.retrieve_raw(query)

    # -------------------------------------------------------------------------
    # 主入口：固定 3 路检索 + Rerank + QA
    # -------------------------------------------------------------------------

    def answer(self, query: Query) -> Dict[str, Any]:
        """Execute fixed 3-way search -> optional rerank -> QA."""
        start_time = time.perf_counter()

        # 1. 固定 3 路检索
        search_start = time.perf_counter()
        evidence_items, executed_calls = self._execute_fixed_3way_search(query)
        retrieval_latency_ms = (time.perf_counter() - search_start) * 1000

        # 伪 plan（仅用于 debug 记录）
        plan = {
            "api": "search_3way",
            "features": {},
            "thought": "No planner, fixed 3-way search.",
            # 保持向后兼容：latency_ms 视为“检索耗时”
            "latency_ms": retrieval_latency_ms,
            "retrieval_latency_ms": retrieval_latency_ms,
        }

        # 2. Rerank（如启用）
        # 注意：这里不能修改共享的 self._rerank_config（Step5 可能并发调用），否则会产生竞态。
        if self._rerank_config.enabled and evidence_items:
            rerank_pool_size = int(getattr(self._rerank_config, "rerank_pool_size", 30) or 30)
            original_top_n = int(self._rerank_config.top_n or 20)
            pool_size = max(rerank_pool_size, original_top_n)

            candidates = self._convert_to_candidates(query.text, evidence_items[:pool_size])

            # 为本次调用创建独立配置与服务，避免线程间共享状态
            call_cfg = replace(self._rerank_config, top_n=pool_size)
            call_service = create_rerank_service(
                call_cfg,
                llm_client=self._qa if call_cfg.model == "llm" else None,
            )
            rerank_results = call_service.rerank(query.text, candidates)

            evidence_items = self._convert_from_rerank(rerank_results)[:original_top_n]

            executed_calls.append(
                {
                    "api": "rerank",
                    "before": len(candidates),
                    "after": len(evidence_items),
                }
            )

        # 3. QA 生成
        qa_start = time.perf_counter()
        answer_text = self._generate_answer(query, evidence_items)
        qa_latency_ms = (time.perf_counter() - qa_start) * 1000

        total_latency_ms = (time.perf_counter() - start_time) * 1000
        plan["qa_latency_ms"] = qa_latency_ms
        plan["total_latency_ms"] = total_latency_ms

        evidence_details = []
        for e in evidence_items:
            evidence_details.append(
                {
                    "event_id": e.get("event_id", ""),
                    "fact_id": e.get("fact_id"),
                    "fact_type": e.get("fact_type"),
                    "source": e.get("source"),
                    "text": (e.get("text") or "")[:200],
                    "score": e.get("score"),
                }
            )

        return {
            "query_id": query.query_id,
            "answer": answer_text,
            "evidence": [e.get("event_id") for e in evidence_items if e.get("event_id")],
            "evidence_details": evidence_details,
            "adapter": self.name,
            "debug": {
                "plan": plan,
                "executed_calls": executed_calls,
                "evidence_count": len(evidence_items),
            },
        }

    # -------------------------------------------------------------------------
    # 3 路检索实现
    # -------------------------------------------------------------------------

    def _execute_fixed_3way_search(
        self,
        query: Query,
    ) -> Tuple[List[Dict[str, Any]], List[Dict[str, Any]]]:
        """Fact Search + Trace References + Event Search."""
        query_text = query.text
        topk = query.top_k or 30
        sample_id = (query.metadata or {}).get("sample_id")

        executed_calls: List[Dict[str, Any]] = []

        # 1) Fact Search
        facts: List[Dict[str, Any]] = []
        fact_error: str | None = None
        try:
            payload: Dict[str, Any] = {
                "query": query_text,
                "topk": topk,
                "expand_graph": False,
                "filters": {
                    "memory_type": ["semantic"],
                    "memory_domain": "dialog",
                    "source": ["locomo_text_pipeline"],
                },
            }
            if sample_id:
                payload["filters"]["user_id"] = [f"locomo_user_{sample_id}"]
                payload["filters"]["user_match"] = "all"

            resp = requests.post(
                f"{self._base_url}/search",
                headers=self._headers(),
                data=json.dumps(payload, ensure_ascii=False).encode("utf-8"),
                timeout=self._timeout,
            )
            resp.raise_for_status()
            facts = self._extract_fact_hits_v2(resp.json().get("hits", []))
        except Exception as exc:
            facts = []
            fact_error = f"{type(exc).__name__}: {str(exc)[:160]}"
        executed_calls.append(
            {"api": "fact_search", "count": len(facts), **({"error": fact_error} if fact_error else {})}
        )

        # 2) Trace References
        refs: List[Dict[str, Any]] = []
        seen_refs: set[str] = set()
        for f in facts:
            for eid in f.get("event_ids", []):
                if eid and eid not in seen_refs:
                    refs.append(
                        {
                            "event_ids": [eid],
                            "event_id": eid,
                            "fact_id": f.get("fact_id", ""),
                            "fact_type": f.get("fact_type"),
                            "text": f.get("text", ""),
                            "score": f.get("score", 0) * 0.9,
                            "source": "reference_trace",
                        }
                    )
                    seen_refs.add(eid)
        executed_calls.append({"api": "trace_references", "count": len(refs)})

        # 3) Event Search
        events: List[Dict[str, Any]] = []
        event_error: str | None = None
        try:
            payload_ev: Dict[str, Any] = {
                "query": query_text,
                "topk": topk,
                "expand_graph": True,
                "filters": {
                    "memory_type": ["episodic"],
                    "memory_domain": "dialog",
                },
            }
            if sample_id:
                payload_ev["filters"]["user_id"] = [f"locomo_user_{sample_id}"]
                payload_ev["filters"]["user_match"] = "all"

            resp_ev = requests.post(
                f"{self._base_url}/search",
                headers=self._headers(),
                data=json.dumps(payload_ev, ensure_ascii=False).encode("utf-8"),
                timeout=self._timeout,
            )
            resp_ev.raise_for_status()
            events = self._extract_event_hits_v2(resp_ev.json().get("hits", []))
        except Exception as exc:
            events = []
            event_error = f"{type(exc).__name__}: {str(exc)[:160]}"
        executed_calls.append(
            {"api": "event_search", "count": len(events), **({"error": event_error} if event_error else {})}
        )

        # 4) 融合 + 加权 + 去重
        all_hits: List[Dict[str, Any]] = []
        for item in facts:
            item["_final_score"] = (item.get("score") or 0.0) * self.SOURCE_BOOST["fact_search"]
            all_hits.append(item)
        for item in refs:
            item["_final_score"] = (item.get("score") or 0.0) * self.SOURCE_BOOST["reference_trace"]
            all_hits.append(item)
        for item in events:
            item["_final_score"] = (item.get("score") or 0.0) * self.SOURCE_BOOST["event_search"]
            all_hits.append(item)

        all_hits.sort(key=lambda x: x.get("_final_score", 0.0), reverse=True)

        deduped: List[Dict[str, Any]] = []
        seen_ids: set[str] = set()
        for hit in all_hits:
            eid = hit.get("event_id")
            fid = hit.get("fact_id")
            key = f"event:{eid}" if eid else f"fact:{fid}"
            if key and key not in seen_ids:
                deduped.append(hit)
                seen_ids.add(key)

        return deduped[:topk], executed_calls

    # -------------------------------------------------------------------------
    # Rerank 适配
    # -------------------------------------------------------------------------

    def _convert_to_candidates(self, query: str, evidence_items: List[Dict[str, Any]]) -> List[RetrievalCandidate]:
        candidates: List[RetrievalCandidate] = []
        for e in evidence_items:
            candidates.append(
                RetrievalCandidate(
                    query_text=query,
                    evidence_text=e.get("text", ""),
                    evidence_type=EvidenceType.from_source(e.get("source", "")),
                    event_id=e.get("event_id", ""),
                    base_score=e.get("_final_score") or e.get("score") or 0.0,
                    fact_id=e.get("fact_id"),
                    timestamp=e.get("timestamp"),
                    importance=e.get("importance", "medium"),
                    metadata=e,
                )
            )
        return candidates

    def _convert_from_rerank(self, results: List[Any]) -> List[Dict[str, Any]]:
        evidence_items: List[Dict[str, Any]] = []
        for r in results:
            item = dict(r.candidate.metadata)
            item["_rerank_score"] = r.rerank_score
            item["_final_score"] = r.final_score
            item["_rank"] = r.rank
            evidence_items.append(item)
        return evidence_items

    # -------------------------------------------------------------------------
    # Hits 提取
    # -------------------------------------------------------------------------

    def _extract_fact_hits_v2(self, hits: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
        results: List[Dict[str, Any]] = []
        for hit in hits:
            entry = hit.get("entry", {})
            meta = entry.get("metadata", {})
            contents = entry.get("contents", [])

            turn_ids = meta.get("source_turn_ids", [])
            sample_id = meta.get("source_sample_id", "")
            event_ids: List[str] = []
            for tid in turn_ids:
                normalized = tid.replace(":", "_")
                if sample_id:
                    event_ids.append(f"{sample_id}_{normalized}")
                else:
                    event_ids.append(normalized)

            results.append(
                {
                    "fact_id": hit.get("id"),
                    "event_ids": event_ids,
                    "event_id": event_ids[0] if event_ids else None,
                    "text": contents[0] if contents else "",
                    "score": hit.get("score", 0.0),
                    "source": "fact_search",
                    "fact_type": meta.get("fact_type"),
                }
            )
        return results

    def _extract_event_hits_v2(self, hits: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
        results: List[Dict[str, Any]] = []
        for hit in hits:
            entry = hit.get("entry", {})
            meta = entry.get("metadata", {})
            contents = entry.get("contents", [])

            eid = meta.get("event_id") or meta.get("dia_id") or hit.get("id")
            results.append(
                {
                    "event_id": eid,
                    "event_ids": [eid] if eid else [],
                    "text": contents[0] if contents else "",
                    "score": hit.get("score", 0.0),
                    "source": "event_search",
                }
            )
        return results

    # -------------------------------------------------------------------------
    # QA 生成（V2：统一使用 GENERAL prompt）
    # -------------------------------------------------------------------------

    def _generate_answer(self, query: Query, evidence: List[Dict[str, Any]]) -> str:
        """Generate answer using QA LLM (V2: 不区分任务类型，一律 GENERAL prompt)。"""
        if not evidence:
            user_prompt = (
                f"Question: {query.text}\n\n"
                "No evidence was retrieved. Answer that there is insufficient information."
            )
        else:
            lines: List[str] = []
            for idx, e in enumerate(evidence[:15], 1):
                eid = e.get("event_id", f"e{idx}")
                ts = e.get("timestamp")
                text = (e.get("text") or "")[:400]
                source = e.get("source", "unknown")
                if source == "fact_search":
                    entry_type = "Fact"
                elif source == "reference_trace":
                    entry_type = "Reference"
                else:
                    entry_type = "Event"
                if text:
                    lines.append(f"[{idx}] ({entry_type}) id={eid}, ts={ts}\n    {text}")
            ev_text = "\n".join(lines)
            user_prompt = (
                f"Question: {query.text}\n"
                f"Task type: {query.task}\n\n"
                "Evidence from memory (Fact=summarized memory, Event=original dialogue):\n"
                f"{ev_text}\n\n"
                "Based on the evidence above, provide the best answer. Focus on facts and details mentioned."
            )

        system_prompt = QA_SYSTEM_PROMPT_GENERAL
        try:
            return self._qa.generate(system_prompt, user_prompt).strip()
        except Exception:
            return "Unable to generate answer due to an error."


def build_adapter(options: Dict[str, Any]) -> BenchmarkAdapter:
    """Factory for MoyanMemoryQAAdapter（No Planner / 3-Way Search）。"""
    base_url = options.get("base_url")
    api_key = options.get("api_key")
    tenant_id = options.get("tenant_id")
    timeout = float(options.get("timeout", 30.0))

    qa_client = _build_llm_client(options, "qa", default_mode="qa")

    inner = MoyanAdapter(
        base_url=base_url or "",
        api_key=api_key,
        tenant_id=tenant_id,
        timeout=timeout,
    )

    rerank_opts = options.get("rerank", {})
    rerank_config = RerankConfig(
        enabled=rerank_opts.get("enabled", False),
        model=rerank_opts.get("model", "noop"),
        top_n=rerank_opts.get("top_n", 20),
        weight_base=rerank_opts.get("weight_base", 0.4),
        weight_rerank=rerank_opts.get("weight_rerank", 0.5),
        weight_type=rerank_opts.get("weight_type", 0.1),
    )

    rerank_service = create_rerank_service(
        rerank_config,
        llm_client=qa_client if rerank_config.model == "llm" else None,
    )

    return MoyanMemoryQAAdapter(
        inner_adapter=inner,
        base_url=base_url,
        api_key=api_key,
        tenant_id=tenant_id,
        timeout=timeout,
        qa_client=qa_client,
        rerank_config=rerank_config,
        rerank_service=rerank_service,
    )
