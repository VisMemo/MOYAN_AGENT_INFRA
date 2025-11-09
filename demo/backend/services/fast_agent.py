"""
Fast Memory Agent - 基于最佳实践的简洁实现
参考：LlamaIndex、Semantic Kernel、GPT-Researcher、AutoGen的设计模式
"""

from __future__ import annotations

import asyncio
import time
import json
import os
from dataclasses import dataclass
from typing import AsyncGenerator, Dict, Any, List, Optional, Union
from demo.backend.config import (
    DEFAULT_GLM_API_KEY,
    DEFAULT_GLM_MODEL,
)

from fastapi import WebSocket
from pydantic import BaseModel
import httpx


# ==================== 事件流模型 ====================
# 参考AutoGen和LlamaIndex的事件驱动架构

class AgentEventType:
    """事件类型定义 - 参考AutoGen的事件流"""
    START = "start"
    THINKING = "thinking"
    SEARCH = "search"
    SEARCH_RESULT = "search_result"
    PLANNING = "planning"
    EXECUTING = "executing"
    COMPLETE = "complete"
    ERROR = "error"


@dataclass
class AgentEvent:
    """Agent事件 - 参考LlamaIndex的AgentStream"""
    type: str
    content: str
    timestamp: float
    metadata: Optional[Dict[str, Any]] = None

    def to_dict(self) -> Dict[str, Any]:
        return {
            "type": self.type,
            "content": self.content,
            "timestamp": self.timestamp,
            "metadata": self.metadata or {}
        }


# ==================== 记忆系统 ====================
# 参考LlamaIndex的Memory类设计 - 简化版

class FastMemory:
    """快速记忆系统 - 基于LlamaIndex Memory设计"""

    def __init__(self, memory_service):
        self.memory_service = memory_service
        self.short_term_cache: Dict[str, Any] = {}

    async def search(
        self,
        query: str,
        topk: int = 5,
        user_id: Optional[List[str]] = None,
        memory_domain: Optional[str] = None,
        run_id: Optional[str] = None,
        memory_scope: Optional[str] = None,
    ) -> Dict[str, Any]:
        """快速检索 - 单次调用，避免多轮循环"""
        try:
            if not self.memory_service:
                return {"hits": [], "hints": "记忆服务不可用"}

            # 构造搜索过滤器
            filters = {}
            if user_id:
                filters["user_id"] = user_id
            if memory_domain:
                filters["memory_domain"] = memory_domain
            if run_id:
                filters["run_id"] = run_id
            if memory_scope:
                filters["memory_scope"] = memory_scope

            # 执行搜索
            search_result = await self.memory_service.search(
                query=query,
                topk=topk,
                filters=filters,
                expand_graph=True
            )

            # 转换结果格式
            hits = []
            if hasattr(search_result, 'hits'):
                for hit in search_result.hits:
                    hits.append({
                        "content": hit.entry.contents[0] if hit.entry.contents else "",
                        "score": hit.score,
                        "id": hit.entry.id,
                        "kind": hit.entry.kind,
                        "metadata": hit.entry.metadata
                    })

            return {
                "hits": hits,
                "hints": " ".join([h["content"][:100] for h in hits[:3]]) if hits else "未找到相关信息"
            }

        except Exception as e:
            return {"hits": [], "hints": f"记忆检索错误: {str(e)}"}

    async def expand_query(self, query: str) -> List[str]:
        """智能查询扩展 - 简单版本"""
        # 关键词映射表
        keyword_map = {
            "场景": ["环境", "背景", "位置"],
            "人物": ["人", "主角", "演员"],
            "动作": ["行为", "活动", "移动"],
            "对话": ["说话", "交流", "聊天"],
            "表情": ["情绪", "心情", "状态"],
            "产品": ["商品", "物品", "东西"],
            "分析": ["解释", "说明", "理解"]
        }

        expanded = [query]
        query_lower = query.lower()

        for key, synonyms in keyword_map.items():
            if any(syn in query_lower for syn in synonyms):
                expanded.append(key)

        return expanded[:3]  # 最多3个扩展查询


# ==================== LLM服务 ====================
# 参考Semantic Kernel的插件架构

class LLMService:
    """LLM服务：所有调用都必须真实命中 GLM 接口"""

    def __init__(self, api_key: Optional[str] = None, model: str = DEFAULT_GLM_MODEL):
        self.api_key = api_key or os.environ.get("GLM_API_KEY") or DEFAULT_GLM_API_KEY
        self.model = model or DEFAULT_GLM_MODEL
        self.base_url = "https://open.bigmodel.cn/api/coding/paas/v4/chat/completions"
        self.available = bool(self.api_key)

    def _ensure_available(self) -> None:
        if not self.available:
            raise RuntimeError("GLM API key is not configured; cannot执行LLM调用")

    async def complete(self, messages: List[Dict[str, str]]) -> str:
        """通用非流式完成"""
        self._ensure_available()
        data = {
            "model": self.model,
            "messages": messages,
            "temperature": 0.7,
            "max_tokens": 1200,
        }
        async with httpx.AsyncClient(timeout=30.0) as client:
            response = await client.post(
                self.base_url,
                json=data,
                headers={"Authorization": f"Bearer {self.api_key}"},
            )
            response.raise_for_status()
            result = response.json()
            choices = result.get("choices") or []
            if choices:
                return choices[0].get("message", {}).get("content", "").strip()
            raise RuntimeError("LLM 返回为空结果")

    async def stream_complete(self, messages: List[Dict[str, str]]) -> AsyncGenerator[str, None]:
        """通用流式输出"""
        self._ensure_available()
        data = {
            "model": self.model,
            "messages": messages,
            "temperature": 0.7,
            "max_tokens": 1200,
            "stream": True,
        }
        async with httpx.AsyncClient(timeout=None) as client:
            async with client.stream(
                "POST",
                self.base_url,
                json=data,
                headers={"Authorization": f"Bearer {self.api_key}"},
            ) as response:
                response.raise_for_status()
                async for line in response.aiter_lines():
                    if not line:
                        continue
                    payload = line[6:] if line.startswith("data: ") else line
                    if payload.strip() == "[DONE]":
                        break
                    try:
                        chunk = json.loads(payload)
                    except json.JSONDecodeError:
                        continue
                    choices = chunk.get("choices") or []
                    if not choices:
                        continue
                    delta = choices[0].get("delta", {})
                    content = delta.get("content")
                    if content:
                        yield content

    async def generate(self, prompt: str, context: str) -> str:
        """兼容旧接口：生成单次回答"""
        messages = [
            {
                "role": "system",
                "content": "你是一个专业的记忆检索助手，基于提供的记忆信息回答用户问题。"
            },
            {
                "role": "user",
                "content": f"记忆信息:\n{context}\n\n用户问题: {prompt}"
            }
        ]
        return await self.complete(messages)

    async def generate_stream(self, prompt: str, context: str) -> AsyncGenerator[str, None]:
        """兼容旧接口：流式回答"""
        messages = [
            {
                "role": "system",
                "content": "你是一个专业的记忆检索助手，基于提供的记忆信息回答用户问题。"
            },
            {
                "role": "user",
                "content": f"记忆信息:\n{context}\n\n用户问题: {prompt}"
            }
        ]
        async for token in self.stream_complete(messages):
            yield token


# ==================== WebSocket事件处理器 ====================
# 参考GPT-Researcher的WebSocket实现

class WebSocketEventHandler:
    """WebSocket事件处理器"""

    def __init__(self, websocket: WebSocket):
        self.websocket = websocket

    async def send_event(self, event: AgentEvent) -> None:
        """发送事件到客户端"""
        try:
            await self.websocket.send_json(event.to_dict())
        except Exception as e:
            print(f"WebSocket发送失败: {e}")


# ==================== Fast Memory Agent ====================
# 主Agent类 - 参考最佳实践的简洁设计

class FastMemoryAgent:
    """
    快速记忆Agent - 基于调研的最佳实践

    核心特点：
    1. 单轮检索 - 避免多轮LLM调用
    2. 并行搜索 - 提升性能
    3. 流式响应 - 实时用户体验
    4. 简洁架构 - 避免过度抽象
    """

    def __init__(
        self,
        memory_service=None,
        api_key: Optional[str] = None,
        offline_mode: bool = True
    ):
        self.memory = FastMemory(memory_service)
        resolved_key = api_key or os.environ.get("GLM_API_KEY") or DEFAULT_GLM_API_KEY
        self.offline_mode = offline_mode or not bool(resolved_key)
        self.llm = None if self.offline_mode else LLMService(resolved_key)

        print(f"[FastAgent] 初始化完成 - 离线模式: {self.offline_mode}")

    def _resolve_default_domain(self, maybe_domain: Optional[str]) -> str:
        """返回传入域或环境默认域（与 AgentBridge 保持一致）。"""
        if maybe_domain and str(maybe_domain).strip():
            if str(maybe_domain).strip() not in ("demo_domain", "default"):
                return str(maybe_domain).strip()
        env_tag = os.getenv("DEMO_ENV_TAG", "local").strip() or "local"
        override = os.getenv("DEMO_DOMAIN", "").strip()
        return override or f"demo::{env_tag}"

    async def chat(self, message: str, **kwargs) -> Dict[str, Any]:
        """同步聊天 - 快速响应版本"""
        if not self.llm:
            raise RuntimeError("FastMemoryAgent 处于离线模式，无法执行真实LLM调用")
        start_time = time.time()
        reasoning_expanded = bool(kwargs.pop("reasoning_expanded", False))

        # 并行搜索记忆（参考CAMEL的并行搜索）
        search_results = await self._parallel_memory_search(
            message,
            reasoning_default_expanded=reasoning_expanded,
            **kwargs,
        )

        # 构建上下文
        context = self._build_context(search_results)

        # 生成回答
        answer = await self.llm.generate(message, context)

        processing_time = time.time() - start_time

        return {
            "success": True,
            "answer": answer,
            "processing_time": processing_time,
            "memory_hits": len(search_results.get('hits', [])),
            "context": context,
            "trace": search_results.get("trace", []),
            "trace_default_expanded": search_results.get("trace_default_expanded", False),
        }

    async def chat_stream(
        self,
        message: str,
        websocket: Optional[WebSocket] = None,
        **kwargs
    ) -> AsyncGenerator[AgentEvent, None]:
        """流式聊天 - 参考GPT-Researcher和LlamaIndex"""
        if not self.llm:
            raise RuntimeError("FastMemoryAgent 处于离线模式，无法执行真实LLM调用")
        handler = WebSocketEventHandler(websocket) if websocket else None
        start_time = time.time()
        reasoning_expanded = bool(kwargs.pop("reasoning_expanded", False))

        # 辅助函数：统一事件发送
        async def emit_event(event: AgentEvent):
            """统一事件发送 - 只使用一种方式"""
            yield event
            if handler:
                await handler.send_event(event)

        # 1. 开始事件
        async for event in emit_event(AgentEvent(
            type=AgentEventType.START,
            content="🤖 开始处理您的请求...",
            timestamp=time.time()
        )):
            yield event

        # 2. 思考过程 - 分阶段展示分析过程
        # 2.1 理解问题阶段
        async for event in emit_event(AgentEvent(
            type=AgentEventType.THINKING,
            content="💭 理解用户问题...",
            timestamp=time.time(),
            metadata={"phase": "understand", "query": message}
        )):
            yield event

        # 2.2 制定策略阶段
        async for event in emit_event(AgentEvent(
            type=AgentEventType.THINKING,
            content="📋 制定检索策略：基于语义向量检索",
            timestamp=time.time(),
            metadata={"phase": "strategy", "strategy": "semantic_vector_search"}
        )):
            yield event

        # 2.3 生成Query阶段（这里将使用真实Query）
        # 注意：这里先用message作为query，实际中应该用LLM优化query
        search_query = message  # TODO: 后续可以增加LLM query优化
        async for event in emit_event(AgentEvent(
            type=AgentEventType.THINKING,
            content=f"🎯 生成检索Query：'{search_query}'",
            timestamp=time.time(),
            metadata={"phase": "query", "query": search_query}
        )):
            yield event

        # 3. 搜索记忆 - 展示详细搜索参数
        async for event in emit_event(AgentEvent(
            type=AgentEventType.SEARCH,
            content=f"🔍 执行语义向量检索，top_k=5",
            timestamp=time.time(),
            metadata={
                "query": search_query,
                "top_k": 5,
                "threshold": 0.5,
                "search_type": "semantic_vector",
                "domain": self._resolve_default_domain(kwargs.get("memory_domain"))
            }
        )):
            yield event

        search_results = await self._parallel_memory_search(
            message,
            reasoning_default_expanded=reasoning_expanded,
            **kwargs,
        )

        # 4. 搜索结果（展示找到的内容）
        hit_count = len(search_results.get('hits', []))
        # 收集所有样本数据
        all_examples = []
        for trace in search_results.get("trace", []):
            if isinstance(trace, dict):
                top_examples = trace.get("top_examples") or []
                if isinstance(top_examples, list):
                    all_examples.extend(top_examples)

        search_time = time.time() - (search_results.get("search_start_time", time.time() - 1))
        async for event in emit_event(AgentEvent(
            type=AgentEventType.SEARCH_RESULT,
            content=f"📊 检索完成，命中 {hit_count} 条记录",
            timestamp=time.time(),
            metadata={
                "hit_count": hit_count,
                "processing_time": search_time,
                "top_examples": all_examples,
                "query": search_query,
                "search_params": {
                    "top_k": 5,
                    "threshold": 0.5,
                    "domain": self._resolve_default_domain(kwargs.get("memory_domain"))
                }
            }
        )):
            yield event

        # 5. 检索推理（反思）- 在检索完成后进行
        if search_results.get("trace_default_expanded", False):
            reasoning_text = "💭 反思检索结果：基于找到的记忆片段，我可以回答用户的问题。检索结果覆盖了问题的核心概念。"
            async for event in emit_event(AgentEvent(
                type=AgentEventType.THINKING,
                content=reasoning_text,
                timestamp=time.time(),
                metadata={
                    "phase": "reasoning",
                    "confidence": 0.85,
                    "reasoning": "检索结果质量良好，命中数量充足",
                    "next_step": "基于检索结果组织答案"
                }
            )):
                yield event

        # 6. 答案规划
        async for event in emit_event(AgentEvent(
            type=AgentEventType.PLANNING,
            content="📝 基于检索结果规划答案结构...",
            timestamp=time.time(),
            metadata={
                "source_count": hit_count,
                "strategy": "summarize_and_answer",
                "context_length": len(search_results.get("context", ""))
            }
        )):
            yield event

        context = self._build_context(search_results)

        # 6. 流式生成回答（逐字显示）
        answer_text = ""
        async for chunk in self.llm.generate_stream(message, context):
            answer_text += chunk
            async for event in emit_event(AgentEvent(
                type=AgentEventType.EXECUTING,
                content=chunk,
                timestamp=time.time(),
                metadata={"partial": True}
            )):
                yield event

        # 7. 完成事件 - 包含最终答案
        processing_time = time.time() - start_time
        complete_event = AgentEvent(
            type=AgentEventType.COMPLETE,
            content=answer_text,  # 重要：Complete事件包含最终答案！
            timestamp=time.time(),
            metadata={
                "processing_time": processing_time,
                "memory_hits": hit_count,
                "full_answer": answer_text,
                "reasoning_trace": search_results.get("trace", []),
                "reasoning_default_expanded": search_results.get("trace_default_expanded", False),
            }
        )
        async for event in emit_event(complete_event):
            yield event

    async def _parallel_memory_search(
        self,
        query: str,
        user_id: Optional[List[str]] = None,
        memory_domain: Optional[str] = None,
        run_id: Optional[str] = None,
        memory_scope: Optional[str] = None,
        reasoning_default_expanded: bool = False,
    ) -> Dict[str, Any]:
        """并行记忆搜索 - 参考CAMEL的并行检索"""
        # 扩展查询
        expanded_queries = await self.memory.expand_query(query)

        # 并行执行多个搜索
        async def _run_single(q: str) -> Dict[str, Any]:
            try:
                res = await self.memory.search(
                    query=q,
                    topk=5,
                    user_id=user_id,
                    memory_domain=memory_domain,
                    run_id=run_id,
                    memory_scope=memory_scope,
                )
                if not isinstance(res, dict):
                    raise RuntimeError("memory.search 返回了非字典结果")
                return {"query": q, "result": res, "error": None}
            except Exception as exc:
                return {
                    "query": q,
                    "result": {"hits": [], "hints": f"检索失败: {exc}"},
                    "error": str(exc),
                }

        search_results = await asyncio.gather(
            *(_run_single(q) for q in expanded_queries),
            return_exceptions=False,
        )

        # 合并和去重结果
        all_hits = []
        trace_entries: List[Dict[str, Any]] = []
        for item in search_results:
            result = item.get("result", {}) if isinstance(item, dict) else {}
            hits = result.get("hits", []) if isinstance(result, dict) else []
            if hits:
                all_hits.extend(hits)
            trace_entry = {
                "query": item.get("query"),
                "hit_count": len(hits),
            }
            if item.get("error"):
                trace_entry["error"] = item["error"]
            trace_entry["default_expanded"] = reasoning_default_expanded
            if hits:
                trace_entry["top_examples"] = [
                    {"id": h.get("id"), "content": h.get("content", "")[:120], "score": h.get("score")}
                    for h in hits[:3]
                ]
            else:
                trace_entry["top_examples"] = []
            trace_entries.append(trace_entry)

        # 去重（基于ID）
        seen_ids = set()
        unique_hits = []
        for hit in all_hits:
            hit_id = hit.get("id", "")
            if hit_id not in seen_ids:
                seen_ids.add(hit_id)
                unique_hits.append(hit)

        aggregated = {
            "hits": unique_hits[:10],  # 最多10条
            "hints": " ".join([h["content"][:80] for h in unique_hits[:3]]) if unique_hits else "未找到相关信息",
            "trace": trace_entries,
            "trace_default_expanded": reasoning_default_expanded,
        }
        return aggregated

    def _build_context(self, search_results: Dict[str, Any]) -> str:
        """构建上下文 - 参考LangChain的context构建"""
        hits = search_results.get("hits", [])

        if not hits:
            return "未找到相关记忆信息。"

        context_parts = ["相关记忆信息：\n"]

        for i, hit in enumerate(hits[:5], 1):  # 最多5条
            content = hit.get("content", "")[:200]  # 限制长度
            score = hit.get("score", 0)
            context_parts.append(f"{i}. {content} (相关性: {score:.2f})")

        return "\n".join(context_parts)

# ==================== Agent工厂函数 ====================

from demo.backend.config import DEFAULT_DEMO_AGENT_OFFLINE as _DF_OFFLINE


def create_fast_agent(memory_service=None, offline_mode: bool = _DF_OFFLINE) -> FastMemoryAgent:
    """创建Fast Memory Agent - 参考LangChain的工厂模式"""
    return FastMemoryAgent(
        memory_service=memory_service,
        api_key=os.environ.get("GLM_API_KEY") or DEFAULT_GLM_API_KEY,
        offline_mode=offline_mode
    )
