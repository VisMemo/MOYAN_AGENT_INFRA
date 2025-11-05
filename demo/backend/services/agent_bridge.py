from __future__ import annotations

"""
Agent Bridge - 基于最佳实践的快速记忆Agent
参考AutoGen、CAMEL-AI、LangChain、GPT-Researcher、Semantic Kernel、LlamaIndex的设计模式

优化：
1. 简化架构 - 从6层抽象降至3层
2. 性能优化 - 从多轮LLM调用降至单轮
3. 流式交互 - 实时用户体验
4. 并行搜索 - 记忆检索优化
5. 事件驱动 - 标准化事件流
"""

import os
import asyncio
from dataclasses import dataclass
from typing import Any, Dict, Optional

# 导入FastMemoryAgent
from .fast_agent import FastMemoryAgent, create_fast_agent, AgentEvent, AgentEventType


@dataclass
class ChatResult:
    answer: str
    trace: list[dict[str, Any]]
    processing_time: Optional[float] = None
    memory_hits: Optional[int] = None


class AgentBridge:
    """
    Agent桥接器 - 基于最佳实践的快速实现

    核心特点：
    1. 简洁架构 - 去除不必要的抽象层
    2. 高性能 - 并行记忆检索 + 单次LLM调用
    3. 流式体验 - 实时事件推送
    4. 离线友好 - 优雅降级
    """

    def __init__(self) -> None:
        self.offline = str(os.getenv("DEMO_AGENT_OFFLINE", "1")).lower() in ("1", "true", "yes")
        self.memory_service = None
        self.fast_agent = None

        # 尝试初始化记忆服务
        try:
            from modules.memory.api.server import create_service
            self.memory_service = create_service()
            print(f"[AgentBridge] 记忆服务创建成功: {self.memory_service}")
        except Exception as e:
            print(f"[AgentBridge] 记忆服务创建失败: {e}")
            self.memory_service = None

        # 初始化FastAgent
        self.fast_agent = create_fast_agent(
            memory_service=self.memory_service,
            offline_mode=self.offline
        )

        print(f"[AgentBridge] 初始化完成 - 离线模式: {self.offline}")

    async def chat(
        self,
        *,
        job_id: Optional[str],
        message: str,
        scope: Optional[Dict[str, Any]] = None
    ) -> ChatResult:
        """同步聊天 - 快速响应版本"""
        reasoning_expanded = bool(scope.get("show_reasoning")) if scope else False
        if self.offline or not self.fast_agent or self.fast_agent.offline_mode:
            # 离线模式：快速返回
            trace_stub = [
                {"stage": "placeholder", "message": message, "default_expanded": reasoning_expanded},
                {
                    "stage": "memory_search",
                    "steps": [{"query": message, "hit_count": 0, "note": "offline mock – no memory search executed"}],
                    "default_expanded": reasoning_expanded,
                },
            ]
            return ChatResult(
                answer=f"[demo placeholder] 收到: {message}",
                trace=trace_stub,
                processing_time=0.1,
                memory_hits=0
            )

        try:
            # 使用FastAgent处理
            result = await self.fast_agent.chat(
                message=message,
                user_id=scope.get("user_id") if scope else None,
                memory_domain=scope.get("memory_domain") if scope else None,
                run_id=scope.get("run_id") if scope else None,
                reasoning_expanded=reasoning_expanded,
            )

            trace_payload = [{
                "stage": "fast_processing",
                "memory_hits": result["memory_hits"],
                "context": result["context"][:200] + "...",
                "default_expanded": reasoning_expanded,
            }]
            if result.get("trace"):
                trace_payload.append({
                    "stage": "memory_search",
                    "steps": result["trace"],
                    "default_expanded": result.get("trace_default_expanded", reasoning_expanded),
                })

            return ChatResult(
                answer=result["answer"],
                trace=trace_payload,
                processing_time=result["processing_time"],
                memory_hits=result["memory_hits"]
            )

        except Exception as e:
            return ChatResult(
                answer=f"[error] {str(e)}",
                trace=[{"stage": "error", "message": str(e)}],
                processing_time=0.1,
                memory_hits=0
            )

    async def chat_stream(
        self,
        *,
        job_id: Optional[str],
        message: str,
        scope: Optional[Dict[str, Any]] = None
    ):
        """流式聊天 - 实时用户体验"""
        from fastapi import WebSocket
        reasoning_expanded = bool(scope.get("show_reasoning")) if scope else False

        # 离线模式的快速流式响应
        if self.offline or not self.fast_agent or self.fast_agent.offline_mode:
            yield {
                "type": "start",
                "content": "🤖 [离线模式] 正在处理您的请求..."
            }

            # 模拟思考过程
            steps = [
                "💭 分析问题...",
                "🔍 搜索记忆...",
                "📊 找到相关信息",
                "📝 生成回答..."
            ]

            for step in steps:
                yield {
                    "type": "thinking",
                    "content": step
                }
                await asyncio.sleep(0.3)

            yield {
                "type": "thinking",
                "content": "🔎 [离线模式] 无真实记忆检索记录",
                "metadata": {"phase": "reasoning", "offline": True, "default_expanded": reasoning_expanded}
            }

            yield {
                "type": "complete",
                "content": f"[demo] 基于记忆回答: {message[:50]}...",
                "metadata": {
                    "processing_time": 1.2,
                    "memory_hits": 3,
                    "offline": True
                }
            }
            return

        # 在线模式：使用FastAgent的流式处理
        try:
            # 直接生成事件流
            async for event in self.fast_agent.chat_stream(
                message=message,
                websocket=None,  # WebSocket在WebSocket端点中处理
                user_id=scope.get("user_id") if scope else None,
                memory_domain=scope.get("memory_domain") if scope else None,
                run_id=scope.get("run_id") if scope else None,
                reasoning_expanded=reasoning_expanded,
            ):
                # 转换FastAgent事件为前端兼容格式
                yield {
                    "type": event.type,
                    "content": event.content,
                    "metadata": event.metadata
                }

        except Exception as e:
            yield {
                "type": "error",
                "content": f"❌ 处理失败: {str(e)}",
                "metadata": {"error": str(e)}
            }

    async def chat_stream_websocket(
        self,
        websocket,
        message: str,
        scope: Optional[Dict[str, Any]] = None
    ):
        """WebSocket流式聊天 - 支持实时交互"""
        reasoning_expanded = bool(scope.get("show_reasoning")) if scope else False
        if self.offline or not self.fast_agent or self.fast_agent.offline_mode:
            # 离线模式的模拟响应
            response = f"[demo placeholder] 基于记忆回答: {message[:50]}..."

            await websocket.send_json({
                "type": "start",
                "content": "🤖 [离线模式] 开始处理...",
                "timestamp": asyncio.get_event_loop().time()
            })

            # 模拟思考过程
            thinking_steps = [
                "💭 分析问题并制定策略...",
                "🔍 并行搜索相关记忆...",
                "📊 分析搜索结果...",
                "📝 生成最终回答..."
            ]

            for step in thinking_steps:
                await websocket.send_json({
                    "type": "thinking",
                    "content": step,
                    "timestamp": asyncio.get_event_loop().time()
                })
                await asyncio.sleep(0.3)

            await websocket.send_json({
                "type": "thinking",
                "content": "🔎 [离线模式] 无真实记忆检索记录",
                "metadata": {"phase": "reasoning", "offline": True, "default_expanded": reasoning_expanded},
                "timestamp": asyncio.get_event_loop().time()
            })

            # 模拟回答生成
            await websocket.send_json({
                "type": "content",
                "content": response,
                "timestamp": asyncio.get_event_loop().time()
            })

            await websocket.send_json({
                "type": "complete",
                "content": f"✅ 处理完成！",
                "metadata": {
                    "processing_time": 1.5,
                    "memory_hits": 3,
                    "offline": True
                },
                "timestamp": asyncio.get_event_loop().time()
            })
            return

        # 在线模式：使用FastAgent的WebSocket流式处理
        try:
            async for event in self.fast_agent.chat_stream(
                message=message,
                websocket=websocket,
                user_id=scope.get("user_id") if scope else None,
                memory_domain=scope.get("memory_domain") if scope else None,
                run_id=scope.get("run_id") if scope else None,
                reasoning_expanded=reasoning_expanded,
            ):
                await websocket.send_json({
                    "type": event.type,
                    "content": event.content,
                    "metadata": event.metadata,
                    "timestamp": event.timestamp
                })

        except Exception as e:
            await websocket.send_json({
                "type": "error",
                "content": f"❌ 处理失败: {str(e)}",
                "metadata": {"error": str(e)},
                "timestamp": asyncio.get_event_loop().time()
            })

    def get_status(self) -> Dict[str, Any]:
        """获取Agent状态"""
        return {
            "offline_mode": self.offline,
            "memory_service_available": self.memory_service is not None,
            "fast_agent_available": self.fast_agent is not None,
            "agent_type": "FastMemoryAgent",
            "features": [
                "parallel_memory_search",
                "streaming_response",
                "websocket_support",
                "offline_fallback",
                "event_driven"
            ]
        }
