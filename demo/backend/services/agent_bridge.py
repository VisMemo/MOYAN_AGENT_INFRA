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
from .fast_agent import LLMService
from demo.backend.config import (
    DEFAULT_DEMO_AGENT_OFFLINE,
    DEFAULT_DEMO_AGENT_LLM_TIMEOUT,
)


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
        # 默认在线；环境变量可覆盖
        default_flag = "1" if DEFAULT_DEMO_AGENT_OFFLINE else "0"
        self.offline = str(os.getenv("DEMO_AGENT_OFFLINE", default_flag)).lower() in ("1", "true", "yes")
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
        mode = str(scope.get("mode") or "fast") if scope else "fast"
        if mode == "react":
            return await self._chat_react(job_id=job_id, message=message, scope=scope or {}, reasoning_expanded=reasoning_expanded)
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
                memory_scope=scope.get("memory_scope") if scope else None,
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

        mode = str(scope.get("mode") or "fast") if scope else "fast"
        # 专家模式（ReAct）
        if mode == "react":
            async for ev in self._chat_stream_react(job_id=job_id, message=message, scope=scope or {}):
                yield ev
            return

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
                "event_driven",
                "react_mode"
            ]
        }

    # ---- React mode helpers ----
    async def _chat_react(self, *, job_id: Optional[str], message: str, scope: Dict[str, Any], reasoning_expanded: bool) -> ChatResult:
        llm = LLMService()
        sys_prompt = self._react_system_prompt()
        # 先规则匹配，再回退到 LLM 规划
        plan = self._detect_plan(message)
        if not plan.get("steps"):
            # 规划也加超时保护
            try:
                plan = await asyncio.wait_for(self._react_plan(llm, sys_prompt, message), timeout=5.0)
            except asyncio.TimeoutError:
                plan = {"steps": [{"tool": "timeline_summary", "args": {"query": message}}]}
        try:
            exec_result = await asyncio.wait_for(self._react_execute_plan(plan, scope), timeout=5.0)
        except asyncio.TimeoutError:
            exec_result = {"steps": [{"tool": "(timeout)", "error": "tool_execution_timeout"}], "hit_count": 0}
        # 最终回答增加超时回退
        try:
            _to = float(os.getenv("DEMO_AGENT_LLM_TIMEOUT", str(DEFAULT_DEMO_AGENT_LLM_TIMEOUT)))
            final_answer = await asyncio.wait_for(self._react_finalize(llm, message, exec_result), timeout=_to)
        except asyncio.TimeoutError:
            final_answer = self._summarize_exec_result(exec_result, message)
        trace_payload = [
            {"stage": "thinking", "message": "ReAct 规划完成", "metadata": {"phase": "reasoning"}, "default_expanded": reasoning_expanded},
            {"stage": "memory_search", "steps": exec_result.get("steps", []), "default_expanded": True},
        ]
        return ChatResult(answer=final_answer, trace=trace_payload, processing_time=None, memory_hits=exec_result.get("hit_count"))

    async def _chat_stream_react(self, *, job_id: Optional[str], message: str, scope: Dict[str, Any]):
        llm = LLMService()
        sys_prompt = self._react_system_prompt()
        yield {"type": "start", "content": "🧠 进入专家模式（ReAct≤3轮）", "metadata": {}}
        plan = self._detect_plan(message)
        if not plan.get("steps"):
            try:
                plan = await asyncio.wait_for(self._react_plan(llm, sys_prompt, message), timeout=5.0)
            except asyncio.TimeoutError:
                plan = {"steps": [{"tool": "timeline_summary", "args": {"query": message}}]}
        # 追加理解/策略/查询阶段事件
        try:
            import re as _re
            m = _re.search(r"(\d+)\s*(?:秒|s)\s*(?:到|-|~|—|–)\s*(\d+)\s*(?:秒|s)", message)
            time_hint = None
            if m:
                t1, t2 = int(m.group(1)), int(m.group(2))
                if t1 > t2:
                    t1, t2 = t2, t1
                time_hint = {"start": t1, "end": t2}
            yield {"type": "thinking", "content": "理解问题", "metadata": {"phase": "understand", "time_hint": time_hint, "query": message}}
        except Exception:
            pass
        # 规划/策略
        plan_str = str(plan)
        tools = [s.get("tool") for s in plan.get("steps", [])]
        yield {"type": "thinking", "content": f"规划: {plan_str}", "metadata": {"phase": "reasoning", "reasoning": f"计划: {plan_str}", "tools": tools}}
        yield {"type": "thinking", "content": "选择策略", "metadata": {"phase": "strategy", "strategy": ", ".join(filter(None, tools))}}
        # 查询参数预览
        try:
            preview_args = plan.get("steps", [])[0].get("args", {}) if plan.get("steps") else {}
            filt = {}
            if scope.get("memory_domain"):
                filt["memory_domain"] = scope.get("memory_domain")
            if scope.get("memory_scope"):
                filt["memory_scope"] = scope.get("memory_scope")
            if scope.get("run_id"):
                filt["run_id"] = scope.get("run_id")
            yield {"type": "thinking", "content": "生成查询", "metadata": {"phase": "query", "args": preview_args, "filters": filt}}
            yield {"type": "search", "content": "执行工具", "metadata": {"tools": tools, "args": preview_args}}
        except Exception:
            pass
        try:
            exec_result = await asyncio.wait_for(self._react_execute_plan(plan, scope), timeout=5.0)
        except asyncio.TimeoutError:
            exec_result = {"steps": [{"tool": "(timeout)", "error": "tool_execution_timeout"}], "hit_count": 0}
        # 构造顶层样本与步骤摘要，方便前端展示
        top_examples: list[dict] = []
        try:
            for st in (exec_result.get("steps") or []):
                if st.get("error"):
                    continue
                out = st.get("output") or {}
                if st.get("tool") == "timeline_summary":
                    evs = out.get("events") or []
                    for ev in evs[:3]:
                        top_examples.append({
                            "id": f"clip-{ev.get('clip')}" if ev.get('clip') is not None else ev.get('id'),
                            "content": ev.get("description"),
                            "time_range": ev.get("time_range"),
                        })
                elif st.get("tool") == "speech_search":
                    for u in (out.get("utterances") or [])[:3]:
                        top_examples.append({
                            "id": f"utter-{u.get('clip')}",
                            "content": u.get("text"),
                            "start": u.get("start"),
                            "end": u.get("end"),
                        })
                elif st.get("tool") == "object_search":
                    for item in (out.get("items") or [])[:2]:
                        for h in (item.get("hits") or [])[:2]:
                            top_examples.append({
                                "id": h.get("id") or h.get("label"),
                                "content": h.get("label") or h.get("name"),
                                "score": h.get("score"),
                            })
                elif st.get("tool") == "entity_event_anchor":
                    for tr in (out.get("triples") or [])[:3]:
                        trange = tr.get("time_range") or {}
                        top_examples.append({
                            "id": tr.get("entity"),
                            "content": f"{tr.get('entity')} {tr.get('action')}",
                            "time_range": f"[{trange.get('start')}–{trange.get('end')}]",
                        })
        except Exception:
            pass
        yield {"type": "search_result", "content": "工具执行完成", "metadata": {"hit_count": exec_result.get("hit_count"), "tools": tools, "steps": plan.get("steps", []), "top_examples": top_examples}}
        used_model = getattr(llm, "model", None)
        can_stream = (not getattr(self, "offline", False)) and getattr(llm, "available", False)
        if can_stream:
            # 流式生成，边出字边展示（避免长时间等待）
            import time as _time
            prompt = (
                "下面是根据你的问题执行的工具结果（JSON）：\n" + str(exec_result) + "\n"
                "请基于这些结果，用简洁中文回答用户问题；如涉及时间请给出时间范围；附上简要证据（不超过3条）。"
            )
            deadline = _time.time() + float(os.getenv("DEMO_AGENT_LLM_TIMEOUT", str(DEFAULT_DEMO_AGENT_LLM_TIMEOUT)))
            try:
                acc = []
                async for token in llm.generate_stream(prompt, context=""):
                    if token:
                        acc.append(token)
                        yield {"type": "executing", "content": token, "metadata": {"partial": True}}
                    if _time.time() > deadline:
                        break
                # 如果没有任何 token，到非流式路径补全
                if not acc:
                    try:
                        _to = float(os.getenv("DEMO_AGENT_LLM_TIMEOUT", str(DEFAULT_DEMO_AGENT_LLM_TIMEOUT)))
                        final_answer = await asyncio.wait_for(self._react_finalize(llm, message, exec_result), timeout=_to)
                        content_meta = {"model_used": used_model, "fallback": False}
                        try:
                            if time_hint:
                                content_meta["time_range"] = f"[{time_hint.get('start')}–{time_hint.get('end')}]s"
                        except Exception:
                            pass
                        yield {"type": "content", "content": final_answer, "metadata": content_meta}
                    except asyncio.TimeoutError:
                        final_answer = self._summarize_exec_result(exec_result, message)
                        content_meta = {"model_used": None, "fallback": True, "reason": "finalize_timeout"}
                        try:
                            if time_hint:
                                content_meta["time_range"] = f"[{time_hint.get('start')}–{time_hint.get('end')}]s"
                        except Exception:
                            pass
                        yield {"type": "content", "content": final_answer, "metadata": content_meta}
                else:
                    # 已经流出正文，发送结束元数据
                    content_meta = {"model_used": used_model, "fallback": False}
                    try:
                        if time_hint:
                            content_meta["time_range"] = f"[{time_hint.get('start')}–{time_hint.get('end')}]s"
                    except Exception:
                        pass
                    yield {"type": "content", "content": "", "metadata": content_meta}
            except Exception as e:
                # 流式失败：回退摘要
                final_answer = self._summarize_exec_result(exec_result, message)
                content_meta = {"model_used": None, "fallback": True, "reason": f"stream_error: {e}"}
                try:
                    if time_hint:
                        content_meta["time_range"] = f"[{time_hint.get('start')}–{time_hint.get('end')}]s"
                except Exception:
                    pass
                yield {"type": "content", "content": final_answer, "metadata": content_meta}
        else:
            # 非流式：保留原 finalize + 超时回退
            try:
                _to = float(os.getenv("DEMO_AGENT_LLM_TIMEOUT", str(DEFAULT_DEMO_AGENT_LLM_TIMEOUT)))
                final_answer = await asyncio.wait_for(self._react_finalize(llm, message, exec_result), timeout=_to)
                content_meta = {"model_used": used_model, "fallback": False}
                try:
                    if time_hint:
                        content_meta["time_range"] = f"[{time_hint.get('start')}–{time_hint.get('end')}]s"
                except Exception:
                    pass
                yield {"type": "content", "content": final_answer, "metadata": content_meta}
            except asyncio.TimeoutError:
                final_answer = self._summarize_exec_result(exec_result, message)
                content_meta = {"model_used": None, "fallback": True, "reason": "finalize_timeout"}
                try:
                    if time_hint:
                        content_meta["time_range"] = f"[{time_hint.get('start')}–{time_hint.get('end')}]s"
                except Exception:
                    pass
                yield {"type": "content", "content": final_answer, "metadata": content_meta}
        yield {"type": "complete", "content": "完成", "metadata": {"rounds": len(plan.get("steps", []))}}

    def _react_system_prompt(self) -> str:
        return (
            "你是专家模式的记忆检索 Agent，具备以下工具：\n"
            "1) timeline_summary(query?, start_time?, end_time?, max_segments?) → 返回按时间排序的情节事件（附时间/clip）\n"
            "2) object_search(objects[], scene?, query?) → 返回对象与场景的命中与关系（APPEARS_IN/LOCATED_IN/CO_OCCURS）\n"
            "3) speech_search(keywords[], speaker?) → 返回对话片段（text/start/end/clip）\n"
            "4) entity_event_anchor(entity, action?) → 返回人-事-时的锚定三元组\n"
            "检索与重排机制：向量召回 + BM25 + 图增强（时序/关系）+ 时新因子。\n"
            "请根据用户问题选择合适的工具，生成不超过3个步骤的计划。严格输出 JSON：{steps:[{tool:\"timeline_summary|object_search|speech_search|entity_event_anchor\", args:{...}}]}\n"
        )

    def _detect_plan(self, user_query: str) -> Dict[str, Any]:
        """
        规则优先的 ReAct 规划：
        - 时间段问题 → timeline_summary(start_time,end_time)
        - 对话/说话 → speech_search
        - 物体/场景/有哪些 → object_search
        - 人物+动作（男子/女孩/他/她 …）→ entity_event_anchor
        失败则返回空计划交给 LLM。
        """
        q = (user_query or "").strip()
        steps: list[dict] = []

        import re
        # 1) 时间范围：支持 “第100秒到600秒”、“100秒-600秒”、“100s~600s”等
        time_patterns = [
            r"(?:第)?\s*(\d+)\s*(?:秒|s)\s*(?:到|-|~|—|–)\s*(\d+)\s*(?:秒|s)",
            r"(\d+)\s*(?:到|-|~|—|–)\s*(\d+)\s*(?:秒|s)"
        ]
        for pat in time_patterns:
            m = re.search(pat, q)
            if m:
                try:
                    t1 = int(m.group(1))
                    t2 = int(m.group(2))
                    if t1 > t2:
                        t1, t2 = t2, t1
                    steps.append({
                        "tool": "timeline_summary",
                        "args": {"query": q, "start_time": t1, "end_time": t2, "max_segments": 100}
                    })
                    return {"steps": steps}
                except Exception:
                    pass

        # 2) 对话/说话相关
        dialog_kw = ["对话", "说了什么", "讲话", "说话", "谈话", "说", "聊天"]
        if any(k in q for k in dialog_kw):
            steps.append({"tool": "speech_search", "args": {"keywords": [q]}})
            # 补充一个 timeline_summary 以汇总上下文
            steps.append({"tool": "timeline_summary", "args": {"query": q, "max_segments": 50}})
            return {"steps": steps[:3]}

        # 3) 人物+动作：男子/女孩/他/她 + 动作词（优先级高于对象场景）
        person_kw = ["男子", "女孩", "女人", "男人", "他", "她", "人"]
        action_kw = ["做了", "做什么", "进入", "离开", "拿起", "说了", "坐下", "站起", "走向", "开始"]
        if any(pk in q for pk in person_kw) and any(ak in q for ak in action_kw):
            # 粗提取实体名：取第一个人物关键词前后词
            entity = None
            for pk in person_kw:
                if pk in q:
                    entity = pk
                    break
            steps.append({"tool": "entity_event_anchor", "args": {"entity": entity or "人物", "action": None, "time_hint": q}})
            steps.append({"tool": "timeline_summary", "args": {"query": q, "max_segments": 50}})
            return {"steps": steps[:3]}

        # 4) 物体/场景类：包含“有哪些/有什么/哪些物体/对象/场景/电视/沙发/客厅/厨房/卧室/餐具/门/窗/桌/椅”等
        obj_scene_kw = ["有哪些", "有什么", "哪些", "物体", "对象", "场景", "电视", "沙发", "客厅", "厨房", "卧室", "餐具", "门", "窗", "桌", "椅", "冰箱", "灶台", "茶几"]
        if any(k in q for k in obj_scene_kw):
            steps.append({"tool": "object_search", "args": {"query": q}})
            return {"steps": steps}

        return {"steps": []}

    async def _react_plan(self, llm: Any, sys_prompt: str, user_query: str) -> Dict[str, Any]:
        prompt = sys_prompt + f"\n用户问题：{user_query}\n只输出JSON，不要解释。"
        text = await llm.generate(prompt, context="")
        import json
        try:
            plan = json.loads(text)
            if not isinstance(plan, dict):
                raise ValueError("not a dict")
        except Exception:
            plan = {"steps": [{"tool": "timeline_summary", "args": {"query": user_query}}]}
        steps = [s for s in (plan.get("steps") or []) if isinstance(s, dict)][:3]
        return {"steps": steps}

    async def _react_execute_plan(self, plan: Dict[str, Any], scope: Dict[str, Any]) -> Dict[str, Any]:
        steps_out: list[dict] = []
        hit_count = 0
        filters: Dict[str, Any] = {}
        service = self.memory_service
        if service is None:
            return {
                "steps": [{"tool": "(global)", "error": "memory_service_unavailable"}],
                "hit_count": 0,
            }
        if scope.get("user_id"):
            filters["user_id"] = scope.get("user_id")
        if scope.get("memory_domain") is not None:
            filters["memory_domain"] = scope.get("memory_domain")
        if scope.get("run_id") is not None:
            filters["run_id"] = scope.get("run_id")
        if scope.get("memory_scope") is not None:
            filters["memory_scope"] = scope.get("memory_scope")
        for s in plan.get("steps", []):
            tool = str(s.get("tool") or "").strip()
            args = dict(s.get("args") or {})
            try:
                if tool == "timeline_summary":
                    res = await service.timeline_summary(
                        query=args.get("query"),
                        filters=self._as_filters(filters),
                        start_time=args.get("start_time"),
                        end_time=args.get("end_time"),
                        max_segments=int(args.get("max_segments") or 50),
                        include_semantic=True,
                    )
                    steps_out.append({"tool": tool, "output": res})
                    events = res.get("events")
                    if isinstance(events, list):
                        hit_count += len(events)
                    else:
                        try:
                            hit_count += int(res.get("segments") or 0)
                        except Exception:
                            hit_count += 0
                elif tool == "object_search":
                    res = await service.object_search(
                        objects=args.get("objects") or [],
                        scene=args.get("scene"),
                        query=args.get("query"),
                        filters=self._as_filters(filters),
                        modalities=args.get("modalities"),
                        graph_params=args.get("graph_params"),
                        topk=int(args.get("topk") or 20),
                    )
                    steps_out.append({"tool": tool, "output": res})
                    hit_count += sum(len((it.get("hits") or [])) for it in (res.get("items") or []))
                elif tool == "speech_search":
                    res = await service.speech_search(
                        keywords=args.get("keywords") or [],
                        speaker=args.get("speaker"),
                        filters=self._as_filters(filters),
                        time_range=args.get("time_range"),
                        topk=int(args.get("topk") or 20),
                    )
                    steps_out.append({"tool": tool, "output": res})
                    hit_count += len(res.get("utterances") or [])
                elif tool == "entity_event_anchor":
                    res = await service.entity_event_anchor(
                        entity=args.get("entity") or "",
                        action=args.get("action"),
                        time_hint=args.get("time_hint"),
                        filters=self._as_filters(filters),
                        graph_params=args.get("graph_params"),
                        topk=int(args.get("topk") or 20),
                    )
                    steps_out.append({"tool": tool, "output": res})
                    hit_count += len(res.get("triples") or [])
                else:
                    steps_out.append({"tool": tool or "unknown", "error": "unsupported_tool"})
            except Exception as e:
                steps_out.append({"tool": tool or "unknown", "error": str(e)})
        return {"steps": steps_out, "hit_count": hit_count}

    async def _react_finalize(self, llm: Any, user_query: str, exec_result: Dict[str, Any]) -> str:
        prompt = (
            "下面是根据你的问题执行的工具结果（JSON）：\n" + str(exec_result) + "\n"
            "请基于这些结果，用简洁中文回答用户问题；如涉及时间请给出时间范围；附上简要证据（不超过3条）。"
        )
        try:
            # 内部也做超时保护，避免直接调用该函数时挂起
            txt = await asyncio.wait_for(llm.generate(prompt, context=""), timeout=5.0)
            return txt.strip() or self._summarize_exec_result(exec_result, user_query)
        except Exception as e:
            # 回退到本地摘要，避免前端挂起
            return self._summarize_exec_result(exec_result, user_query)

    def _summarize_exec_result(self, exec_result: Dict[str, Any], user_query: str) -> str:
        """当 LLM 不可用时，根据工具结果生成可读答复。"""
        steps = exec_result.get("steps") or []
        if not steps:
            return "未检索到相关结果。"
        # 优先使用时间线
        for s in steps:
            if s.get("tool") == "timeline_summary" and isinstance(s.get("output"), dict):
                out = s["output"]
                events = out.get("events") or out.get("items")
                if not isinstance(events, list) or not events:
                    continue
                lines = []
                for ev in events[:6]:
                    rng = ev.get("time_range")
                    if not rng:
                        t0 = ev.get("start") or ev.get("timestamp") or ev.get("time")
                        t1 = ev.get("end") or ev.get("end_time")
                        if t0 is not None or t1 is not None:
                            rng = f"[{t0}–{t1}]"
                    desc = ev.get("description") or ev.get("text") or ev.get("summary") or ev.get("contents")
                    if isinstance(desc, list):
                        desc = ", ".join(map(str, desc))
                    lines.append(f"- {rng or ''} {desc}")
                if lines:
                    return "时间线摘要：\n" + "\n".join(lines)
        # 对话
        for s in steps:
            if s.get("tool") == "speech_search" and isinstance(s.get("output"), dict):
                utts = s["output"].get("utterances") or []
                lines = [f"- [{u.get('start')}–{u.get('end')}] {u.get('text')}" for u in utts[:6]]
                if lines:
                    return "检索到以下对话片段：\n" + "\n".join(lines)
        # 物体/场景
        for s in steps:
            if s.get("tool") == "object_search" and isinstance(s.get("output"), dict):
                items = s["output"].get("items") or []
                lines = []
                for it in items:
                    for h in (it.get("hits") or [])[:3]:
                        label = h.get("label") or h.get("name") or h.get("id")
                        score = h.get("score")
                        lines.append(f"- {label} (score={score})")
                if lines:
                    return "相关对象/场景：\n" + "\n".join(lines[:8])
        # 人-事-时
        for s in steps:
            if s.get("tool") == "entity_event_anchor" and isinstance(s.get("output"), dict):
                triples = s["output"].get("triples") or []
                lines = []
                for tr in triples[:6]:
                    e = tr.get("entity")
                    a = tr.get("action")
                    trange = tr.get("time_range") or {}
                    lines.append(f"- {e} {a} @ [{trange.get('start')}–{trange.get('end')}]")
                if lines:
                    return "锚定事件：\n" + "\n".join(lines)
        return "未检索到可用的结构化结果。"

    def _as_filters(self, fdict: Dict[str, Any]):
        try:
            from modules.memory.contracts.memory_models import SearchFilters
            return SearchFilters.model_validate(fdict)
        except Exception:
            return None
