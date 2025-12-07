from __future__ import annotations

"""
MoyanMemoryQAAdapter (v2)
-------------------------

System-level QA adapter that wraps the MOYAN memory service with:

1. A Planner LLM that analyzes the question and outputs a JSON plan with API calls
2. Execution of the plan using MOYAN's high-level APIs:
   - /search (basic semantic search)
   - /timeline_summary (time-aware search)
   - /entity_event_anchor (entity+action search)
   - /speech_search (keyword-based search)
3. A QA LLM that synthesizes the final answer from retrieved evidence

Key Design Decisions:
- The original query text is ALWAYS used for search (no LLM rewriting)
- Planner only decides WHICH API to use and extracts entities/time hints
- sample_id filtering is enforced to avoid cross-conversation interference
"""

import json
import os
import time
from dataclasses import dataclass
from typing import Any, Dict, List, Optional, Protocol, Sequence, Tuple

# Disable proxies for local connections
for key in ['http_proxy', 'https_proxy', 'HTTP_PROXY', 'HTTPS_PROXY', 'all_proxy', 'ALL_PROXY']:
    os.environ.pop(key, None)

import requests

from .base import BenchmarkAdapter, Query
from .moyan_adapter import MoyanAdapter


class LLMClient(Protocol):
    """Minimal LLM client abstraction."""
    def generate(self, system_prompt: str, user_prompt: str) -> str: ...


@dataclass
class DummyLLMClient:
    """Deterministic LLM client for tests / offline runs."""
    mode: str = "planner"

    def generate(self, system_prompt: str, user_prompt: str) -> str:
        if self.mode == "planner":
            return json.dumps({
                "api": "search",
                "reasoning": "Using basic search as fallback",
                "entities": [],
                "time_hint": None,
            })
        return "Based on the provided evidence, I cannot provide a precise answer in dummy mode."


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


def _build_llm_client(options: Dict[str, Any], key: str, default_mode: str) -> LLMClient:
    """Build LLM client from configuration."""
    cfg = options.get(key) or {}
    backend = cfg.get("backend")
    if not backend:
        return DummyLLMClient(mode=default_mode)
    if backend == "dashscope":
         # 如果未在配置中显式提供 api_key，则尝试从环境变量读取
        api_key = cfg.get("api_key") or os.environ.get("DASHSCOPE_API_KEY", "")
        return DashScopeLLMClient(
            api_key=api_key,
            model=cfg.get("model", "qwen-turbo"),
            temperature=cfg.get("temperature", 0.0),
            max_tokens=cfg.get("max_tokens", 1024),
        )
    return DummyLLMClient(mode=default_mode)


# Planner system prompt - guides LLM to select appropriate API
PLANNER_SYSTEM_PROMPT = """You are a query analyzer for a temporal memory system. Your job is to analyze the question and decide which API to use.

Available APIs:
1. **search** - Basic semantic search. Best for simple factual questions.
2. **timeline_summary** - Time-aware search with temporal context. Best for questions about WHEN something happened.
3. **entity_event_anchor** - Search by entity and action. Best for questions about WHAT a person did.
4. **speech_search** - Keyword-based search. Best for finding specific phrases or utterances.

Your output MUST be a JSON object with these fields:
{
    "api": "search" | "timeline_summary" | "entity_event_anchor" | "speech_search",
    "reasoning": "Brief explanation of why this API is best",
    "entities": ["list", "of", "entities"],  // People, places, objects mentioned
    "time_hint": "any temporal expression" | null,  // e.g., "December 2023", "last week"
    "action": "action verb" | null  // For entity_event_anchor, e.g., "donate", "visit"
}

Guidelines by task type:
- L1 (basic facts): Usually "search" is sufficient
- L2 (temporal): Use "timeline_summary" for WHEN questions
- L3 (multi-hop): Use "entity_event_anchor" to find entity-action pairs
- L4/L5 (complex): May need "entity_event_anchor" or "speech_search"

IMPORTANT: 
- Do NOT rewrite the query. The original question will be used as-is.
- Focus on extracting entities and time hints to help narrow down results.
- Output ONLY the JSON object, no extra text."""


# QA system prompt
QA_SYSTEM_PROMPT = """You are a QA assistant for a temporal memory system. 
Your task is to answer the question based ONLY on the provided evidence.

Rules:
1. If the evidence contains the answer, provide it concisely.
2. If the evidence is insufficient, explicitly say "Based on the available evidence, I cannot determine..."
3. Do NOT make up information not in the evidence.
4. Be specific - cite timestamps or entry IDs when relevant."""


class MoyanMemoryQAAdapter:
    """System-level QA adapter for MOYAN memory with high-level API support."""

    name = "moyan_memory_qa"

    def __init__(
        self,
        inner_adapter: Optional[MoyanAdapter] = None,
        *,
        base_url: Optional[str] = None,
        api_key: Optional[str] = None,
        tenant_id: Optional[str] = None,
        timeout: float = 30.0,
        planner_client: Optional[LLMClient] = None,
        qa_client: Optional[LLMClient] = None,
        max_rounds: int = 2,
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
        self._planner = planner_client or DummyLLMClient(mode="planner")
        self._qa = qa_client or DummyLLMClient(mode="qa")
        self._max_rounds = max(1, max_rounds)

    def _headers(self) -> Dict[str, str]:
        headers = {"Content-Type": "application/json"}
        if self._tenant_id:
            headers["X-Tenant-ID"] = self._tenant_id
        return headers

    def ingest_events(self, events: List[Dict[str, Any]]) -> None:
        self._inner.ingest_events(events)

    def retrieve_raw(self, query: Query) -> Dict[str, Any]:
        return self._inner.retrieve_raw(query)

    def answer(self, query: Query) -> Dict[str, Any]:
        """Main entry point: Plan -> Execute -> QA"""
        # 1. Analyze query and decide API
        plan = self._analyze_query(query)
        
        # 2. Execute the selected API
        evidence_items, executed_calls = self._execute_api(query, plan)
        
        # 3. Generate answer using QA LLM
        answer_text = self._generate_answer(query, evidence_items)
        
        return {
            "query_id": query.query_id,
            "answer": answer_text,
            "evidence": [e.get("event_id") for e in evidence_items if e.get("event_id")],
            "adapter": self.name,
            "debug": {
                "plan": plan,
                "executed_calls": executed_calls,
                "evidence_count": len(evidence_items),
            },
        }

    def _analyze_query(self, query: Query) -> Dict[str, Any]:
        """Use Planner LLM to analyze query and decide API."""
        user_prompt = f"Task type: {query.task}\nQuestion: {query.text}"
        
        try:
            raw = self._planner.generate(PLANNER_SYSTEM_PROMPT, user_prompt)
            # Extract JSON from response
            json_start = raw.find("{")
            json_end = raw.rfind("}") + 1
            if json_start >= 0 and json_end > json_start:
                plan = json.loads(raw[json_start:json_end])
                if "api" in plan:
                    return plan
        except Exception as e:
            pass
        
        # Fallback: basic search
        return {
            "api": "search",
            "reasoning": "Fallback to basic search",
            "entities": [],
            "time_hint": None,
        }

    def _execute_api(self, query: Query, plan: Dict[str, Any]) -> Tuple[List[Dict[str, Any]], List[Dict[str, Any]]]:
        """Execute the selected API and return evidence items.

        策略调整：
        - 始终以 /search 作为基础检索（search_base），保证召回覆盖；
        - Planner 选择的 API 在此基础上追加补充证据（timeline/entity_anchor/speech），而不是单独依赖；
        - 最终对 event_id 去重，并保留前 topk 条作为 evidence。
        """
        api = plan.get("api", "search")
        entities = plan.get("entities", [])
        time_hint = plan.get("time_hint")
        action = plan.get("action")
        
        executed = []
        evidence = []
        
        # Extract sample_id from query_id for filtering (e.g., conv-47_q152 -> conv-47)
        sample_id = None
        if query.query_id and "_" in query.query_id:
            sample_id = query.query_id.rsplit("_", 1)[0]
        
        # IMPORTANT: Always use original query text, not LLM-rewritten version
        original_query = query.text
        topk = query.top_k or 10

        # 1) 基础检索：始终调用 /search，作为所有路径的共同起点
        base_results = self._call_search(original_query, topk, sample_id)
        executed.append({"api": "search_base", "query": original_query, "topk": topk})
        evidence.extend(base_results)
        seen = {e.get("event_id") for e in evidence if e.get("event_id")}

        # 2) 根据 Planner 选择追加高阶 API 结果
        if api == "timeline_summary":
            result = self._call_timeline_summary(original_query, topk, sample_id, time_hint)
            executed.append({"api": "timeline_summary", "query": original_query, "time_hint": time_hint})
            for item in result:
                eid = item.get("event_id")
                if eid and eid not in seen:
                    evidence.append(item)
                    seen.add(eid)

        elif api == "entity_event_anchor":
            entity = entities[0] if entities else self._extract_main_entity(original_query)
            result = self._call_entity_anchor(entity, action, time_hint, topk, sample_id)
            executed.append({"api": "entity_event_anchor", "entity": entity, "action": action})
            for item in result:
                eid = item.get("event_id")
                if eid and eid not in seen:
                    evidence.append(item)
                    seen.add(eid)

        elif api == "speech_search":
            keywords = self._extract_keywords(original_query)
            result = self._call_speech_search(keywords, topk, sample_id)
            executed.append({"api": "speech_search", "keywords": keywords})
            for item in result:
                eid = item.get("event_id")
                if eid and eid not in seen:
                    evidence.append(item)
                    seen.add(eid)

        # 3) 仅 search 的情况，base_results 已经覆盖
        # 最终裁剪到 topk
        return evidence[:topk], executed

    def _call_search(self, query: str, topk: int, sample_id: Optional[str] = None) -> List[Dict[str, Any]]:
        """Call /search API."""
        payload = {
            "query": query,
            "topk": topk,
            "expand_graph": True,
        }
        
        # 使用 user_id 做对话隔离过滤 (格式: locomo_user_conv-26)
        # user_match: "all" 强制必须匹配，而不是 OR 加分
        if sample_id:
            user_id = f"locomo_user_{sample_id}"
            payload["filters"] = {"user_id": [user_id], "user_match": "all"}
        
        try:
            resp = requests.post(
                f"{self._base_url}/search",
                headers=self._headers(),
                data=json.dumps(payload, ensure_ascii=False).encode("utf-8"),
                timeout=self._timeout,
            )
            resp.raise_for_status()
            data = resp.json()
            return self._extract_hits(data.get("hits", []))
        except Exception as e:
            return []

    def _call_timeline_summary(
        self, 
        query: str, 
        topk: int, 
        sample_id: Optional[str] = None,
        time_hint: Optional[str] = None,
    ) -> List[Dict[str, Any]]:
        """Call /timeline_summary API."""
        payload = {
            "query": query,
            "topk_search": topk * 2,  # Get more for timeline
            "topk_per_segment": 3,
            "max_segments": 20,
            "include_semantic": True,
        }
        
        if sample_id:
            user_id = f"locomo_user_{sample_id}"
            payload["filters"] = {"user_id": [user_id], "user_match": "all"}
        
        try:
            resp = requests.post(
                f"{self._base_url}/timeline_summary",
                headers=self._headers(),
                data=json.dumps(payload, ensure_ascii=False).encode("utf-8"),
                timeout=self._timeout,
            )
            resp.raise_for_status()
            data = resp.json()
            
            # Extract events from timeline
            evidence = []
            for event in data.get("events", []):
                for anchor in event.get("anchors", []):
                    evidence.append({
                        "event_id": anchor.get("entry_id"),
                        "text": event.get("description", ""),
                        "score": anchor.get("score", 0),
                        "timestamp": None,
                    })
            return evidence
        except Exception as e:
            return []

    def _call_entity_anchor(
        self,
        entity: str,
        action: Optional[str],
        time_hint: Optional[str],
        topk: int,
        sample_id: Optional[str] = None,
    ) -> List[Dict[str, Any]]:
        """Call /entity_event_anchor API."""
        payload = {
            "entity": entity,
            "action": action,
            "time_hint": time_hint,
            "topk": topk,
        }
        
        if sample_id:
            user_id = f"locomo_user_{sample_id}"
            payload["filters"] = {"user_id": [user_id], "user_match": "all"}
        
        try:
            resp = requests.post(
                f"{self._base_url}/entity_event_anchor",
                headers=self._headers(),
                data=json.dumps(payload, ensure_ascii=False).encode("utf-8"),
                timeout=self._timeout,
            )
            resp.raise_for_status()
            data = resp.json()
            
            evidence = []
            for triple in data.get("triples", []):
                for ev in triple.get("evidence", []):
                    evidence.append({
                        "event_id": ev.get("entry_id"),
                        "text": "",
                        "score": ev.get("score", 0),
                        "timestamp": triple.get("time_range", [None, None])[0],
                    })
            return evidence
        except Exception as e:
            return []

    def _call_speech_search(
        self,
        keywords: List[str],
        topk: int,
        sample_id: Optional[str] = None,
    ) -> List[Dict[str, Any]]:
        """Call /speech_search API."""
        payload = {
            "keywords": keywords,
            "topk": topk,
        }
        
        if sample_id:
            user_id = f"locomo_user_{sample_id}"
            payload["filters"] = {"user_id": [user_id], "user_match": "all"}
        
        try:
            resp = requests.post(
                f"{self._base_url}/speech_search",
                headers=self._headers(),
                data=json.dumps(payload, ensure_ascii=False).encode("utf-8"),
                timeout=self._timeout,
            )
            resp.raise_for_status()
            data = resp.json()
            
            evidence = []
            for utt in data.get("utterances", []):
                evidence.append({
                    "event_id": utt.get("entry_id"),
                    "text": utt.get("text", ""),
                    "score": utt.get("score", 0),
                    "timestamp": utt.get("start"),
                })
            return evidence
        except Exception as e:
            return []

    def _extract_hits(self, hits: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
        """Extract evidence from search hits."""
        results = []
        for item in hits:
            entry = item.get("entry", {})
            metadata = entry.get("metadata", {})
            contents = entry.get("contents", [])
            event_id = metadata.get("event_id") or metadata.get("dia_id") or item.get("id")
            results.append({
                "event_id": event_id,
                "text": contents[0] if contents else "",
                "score": item.get("score"),
                "timestamp": metadata.get("timestamp"),
            })
        return results

    def _extract_main_entity(self, query: str) -> str:
        """Extract main entity from query (simple heuristic)."""
        # Look for proper nouns (capitalized words)
        words = query.split()
        for word in words:
            clean = word.strip("?.,!'\"")
            if clean and clean[0].isupper() and clean.lower() not in ["what", "when", "where", "who", "how", "which", "is", "was", "did", "does", "has", "have"]:
                return clean
        return query[:50]  # Fallback to first 50 chars

    def _extract_keywords(self, query: str) -> List[str]:
        """Extract keywords from query for speech search."""
        stopwords = {"what", "when", "where", "who", "how", "which", "is", "was", "did", "does", "has", "have", "the", "a", "an", "to", "of", "in", "for", "on", "with", "at", "by", "from", "that", "this", "it"}
        words = query.lower().replace("?", "").replace(".", "").split()
        return [w for w in words if w not in stopwords and len(w) > 2][:5]

    def _generate_answer(self, query: Query, evidence: List[Dict[str, Any]]) -> str:
        """Generate answer using QA LLM."""
        if not evidence:
            user_prompt = f"Question: {query.text}\n\nNo evidence was retrieved. Answer that there is insufficient information."
        else:
            lines = []
            for idx, e in enumerate(evidence[:15], 1):
                eid = e.get("event_id", f"e{idx}")
                ts = e.get("timestamp")
                text = (e.get("text") or "")[:400]
                if text:
                    lines.append(f"[{idx}] id={eid}, ts={ts}\n    {text}")
            ev_text = "\n".join(lines)
            user_prompt = f"""Question: {query.text}
Task type: {query.task}

Evidence from memory:
{ev_text}

Based on the evidence above, provide the best answer. If insufficient, say so explicitly."""

        try:
            return self._qa.generate(QA_SYSTEM_PROMPT, user_prompt).strip()
        except Exception:
            return "Unable to generate answer due to an error."


def build_adapter(options: Dict[str, Any]) -> BenchmarkAdapter:
    """Factory for use by benchmark.scripts.runner."""
    base_url = options.get("base_url")
    api_key = options.get("api_key")
    tenant_id = options.get("tenant_id")
    timeout = float(options.get("timeout", 30.0))

    planner_client = _build_llm_client(options, "planner", default_mode="planner")
    qa_client = _build_llm_client(options, "qa", default_mode="qa")

    inner = MoyanAdapter(
        base_url=base_url or "",
        api_key=api_key,
        tenant_id=tenant_id,
        timeout=timeout,
    )

    return MoyanMemoryQAAdapter(
        inner_adapter=inner,
        base_url=base_url,
        api_key=api_key,
        tenant_id=tenant_id,
        timeout=timeout,
        planner_client=planner_client,
        qa_client=qa_client,
        max_rounds=int(options.get("max_rounds", 2)),
    )
