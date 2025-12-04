from __future__ import annotations

"""
MoyanMemoryQAAdapter
--------------------

System-level QA adapter that wraps a lower-level memory adapter (e.g. HTTP
MoyanAdapter or LocalAdapter) with:

- A lightweight "planner" LLM that maps natural language questions to a
  sequence of memory tool calls (search / timeline / graph).
- A QA LLM that reads the gathered evidence and produces a final answer.

This allows running LoCoMo / LongMemEval style benchmarks in a way that
matches how Mem0/Zep report end-to-end scores, while keeping the memory
infrastructure itself independent of any specific LLM.

Design goals:
- The adapter still conforms to BenchmarkAdapter (ingest_events /
  retrieve_raw / answer).
- Planner/QA LLMs are pluggable; for tests we can inject dummy clients.
- When no planner/QA config is provided, the adapter degrades to a simple
  "single-round search" behaviour so it can be used without external APIs.
"""

import json
import time
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional, Protocol, Sequence, Tuple

import requests

from .base import BenchmarkAdapter, Query
from .local_adapter import LocalAdapter
from .moyan_adapter import MoyanAdapter


class LLMClient(Protocol):
    """Minimal LLM client abstraction."""

    def generate(self, system_prompt: str, user_prompt: str) -> str:  # pragma: no cover - interface
        ...


@dataclass
class DummyLLMClient:
    """Deterministic LLM client for tests / offline runs.

    - Planner mode: returns a single-round search plan on the original query.
    - QA mode: returns the first evidence snippet or a fallback string.
    """

    mode: str = "planner"  # "planner" or "qa"

    def generate(self, system_prompt: str, user_prompt: str) -> str:
        if self.mode == "planner":
            # Return a trivial JSON plan: single search with the question itself.
            # The adapter will parse this and call the underlying adapter once.
            return json.dumps(
                {
                    "calls": [
                        {
                            "op": "search_basic",
                            "args": {
                                "query": self._extract_query_text(user_prompt),
                                "topk": 10,
                            },
                        }
                    ]
                }
            )
        # QA mode: very simple echo behaviour; the adapter will still package
        # this into an answer dict.
        return "Based on the provided evidence, I cannot provide a precise answer in dummy mode."

    @staticmethod
    def _extract_query_text(user_prompt: str) -> str:
        # Best-effort extraction: look for a line starting with "Question:".
        for line in user_prompt.splitlines():
            line = line.strip()
            if line.lower().startswith("question:"):
                return line.split(":", 1)[1].strip()
        return user_prompt.strip()


@dataclass
class HTTPPlannerClient:
    """Planner LLM client using an OpenAI-compatible HTTP endpoint.

    This is intentionally simple and does not depend on the `openai` Python
    package to keep the benchmark environment lean. It can talk to OpenAI,
    OpenRouter, or any compatible "/v1/chat/completions" endpoint.
    """

    api_base: str
    api_key: str
    model: str
    temperature: float = 0.0
    max_tokens: int = 1024

    def generate(self, system_prompt: str, user_prompt: str) -> str:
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
            f"{self.api_base.rstrip('/')}/chat/completions",
            headers=headers,
            data=json.dumps(payload, ensure_ascii=False).encode("utf-8"),
            timeout=60,
        )
        resp.raise_for_status()
        data = resp.json()
        # Assume first choice, simplest shape
        return data["choices"][0]["message"]["content"]


class HTTPQAClient(HTTPPlannerClient):
    """QA LLM client uses the same implementation as planner."""

    # No extra behaviour for now; kept separate for clarity / future tuning.
    pass


@dataclass
class GeminiLLMClient:
    """LLM client for Google Gemini API.

    Uses the Gemini REST API directly without requiring the google-generativeai
    package, keeping the benchmark environment lean.
    """

    api_key: str
    model: str = "gemini-2.5-flash-lite"
    temperature: float = 0.0
    max_tokens: int = 1024

    def generate(self, system_prompt: str, user_prompt: str) -> str:
        # Gemini uses a different API format than OpenAI
        # https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent
        url = f"https://generativelanguage.googleapis.com/v1beta/models/{self.model}:generateContent"
        headers = {
            "Content-Type": "application/json",
        }
        # Gemini uses contents array with parts, and systemInstruction for system prompt
        payload = {
            "contents": [
                {
                    "role": "user",
                    "parts": [{"text": user_prompt}],
                }
            ],
            "systemInstruction": {
                "parts": [{"text": system_prompt}]
            },
            "generationConfig": {
                "temperature": self.temperature,
                "maxOutputTokens": self.max_tokens,
            },
        }
        resp = requests.post(
            url,
            headers=headers,
            params={"key": self.api_key},
            data=json.dumps(payload, ensure_ascii=False).encode("utf-8"),
            timeout=60,
        )
        resp.raise_for_status()
        data = resp.json()
        # Gemini response structure: candidates[0].content.parts[0].text
        try:
            return data["candidates"][0]["content"]["parts"][0]["text"]
        except (KeyError, IndexError) as e:
            raise ValueError(f"Unexpected Gemini response format: {data}") from e


@dataclass
class DashScopeLLMClient:
    """LLM client for Alibaba DashScope (通义千问) API.

    Uses the OpenAI-compatible endpoint for simplicity and high concurrency.
    DashScope supports up to 100 QPS for qwen-turbo.
    """

    api_key: str
    model: str = "qwen-turbo"
    temperature: float = 0.0
    max_tokens: int = 1024

    def generate(self, system_prompt: str, user_prompt: str) -> str:
        # DashScope OpenAI-compatible endpoint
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
    cfg = options.get(key) or {}
    backend = cfg.get("backend")
    if not backend:
        # Fallback to dummy client when not configured.
        return DummyLLMClient(mode=default_mode)
    if backend == "openai-compatible":
        return HTTPPlannerClient(
            api_base=cfg.get("api_base", "https://api.openai.com/v1"),
            api_key=cfg.get("api_key", ""),
            model=cfg.get("model", "gpt-4o-mini"),
            temperature=cfg.get("temperature", 0.0),
            max_tokens=cfg.get("max_tokens", 1024),
        )
    if backend == "gemini":
        return GeminiLLMClient(
            api_key=cfg.get("api_key", ""),
            model=cfg.get("model", "gemini-2.5-flash-lite"),
            temperature=cfg.get("temperature", 0.0),
            max_tokens=cfg.get("max_tokens", 1024),
        )
    if backend == "dashscope":
        return DashScopeLLMClient(
            api_key=cfg.get("api_key", ""),
            model=cfg.get("model", "qwen-turbo"),
            temperature=cfg.get("temperature", 0.0),
            max_tokens=cfg.get("max_tokens", 1024),
        )
    # Unknown backend → dummy
    return DummyLLMClient(mode=default_mode)


class MoyanMemoryQAAdapter:
    """System-level QA adapter for MOYAN memory.

    This adapter supports multi-round retrieval driven by a planner LLM:

    - Round 1: planner reads the question and emits a JSON plan describing
      one or more memory tool calls (`search_basic`, `search_temporal`, etc.).
    - Adapter executes those calls via either:
        * a live HTTP memory service (MoyanAdapter), or
        * a local in-memory adapter (e.g. LocalAdapter) for tests.
    - Round 2 (optional): planner can refine its plan given initial evidence
      (not implemented yet; reserved via `max_rounds`).
    - QA LLM consumes question + structured evidence and produces the final
      answer text.
    """

    name = "moyan_memory_qa"

    def __init__(
        self,
        inner_adapter: Optional[BenchmarkAdapter] = None,
        *,
        base_url: Optional[str] = None,
        api_key: Optional[str] = None,
        tenant_id: Optional[str] = None,
        timeout: float = 15.0,
        planner_client: Optional[LLMClient] = None,
        qa_client: Optional[LLMClient] = None,
        max_rounds: int = 2,
    ) -> None:
        if inner_adapter is None and not base_url:
            raise ValueError("Either inner_adapter or base_url must be provided for MoyanMemoryQAAdapter")

        self._inner = inner_adapter or MoyanAdapter(
            base_url=base_url or "",
            api_key=api_key,
            tenant_id=tenant_id,
            timeout=timeout,
        )
        self._base_url = base_url
        self._tenant_id = tenant_id
        self._timeout = timeout

        self._planner = planner_client or DummyLLMClient(mode="planner")
        self._qa = qa_client or DummyLLMClient(mode="qa")
        self._max_rounds = max(1, max_rounds)

    # --- BenchmarkAdapter API -------------------------------------------------

    def ingest_events(self, events: List[Dict[str, Any]]) -> None:
        # Delegate to the underlying adapter (HTTP MoyanAdapter or LocalAdapter).
        self._inner.ingest_events(events)

    def retrieve_raw(self, query: Query) -> Dict[str, Any]:
        # For compatibility with existing runner / metrics, we return the
        # raw retrieval from the underlying adapter using the original query.
        return self._inner.retrieve_raw(query)

    def answer(self, query: Query) -> Dict[str, Any]:
        # 1) Plan memory tool calls using the planner LLM.
        plan = self._plan_calls(query)

        # 2) Execute the plan, collect evidence items as a flat list.
        executed_calls, evidence_items = self._execute_plan(plan, query)

        # 3) Let QA LLM synthesize an answer from question + evidence.
        answer_text = self._run_qa_llm(query, evidence_items)

        return {
            "query_id": query.query_id,
            "answer": answer_text,
            "evidence": [e.get("event_id") for e in evidence_items if e.get("event_id")],
            "adapter": self.name,
            "debug": {
                "plan": plan,
                "executed_calls": executed_calls,
            },
        }

    # --- Planning & execution helpers ----------------------------------------

    def _plan_calls(self, query: Query) -> Dict[str, Any]:
        """Use planner LLM to generate a JSON plan. On failure, fall back to a
        single `search_basic` call on the original question text.
        """
        system_prompt = (
            "You are a planner that chooses how to query a temporal memory system for QA.\n"
            "The memory already knows about time and graph structure; you do not need to pass explicit timestamps.\n"
            "\n"
            "Your job is to output a JSON object with a `calls` array. Each call has:\n"
            "  - `op`: one of:\n"
            "      * `search_basic`   — standard semantic search over the episodic memory.\n"
            "      * `search_temporal` — semantic search for time-related questions (same API, but used for L2 tasks).\n"
            "  - `args`: an object with fields required by that op, typically:\n"
            "      {\"query\": \"...\", \"topk\": 10}\n"
            "\n"
            "Guidelines by task type:\n"
            "- L1 (basic facts): usually a single `search_basic` is enough.\n"
            "- L2 (temporal/state): prefer one or two `search_temporal` calls, focusing on time expressions.\n"
            "- L3 (multi-hop/indirect): you may issue two `search_basic` calls with different phrasings to gather more evidence.\n"
            "- L4/L5: can be treated like L3 for now.\n"
            "\n"
            "You MUST ONLY output a single JSON object, no extra commentary."
        )
        user_prompt = f"Task: {query.task}\nQuestion: {query.text}\n"
        try:
            raw = self._planner.generate(system_prompt, user_prompt)
            json_start = raw.find("{")
            json_end = raw.rfind("}") + 1
            if json_start == -1 or json_end <= json_start:
                raise ValueError("planner output has no JSON object")
            plan = json.loads(raw[json_start:json_end])
            if not isinstance(plan, dict) or "calls" not in plan:
                raise ValueError("planner output missing `calls`")
            if not isinstance(plan["calls"], list) or not plan["calls"]:
                raise ValueError("planner `calls` is empty")
            return plan
        except Exception:
            # Fallback: single basic search using original question.
            return {
                "calls": [
                    {
                        "op": "search_basic",
                        "args": {
                            "query": query.text,
                            "topk": query.top_k or 10,
                        },
                    }
                ]
            }

    def _execute_plan(
        self,
        plan: Dict[str, Any],
        query: Query,
    ) -> Tuple[List[Dict[str, Any]], List[Dict[str, Any]]]:
        calls = plan.get("calls") or []
        executed: List[Dict[str, Any]] = []
        evidence_items: List[Dict[str, Any]] = []

        # Limit number of rounds/calls to avoid unbounded planner errors.
        max_calls = min(len(calls), self._max_rounds)

        for call in calls[:max_calls]:
            op = call.get("op")
            args = call.get("args") or {}
            if op == "search_basic":
                res = self._execute_search_basic(query, args)
                executed.append({"op": op, "args": args, "result_size": len(res)})
                evidence_items.extend(res)
            elif op == "search_temporal":
                res = self._execute_search_temporal(query, args)
                executed.append({"op": op, "args": args, "result_size": len(res)})
                evidence_items.extend(res)
            else:
                # Unknown op → skip but record.
                executed.append({"op": op or "UNKNOWN", "args": args, "result_size": 0})

        return executed, evidence_items

    def _execute_search_basic(self, query: Query, args: Dict[str, Any]) -> List[Dict[str, Any]]:
        text = str(args.get("query") or query.text)
        topk = int(args.get("topk") or query.top_k or 10)
        q = Query(
            query_id=f"{query.query_id}__search_basic",
            text=text,
            task=query.task,
            metadata=query.metadata,
            filters=query.filters,
            top_k=topk,
        )
        retrieval = self._inner.retrieve_raw(q)
        return self._extract_candidates(retrieval)

    def _execute_search_temporal(self, query: Query, args: Dict[str, Any]) -> List[Dict[str, Any]]:
        # For now this is the same as basic search but uses a potentially
        # different query text; in future we can map to `/timeline_summary` or
        # add time filters derived from args["time_hint"].
        return self._execute_search_basic(query, args)

    @staticmethod
    def _extract_candidates(retrieval: Dict[str, Any]) -> List[Dict[str, Any]]:
        candidates = retrieval.get("candidates") or []
        out: List[Dict[str, Any]] = []
        for item in candidates:
            if not isinstance(item, dict):
                continue
            out.append(
                {
                    "event_id": item.get("event_id"),
                    "text": item.get("text"),
                    "timestamp": item.get("timestamp"),
                    "score": item.get("score"),
                }
            )
        return out

    def _run_qa_llm(self, query: Query, evidence_items: Sequence[Dict[str, Any]]) -> str:
        if not evidence_items:
            # With no evidence, ask QA model to be conservative.
            user_prompt = (
                f"Question: {query.text}\n\n"
                "No evidence was retrieved from memory. "
                "Answer with a short sentence explaining that there is insufficient information."
            )
        else:
            # Build a compact evidence list for the QA model.
            lines = []
            for idx, e in enumerate(evidence_items[:20], start=1):
                eid = e.get("event_id") or f"e{idx}"
                ts = e.get("timestamp")
                text = (e.get("text") or "")[:512]
                lines.append(f"- [{idx}] id={eid}, ts={ts}, text={text}")
            ev_text = "\n".join(lines)
            user_prompt = (
                f"Question: {query.text}\n"
                f"Task type: {query.task}\n\n"
                "Evidence from memory (ordered by relevance):\n"
                f"{ev_text}\n\n"
                "Based only on the evidence above, provide the best possible answer in one or two sentences. "
                "If the evidence is insufficient, explicitly say that you cannot answer."
            )

        system_prompt = (
            "You are a QA assistant sitting on top of a temporal memory system. "
            "You MUST base your answer only on the provided evidence."
        )

        try:
            return self._qa.generate(system_prompt, user_prompt).strip()
        except Exception:
            # Last-resort fallback to avoid breaking the benchmark pipeline.
            if evidence_items:
                return (evidence_items[0].get("text") or "").strip()
            return ""


def build_adapter(options: Dict[str, Any]) -> BenchmarkAdapter:
    """Factory for use by benchmark.scripts.runner.

    Example options (HTTP mode):
    {
        "base_url": "http://localhost:8000",
        "api_key": "...",
        "tenant_id": "locomo_bench",
        "timeout": 30.0,
        "planner": {
            "backend": "openai-compatible",
            "api_base": "https://api.openai.com/v1",
            "api_key": "...",
            "model": "gpt-4o-mini"
        },
        "qa": {
            "backend": "openai-compatible",
            "api_base": "https://api.openai.com/v1",
            "api_key": "...",
            "model": "gpt-4o-mini"
        }
    }
    """
    base_url = options.get("base_url")
    api_key = options.get("api_key")
    tenant_id = options.get("tenant_id")
    timeout = float(options.get("timeout", 15.0))

    planner_client = _build_llm_client(options, "planner", default_mode="planner")
    qa_client = _build_llm_client(options, "qa", default_mode="qa")

    # HTTP-backed inner adapter by default; tests may construct the class
    # directly with a LocalAdapter instead.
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
