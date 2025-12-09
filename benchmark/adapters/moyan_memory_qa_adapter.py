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
from .rerank_types import RetrievalCandidate, RerankConfig, EvidenceType
from .rerank_service import RerankService, NoopRerankService, create_rerank_service


class LLMClient(Protocol):
    """Minimal LLM client abstraction."""
    def generate(self, system_prompt: str, user_prompt: str) -> str: ...


@dataclass
class DummyLLMClient:
    """Deterministic LLM client for tests / offline runs."""
    mode: str = "planner"

    def generate(self, system_prompt: str, user_prompt: str) -> str:
        if self.mode == "planner":
            # V6: 添加 features 字段，基于简单规则检测
            question = user_prompt.lower()
            return json.dumps({
                "api": "search",
                "reasoning": "Using basic search as fallback",
                "features": {
                    "temporal": "when" in question or "what time" in question or "before" in question or "after" in question,
                    "descriptive": "what book" in question or "what painting" in question or "describe" in question,
                    "negation": " not " in question or "didn't" in question or "never" in question,
                },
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
    if backend == "openrouter":
        api_key = cfg.get("api_key") or os.environ.get("OPENROUTER_API_KEY", "")
        return OpenRouterLLMClient(
            api_key=api_key,
            model=cfg.get("model", "google/gemini-2.5-flash"),
            temperature=cfg.get("temperature", 0.0),
            max_tokens=cfg.get("max_tokens", 2048),
        )
    return DummyLLMClient(mode=default_mode)


# Planner system prompt - guides LLM to analyze query and select retrieval strategy
PLANNER_SYSTEM_PROMPT = """You are a query analyzer for a temporal memory system. Analyze the question and output retrieval strategy.

## Step 1: Detect Question Features (IMPORTANT)
Analyze the question for these features:
- **temporal**: Does it ask WHEN/time/order/duration? (e.g., "when did", "what time", "before/after", "in 2022")
- **descriptive**: Does it ask about visual/physical details that might be in images? (e.g., "what book", "what painting", "describe", "what does X look like")
- **negation**: Does it contain negation or ask what did NOT happen? (e.g., "not", "didn't", "never", "which is false")
- **multi_hop**: Does it require connecting multiple pieces of information to answer? (e.g., "What do both X and Y...", "What have X and Y in common", "How many times", "together", "shared")

## Step 2: Select API
1. **timeline_summary** — For temporal questions (when, order, duration)
2. **entity_event_anchor** — For WHO/WHAT + action questions
3. **speech_search** — Only for exact quotes/keywords
4. **search** — Default if none of the above

## Output Format (JSON only):
{
  "api": "search" | "timeline_summary" | "entity_event_anchor" | "speech_search",
  "reasoning": "brief explanation",
  "features": {
    "temporal": true/false,      // WHEN/time related
    "descriptive": true/false,   // needs visual/detail info (books, paintings, appearances)
    "negation": true/false,      // contains NOT/negation logic
    "multi_hop": true/false      // needs to connect multiple evidence
  },
  "entities": ["names"],
  "time_hint": "time expression" | null,
  "action": "verb" | null
}

## Examples:
- "When did Melanie read the book?" → temporal=true, descriptive=false, multi_hop=false
- "What book did Melanie read?" → temporal=false, descriptive=true, multi_hop=false
- "What book did Melanie read in 2022?" → temporal=true, descriptive=true, multi_hop=false
- "What did Melanie NOT do on vacation?" → temporal=false, negation=true, multi_hop=false
- "What have both Caroline and Melanie painted?" → temporal=false, descriptive=true, multi_hop=true

Output ONLY the JSON object, nothing else."""


# QA system prompts (v6: Task-Aware + Multi-Hop)
# L2/L3 需要精确时间推理，使用更结构化的 prompt
QA_SYSTEM_PROMPT_TEMPORAL = """You are a QA assistant for a temporal memory system.
Your task is to answer WHEN something happened based on the provided evidence.

## TIME INFERENCE RULES (follow strictly)
1. If evidence says "X happened in 2022" and question asks about X, USE "2022"
2. If evidence mentions the same person doing the same action, USE the time info
3. Combine time clues from multiple evidence entries
4. Only say "insufficient information" if NO time-related evidence exists

Be precise with dates and time references. Include specific dates when available."""

# L1/L4/L5 需要更激进地利用所有 evidence
QA_SYSTEM_PROMPT_GENERAL = """You are a QA assistant for a temporal memory system.
Your task is to answer the question based on the provided evidence.

Rules:
1. If ANY evidence is related to the question, provide the best possible answer.
2. Combine information from multiple evidence entries when needed.
3. "Fact" entries contain summarized long-term memories - extract key information.
4. "Event" entries contain original dialogue - quote relevant details.
5. Only say "insufficient information" if NO evidence is even remotely related.
6. Be concise but complete - include names, dates, actions found in evidence.
7. Do NOT hallucinate details not present in the evidence."""

# Multi-Hop 问题专用 QA prompt：强调多证据聚合与计数
QA_SYSTEM_PROMPT_MULTI_HOP = """You are a QA assistant for a temporal memory system.
Your task is to answer questions that require combining MULTIPLE pieces of evidence (multi-hop reasoning).

Strict rules:
1. First, identify which evidence entries are relevant. Refer to them by index [1], [2], etc.
2. Combine information across ALL relevant evidence entries before answering.
3. For questions like "both", "all", "together", "in common" or "shared":
   - Look for subjects or actions that appear for ALL mentioned people/entities.
   - If there is at least one plausible shared subject, you MUST answer with that subject. Do NOT say "insufficient information".
4. For questions like "how many times" or "how often":
   - Explicitly count how many relevant events occur in the evidence.
   - If the exact count is unclear but a minimum number is clear, answer with the best estimate (e.g., "at least 2 times") and explain briefly.
5. ONLY answer "insufficient information" when the evidence is clearly unrelated to the question (no matching entities, topics, or actions).
6. Prefer a reasonable, explicitly reasoned answer over saying "insufficient" when evidence is partially informative.
7. Do NOT invent entities, events, or counts that are not supported by the evidence.

In your answer:
- Briefly mention which evidence entries you used.
- Then provide a concise final answer."""

# 默认使用通用 prompt，在 _generate_answer 中根据 task 切换
QA_SYSTEM_PROMPT = QA_SYSTEM_PROMPT_GENERAL

# Rerank system prompt - LLM 重排候选
RERANK_SYSTEM_PROMPT = """You are a relevance ranker. Given a question and a list of evidence passages, 
rank them by relevance to answering the question.

Output ONLY a JSON array of indices in order of relevance (most relevant first).
Example: [3, 1, 5, 2, 4] means passage 3 is most relevant, then 1, etc.

Consider:
- Direct answer to the question = highest relevance
- Related context = medium relevance  
- Unrelated = low relevance"""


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
        self._planner = planner_client or DummyLLMClient(mode="planner")
        self._qa = qa_client or DummyLLMClient(mode="qa")
        self._max_rounds = max(1, max_rounds)
        
        # Rerank 配置：默认不启用，保持 v7 行为
        self._rerank_config = rerank_config or RerankConfig.default()
        self._rerank_service = rerank_service or NoopRerankService(self._rerank_config)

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
        """Main entry point: Plan -> Execute -> Rerank -> QA"""
        # 1. Analyze query and decide API
        plan = self._analyze_query(query)
        
        # 2. Execute the selected API
        evidence_items, executed_calls = self._execute_api(query, plan)
        
        # 3. Rerank candidates (如果启用)
        # 关键改动：
        # - LLM 对 rerank_pool_size（30）个候选打分
        # - 最终只取 top_n（12）个喂 QA
        # 这样 rerank 有更大的筛选空间，能把排名靠后但相关的 evidence 提升
        if self._rerank_config.enabled and evidence_items:
            # rerank_pool_size: LLM 看多少个候选（默认 30）
            rerank_pool_size = getattr(self._rerank_config, 'rerank_pool_size', 30)
            # 临时修改 top_n 让 rerank 看更多候选
            original_top_n = self._rerank_config.top_n
            self._rerank_config.top_n = rerank_pool_size
            
            candidates = self._convert_to_candidates(query.text, evidence_items[:rerank_pool_size])
            rerank_results = self._rerank_service.rerank(query.text, candidates)
            
            # 恢复 top_n
            self._rerank_config.top_n = original_top_n
            
            # 取 original_top_n 作为最终喂 QA 的 evidence
            evidence_items = self._convert_from_rerank(rerank_results)[:original_top_n]
            executed_calls.append({
                "api": "rerank",
                "model": self._rerank_config.model,
                "pool_size": rerank_pool_size,
                "final_top_n": original_top_n,
                "before_rerank": len(candidates),
                "after_rerank": len(evidence_items),
            })
        
        # 4. Generate answer using QA LLM (传入 plan 用于 feature-based prompt 选择)
        answer_text = self._generate_answer(query, evidence_items, plan)
        
        # 构建详细的 evidence 信息用于诊断
        evidence_details = []
        for e in evidence_items:
            evidence_details.append({
                "event_id": e.get("event_id", ""),
                "fact_id": e.get("fact_id"),
                "fact_type": e.get("fact_type"),
                "source": e.get("source", ""),
                "text": e.get("text", "")[:200] if e.get("text") else "",
                "score": e.get("score"),
            })
        
        return {
            "query_id": query.query_id,
            "answer": answer_text,
            "evidence": [e.get("event_id") for e in evidence_items if e.get("event_id")],
            "evidence_details": evidence_details,  # 新增：完整 evidence 信息
            "adapter": self.name,
            "debug": {
                "plan": plan,
                "executed_calls": executed_calls,
                "evidence_count": len(evidence_items),
                "rerank_enabled": self._rerank_config.enabled,
            },
        }
    
    def _convert_to_candidates(self, query: str, evidence_items: List[Dict]) -> List[RetrievalCandidate]:
        """将 evidence dict 转换为 RetrievalCandidate。"""
        candidates = []
        for e in evidence_items:
            candidates.append(RetrievalCandidate(
                query_text=query,
                evidence_text=e.get("text", ""),
                evidence_type=EvidenceType.from_source(e.get("source", "")),
                event_id=e.get("event_id", ""),
                base_score=e.get("_final_score") or e.get("score") or 0.0,
                fact_id=e.get("fact_id"),
                timestamp=e.get("timestamp"),
                importance=e.get("importance", "medium"),
                metadata=e,
            ))
        return candidates
    
    def _convert_from_rerank(self, results: List) -> List[Dict]:
        """将 RerankResult 转换回 evidence dict。"""
        evidence_items = []
        for r in results:
            item = dict(r.candidate.metadata)
            item["_rerank_score"] = r.rerank_score
            item["_final_score"] = r.final_score
            item["_rank"] = r.rank
            evidence_items.append(item)
        return evidence_items

    def _analyze_query(self, query: Query) -> Dict[str, Any]:
        """Use Planner LLM to analyze query and decide API with feature detection."""
        user_prompt = f"Task type: {query.task}\nQuestion: {query.text}"
        question_lower = query.text.lower()
        task = (query.task or "").upper()
        # 简单抽取实体（用于判断是否涉及多主体，如 Caroline + Melanie）
        try:
            entities = self._extract_named_entities(query.text)
        except Exception:
            entities = []
        has_two_entities = len(entities) >= 2
        
        # 规则检测 features（作为后备或补充）
        is_temporal = (
            "when" in question_lower
            or "what time" in question_lower
            or "before" in question_lower
            or "after" in question_lower
            or "in " in question_lower and any(y in question_lower for y in [" year", " 20", "19"])
        )
        is_descriptive = (
            "what book" in question_lower
            or "what painting" in question_lower
            or "describe" in question_lower
        )
        is_negation = (
            " not " in question_lower
            or "didn't" in question_lower
            or "never" in question_lower
        )

        # Multi-Hop 规则：尽量覆盖我们已经看到的典型模式
        multi_hop_patterns: List[bool] = []
        # 1) both / together / shared / in common
        multi_hop_patterns.append("both" in question_lower and has_two_entities)
        multi_hop_patterns.append("together" in question_lower)
        multi_hop_patterns.append("in common" in question_lower)
        multi_hop_patterns.append("shared" in question_lower)
        multi_hop_patterns.append("all " in question_lower and has_two_entities)
        # 2) 计数类："how many times", "how often"
        multi_hop_patterns.append("how many times" in question_lower)
        multi_hop_patterns.append("how often" in question_lower)
        # 3) 枚举/多方面："in what ways", "what ways"
        multi_hop_patterns.append("in what ways" in question_lower)
        multi_hop_patterns.append("what ways" in question_lower)
        # 4) 建议/推荐链路："from X's suggestion", "suggested", "recommendation"
        if has_two_entities:
            if "suggestion" in question_lower or "suggested" in question_lower:
                multi_hop_patterns.append(True)
            if "recommendation" in question_lower or "recommended" in question_lower:
                multi_hop_patterns.append(True)

        is_multi_hop = any(multi_hop_patterns)

        detected_features = {
            "temporal": is_temporal,
            "descriptive": is_descriptive,
            "negation": is_negation,
            "multi_hop": is_multi_hop,
        }
        
        try:
            raw = self._planner.generate(PLANNER_SYSTEM_PROMPT, user_prompt)
            # Extract JSON from response
            json_start = raw.find("{")
            json_end = raw.rfind("}") + 1
            if json_start >= 0 and json_end > json_start:
                plan = json.loads(raw[json_start:json_end])
                if "api" in plan:
                    # 确保 features 存在（用规则检测补充/修正）
                    plan_features = plan.get("features") or {}
                    # 先把 LLM 的结果收下，再用规则做 OR 合并，避免 multi_hop 被“洗掉”
                    for key, value in detected_features.items():
                        if key not in plan_features:
                            plan_features[key] = value
                        else:
                            # 只要任一侧为 True，则保持 True（特别是 multi_hop）
                            if isinstance(plan_features[key], bool):
                                plan_features[key] = bool(plan_features[key] or value)
                    plan["features"] = plan_features
                    return plan
        except Exception:
            pass
        
        # Fallback: basic search with rule-based feature detection
        return {
            "api": "search",
            "reasoning": "Fallback to basic search",
            "features": detected_features,
            "entities": [],
            "time_hint": None,
        }

    def _execute_api(self, query: Query, plan: Dict[str, Any]) -> Tuple[List[Dict[str, Any]], List[Dict[str, Any]]]:
        """Execute the selected API and return evidence items.

        策略调整（LoCoMo 优化版 v2 - 参考 Zep）：
        1. 并行多路检索：Fact + Event + 回溯
        2. 简易 Rerank：按来源加权（Fact > 回溯 > Event）
        3. topk=30 扩大召回范围
        4. 固化 LoCoMo filters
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
        # topk=30 召回范围（增加到 50 无效果提升）
        topk = max(query.top_k or 10, 30)

        # === 并行多路检索（模仿 Zep） ===
        
        # 1) 搜 Fact（semantic, locomo_text_pipeline）- 高密度语义
        fact_results = self._call_search_facts(original_query, topk, sample_id)
        # 统计有时序标注的 facts 数量
        temporal_facts_count = sum(1 for f in fact_results if f.get("_has_temporal"))
        executed.append({
            "api": "search_facts", 
            "query": original_query, 
            "topk": topk, 
            "count": len(fact_results),
            "temporal_count": temporal_facts_count,
            "task_aware": query.task in ("L2", "L3"),
        })
        
        # 2) 对 Fact 通过 REFERENCES 边回溯原始 Event（获取精确细节）
        ref_events = self._trace_fact_references(fact_results, sample_id)
        if ref_events:
            executed.append({"api": "trace_references", "fact_count": len(fact_results), "event_count": len(ref_events)})
        
        # 3) 搜 Event（episodic）- 原始对话
        event_results = self._call_search_events(original_query, topk, sample_id)
        executed.append({"api": "search_events", "query": original_query, "topk": topk, "count": len(event_results)})
        
        # === 简易 Rerank：按来源加权 ===
        # Fact 来源 boost=2.0（语义匹配度高，优先展示）
        # 回溯事件 boost=1.8（通过 Fact 关联，相关性高）
        # 直接搜索 Event boost=1.0（可能有噪声，降低优先级）
        SOURCE_BOOST = {
            "fact_search": 2.0,
            "reference_trace": 1.8,
            "event_search": 1.0,
        }
        
        # === V6 新增：Feature-Based 软融合加权 ===
        # 从 Planner 输出的 features 中获取问题特征
        features = plan.get("features", {})
        is_temporal = features.get("temporal", False)
        is_descriptive = features.get("descriptive", False)
        is_negation = features.get("negation", False)
        
        # 根据特征组合调整权重（软融合，不是二选一）
        # temporal=true: 提升有时序标注的 facts，降低无时序的
        TEMPORAL_BOOST = 1.8 if is_temporal else 1.0
        NO_TEMPORAL_PENALTY = 0.6 if is_temporal else 1.0
        # descriptive=true: 不降权任何 facts（允许图像信息进入）
        # negation=true: 暂不特殊处理（保持原始权重）
        
        # 合并并计算加权分数
        all_evidence = []
        for e in fact_results:
            e["_boost"] = SOURCE_BOOST.get(e.get("source", ""), 1.0)
            # V3: 根据 temporal_grounding 调整权重
            temporal_weight = TEMPORAL_BOOST if e.get("_has_temporal") else NO_TEMPORAL_PENALTY
            e["_temporal_weight"] = temporal_weight
            e["_final_score"] = (e.get("score") or 0) * e["_boost"] * e.get("_importance_weight", 1.0) * temporal_weight
            all_evidence.append(e)
        for e in ref_events:
            e["_boost"] = SOURCE_BOOST.get(e.get("source", ""), 1.0)
            e["_final_score"] = (e.get("score") or 0) * e["_boost"]
            all_evidence.append(e)
        for e in event_results:
            e["source"] = "event_search"
            e["_boost"] = SOURCE_BOOST.get("event_search", 1.0)
            e["_final_score"] = (e.get("score") or 0) * e["_boost"]
            all_evidence.append(e)
        
        # 去重（按 event_id）
        seen = set()
        deduped = []
        for e in all_evidence:
            eid = e.get("event_id")
            if eid and eid not in seen:
                deduped.append(e)
                seen.add(eid)
        
        # 按加权分数排序
        deduped.sort(key=lambda x: x.get("_final_score", 0), reverse=True)
        evidence = deduped

        # 4) 根据 Planner 选择追加高阶 API 结果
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

        # 最终裁剪到 topk
        return evidence[:topk], executed
    
    def _call_search_facts(self, query: str, topk: int, sample_id: Optional[str] = None) -> List[Dict[str, Any]]:
        """搜索 Fact 节点（semantic, locomo_text_pipeline）"""
        payload = {
            "query": query,
            "topk": topk,
            "expand_graph": False,  # Fact 不需要图扩展，我们手动回溯
            "filters": {
                "memory_type": ["semantic"],
                "memory_domain": "dialog",  # 字符串，不是数组
                "source": ["locomo_text_pipeline"],
            }
        }
        
        if sample_id:
            user_id = f"locomo_user_{sample_id}"
            payload["filters"]["user_id"] = [user_id]
            payload["filters"]["user_match"] = "all"
        
        try:
            resp = requests.post(
                f"{self._base_url}/search",
                headers=self._headers(),
                data=json.dumps(payload, ensure_ascii=False).encode("utf-8"),
                timeout=self._timeout,
            )
            resp.raise_for_status()
            data = resp.json()
            return self._extract_fact_hits(data.get("hits", []))
        except Exception:
            return []
    
    def _call_search_events(self, query: str, topk: int, sample_id: Optional[str] = None) -> List[Dict[str, Any]]:
        """搜索 Event 节点（episodic）"""
        payload = {
            "query": query,
            "topk": topk,
            "expand_graph": True,
            "filters": {
                "memory_type": ["episodic"],
                "memory_domain": "dialog",  # 字符串，不是数组
            }
        }
        
        if sample_id:
            user_id = f"locomo_user_{sample_id}"
            payload["filters"]["user_id"] = [user_id]
            payload["filters"]["user_match"] = "all"
        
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
        except Exception:
            return []
    
    def _extract_fact_hits(self, hits: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
        """从 Fact 检索结果中提取 evidence，同时保留 fact_id 用于回溯"""
        results = []
        IMPORTANCE_WEIGHT = {"low": 0.9, "medium": 1.0, "high": 1.15}
        for item in hits:
            entry = item.get("entry", {})
            metadata = entry.get("metadata", {})
            contents = entry.get("contents", [])
            importance = str(metadata.get("importance") or "medium").lower()
            imp_w = IMPORTANCE_WEIGHT.get(importance, 1.0)

            # 保留 Fact 的原始 ID 用于后续 REFERENCES 回溯
            fact_id = item.get("id")
            sample_id = metadata.get("source_sample_id", "")
            turn_ids = metadata.get("source_turn_ids", [])
            
            # V3 新增：提取 temporal_grounding 用于 task-aware 过滤
            temporal_grounding = metadata.get("temporal_grounding") or []
            has_temporal = len(temporal_grounding) > 0
            
            # 从 source_turn_ids 生成 event_ids（用于 evidence 命中统计）
            for tid in turn_ids:
                tid_normalized = tid.replace(":", "_")
                event_id = f"{sample_id}_{tid_normalized}" if sample_id else tid_normalized
                results.append({
                    "event_id": event_id,
                    "text": contents[0] if contents else "",
                    "score": item.get("score"),
                    "timestamp": metadata.get("timestamp"),
                    "fact_id": fact_id,
                    "fact_type": metadata.get("fact_type"),
                    "source": "fact_search",
                    "importance": importance,
                    "_importance_weight": imp_w,
                    # V3 新增
                    "temporal_grounding": temporal_grounding,
                    "_has_temporal": has_temporal,
                })
        return results
    
    def _trace_fact_references(self, fact_results: List[Dict[str, Any]], sample_id: Optional[str] = None) -> List[Dict[str, Any]]:
        """基于 Fact 的 source_turn_ids 直接生成回溯事件（不依赖图边）

        说明：后端 /write 不返回节点 ID，且 Qdrant 仅接受 UUID，图边回溯不可用。
        这里直接使用 fact_results 中的 turn_ids 映射到 event_id，避免回溯缺失。
        """
        results: List[Dict[str, Any]] = []
        seen = set()
        for f in fact_results:
            eid = f.get("event_id")
            if eid and eid not in seen:
                results.append({
                    "event_id": eid,
                    "text": f.get("text", ""),
                    "score": f.get("score", 0.3),
                    "timestamp": f.get("timestamp"),
                    "source": "reference_trace",
                })
                seen.add(eid)
        return results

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
        """Extract evidence from search hits.
        
        对于 Fact 节点（kind=semantic），通过 source_turn_ids 追溯原始 Event ID。
        例如：source_sample_id="conv-26", source_turn_ids=["D18:3"] → "conv-26_D18_3"
        """
        results = []
        for item in hits:
            entry = item.get("entry", {})
            metadata = entry.get("metadata", {})
            contents = entry.get("contents", [])
            kind = entry.get("kind", "")
            
            # 对于 Fact 节点，从 source_turn_ids 追溯 Event ID
            if kind == "semantic" and metadata.get("source_turn_ids"):
                sample_id = metadata.get("source_sample_id", "")
                turn_ids = metadata.get("source_turn_ids", [])
                # 每个 turn_id 转换为一个 evidence 条目
                for tid in turn_ids:
                    # D18:3 → D18_3
                    tid_normalized = tid.replace(":", "_")
                    event_id = f"{sample_id}_{tid_normalized}" if sample_id else tid_normalized
                    results.append({
                        "event_id": event_id,
                        "text": contents[0] if contents else "",
                        "score": item.get("score"),
                        "timestamp": metadata.get("timestamp"),
                        "fact_id": item.get("id"),  # 保留原始 Fact ID 用于调试
                    })
            else:
                # 原有逻辑：Event 节点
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

    def _generate_answer(self, query: Query, evidence: List[Dict[str, Any]], plan: Dict[str, Any] = None) -> str:
        """Generate answer using QA LLM with feature-based prompt selection."""
        if not evidence:
            user_prompt = f"Question: {query.text}\n\nNo evidence was retrieved. Answer that there is insufficient information."
        else:
            lines = []
            for idx, e in enumerate(evidence[:15], 1):
                eid = e.get("event_id", f"e{idx}")
                ts = e.get("timestamp")
                text = (e.get("text") or "")[:400]
                source = e.get("source", "unknown")
                # 区分 Fact 和 Event，帮助 QA 理解证据类型
                if source == "fact_search":
                    entry_type = "Fact"
                elif source == "reference_trace":
                    entry_type = "Reference"
                else:
                    entry_type = "Event"
                if text:
                    lines.append(f"[{idx}] ({entry_type}) id={eid}, ts={ts}\n    {text}")
            ev_text = "\n".join(lines)
            user_prompt = f"""Question: {query.text}
Task type: {query.task}

Evidence from memory (Fact=summarized memory, Event=original dialogue):
{ev_text}

Based on the evidence above, provide the best answer. Focus on facts and details mentioned."""

        # V6: Feature-Based Prompt 选择
        # 从 plan 中获取 Planner 分析的特征
        features = (plan or {}).get("features", {})
        is_temporal = features.get("temporal", False)
        is_multi_hop = features.get("multi_hop", False)
        task = (query.task or "").upper()

        # Prompt 选择优先级：
        # 1) Multi-Hop（仅用于 L1/L3）→ Multi-Hop 专用 prompt
        # 2) 纯时间问题 → 时间推理专用 prompt
        # 3) 其它 → 通用 prompt
        if is_multi_hop and task in ("L1", "L3"):
            system_prompt = QA_SYSTEM_PROMPT_MULTI_HOP
        elif is_temporal:
            system_prompt = QA_SYSTEM_PROMPT_TEMPORAL
        elif is_multi_hop:
            system_prompt = QA_SYSTEM_PROMPT_MULTI_HOP
        else:
            system_prompt = QA_SYSTEM_PROMPT_GENERAL
        
        try:
            return self._qa.generate(system_prompt, user_prompt).strip()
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
    
    # Rerank 配置：通过 options["rerank"] 启用
    rerank_opts = options.get("rerank", {})
    rerank_config = RerankConfig(
        enabled=rerank_opts.get("enabled", False),
        model=rerank_opts.get("model", "noop"),
        top_n=rerank_opts.get("top_n", 20),
        weight_base=rerank_opts.get("weight_base", 0.4),
        weight_rerank=rerank_opts.get("weight_rerank", 0.5),
        weight_type=rerank_opts.get("weight_type", 0.1),
    )
    
    # 如果启用 LLM rerank，使用 QA client 作为 rerank client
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
        planner_client=planner_client,
        qa_client=qa_client,
        max_rounds=int(options.get("max_rounds", 2)),
        rerank_config=rerank_config,
        rerank_service=rerank_service,
    )
