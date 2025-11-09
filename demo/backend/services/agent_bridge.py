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
import json
import re
import asyncio
from dataclasses import dataclass
from typing import Any, Dict, Optional, List

# 导入FastMemoryAgent（快速模式）
from .fast_agent import FastMemoryAgent, create_fast_agent, AgentEvent, AgentEventType
from .fast_agent import LLMService
from demo.backend.config import (
    DEFAULT_DEMO_AGENT_OFFLINE,
    DEFAULT_DEMO_AGENT_LLM_TIMEOUT,
)


REACT_ALLOWED_TOOLS: tuple[str, ...] = (
    "timeline_summary",
    "speech_search",
    "object_search",
    "entity_event_anchor",
    "memory_search",
)


@dataclass
class ChatResult:
    answer: str
    trace: list[dict[str, Any]]
    processing_time: Optional[float] = None
    memory_hits: Optional[int] = None
    fallback: bool = False


@dataclass
class FinalAnswer:
    text: str
    fallback: bool = False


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

    # ------- 记忆域解析与对齐 ------
    def _default_memory_domain(self) -> str:
        """返回当前环境下的默认记忆域。

        规则：DEMO_DOMAIN 优先；否则 demo::<DEMO_ENV_TAG|local>
        """
        env_tag = os.getenv("DEMO_ENV_TAG", "local").strip() or "local"
        override = os.getenv("DEMO_DOMAIN", "").strip()
        return override or f"demo::{env_tag}"

    def _resolve_scope(self, scope: Optional[Dict[str, Any]]) -> Dict[str, Any]:
        """规范化/补全 scope：将 'demo_domain'/空值 解析为真实默认域。"""
        s: Dict[str, Any] = dict(scope or {})
        md = s.get("memory_domain")
        if md is None or str(md).strip() in ("", "demo_domain", "default"):
            s["memory_domain"] = self._default_memory_domain()
        return s

    def _ensure_online(self) -> None:
        if self.offline or not self.fast_agent or self.fast_agent.offline_mode:
            raise RuntimeError("AgentBridge 当前处于离线模式（缺少可用的 GLM 配置），无法执行真实推理")

    async def chat(
        self,
        *,
        job_id: Optional[str],
        message: str,
        scope: Optional[Dict[str, Any]] = None
    ) -> ChatResult:
        """同步聊天 - 快速响应版本"""
        scope = self._resolve_scope(scope)
        reasoning_expanded = bool(scope.get("show_reasoning")) if scope else False
        mode = str(scope.get("mode") or "fast") if scope else "fast"
        if mode == "react":
            return await self._chat_react(job_id=job_id, message=message, scope=scope or {}, reasoning_expanded=reasoning_expanded)
        self._ensure_online()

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
                memory_hits=result["memory_hits"],
                fallback=False,
            )

        except Exception as e:
            return ChatResult(
                answer=f"[error] {str(e)}",
                trace=[{"stage": "error", "message": str(e)}],
                processing_time=0.1,
                memory_hits=0,
                fallback=True,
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
        scope = self._resolve_scope(scope)
        reasoning_expanded = bool(scope.get("show_reasoning")) if scope else False

        mode = str(scope.get("mode") or "fast") if scope else "fast"
        # 专家模式（ReAct）
        if mode == "react":
            async for ev in self._chat_stream_react(job_id=job_id, message=message, scope=scope or {}):
                yield ev
            return

        self._ensure_online()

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
        scope = self._resolve_scope(scope)
        reasoning_expanded = bool(scope.get("show_reasoning")) if scope else False
        self._ensure_online()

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
            "default_memory_domain": self._default_memory_domain(),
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

    def _detect_plan(self, user_query: str) -> Optional[Dict[str, Any]]:
        """智能规则路由 - 为特定问题类型选择最佳工具"""
        query_lower = user_query.lower()

        # 人-事-时模式检测：人名 + 行为动词
        person_actions = [
            r'(?:face\.?\d+|第?\d+个?[人女男]|女孩|女子|男子|某人|他|她|他们|她们).*?(?:做了|在|去|拿|放|拿|站|坐|走|拿|拿|拿)',
        ]
        if any(re.search(pattern, query_lower) for pattern in person_actions):
            # 提取人名和行为
            entity_match = re.search(r'(face\.?\d+|[第]?\d+个?[人女男]|女孩|女子|男子|某人|他|她|他们|她们)', query_lower)
            action_match = re.search(r'(做了|在|去|拿|放|站|坐|走|看|说|拿|拿|整理|调整|拍摄|互动|观察|触摸)', query_lower)

            if entity_match and action_match:
                entity = entity_match.group(1)
                action = action_match.group(1)
                return {
                    "steps": [
                        {
                            "tool": "entity_event_anchor",
                            "args": {
                                "entity": entity,
                                "action": action,
                                "topk": 20
                            }
                        }
                    ],
                    "source": "heuristic_rule"
                }

        # 时间段查询：明确的时间范围
        time_patterns = [
            r'第?\d+秒.*?第?\d+秒',
            r'\d+:\d+.*?\d+:\d+',
            r'开始.*?结束',
            r'前\s*\d+秒',
            r'后\s*\d+秒',
            r'最后\s*\d+秒',
        ]
        if any(re.search(pattern, query_lower) for pattern in time_patterns):
            # 提取时间范围
            time_match = re.search(r'第?\s*(\d+)\s*秒.*?第?\s*(\d+)\s*秒', query_lower)
            if time_match:
                start_time, end_time = int(time_match.group(1)), int(time_match.group(2))
                return {
                    "steps": [
                        {
                            "tool": "timeline_summary",
                            "args": {
                                "start_time": start_time,
                                "end_time": end_time,
                                "query": user_query
                            }
                        }
                    ],
                    "source": "heuristic_rule"
                }

        # 物体/场景查询："有哪些"、"有什么"、"看见什么"
        object_patterns = [r'有哪些', r'有什么', r'看见.*?什么', r'有哪些.*?', r'有什么.*?']
        if any(re.search(pattern, query_lower) for pattern in object_patterns):
            # 提取物体名词
            objects = []
            common_objects = [r'人', r'物', r'家具', r'电视', r'沙发', r'手机', r'遥控器', r'气球', r'抱枕', r'桌子', r'椅子']
            for obj in common_objects:
                if obj in query_lower:
                    objects.append(obj)

            if objects:
                return {
                    "steps": [
                        {
                            "tool": "object_search",
                            "args": {
                                "objects": objects,
                                "query": user_query,
                                "topk": 15
                            }
                        }
                    ],
                    "source": "heuristic_rule"
                }

        # 对话/语音查询："说了什么"、"对话"
        speech_patterns = [r'说了', r'对话', r'聊天', r'交流', r'说话']
        if any(re.search(pattern, query_lower) for pattern in speech_patterns):
            # 提取关键词
            keywords = [w for w in re.findall(r'\w+', query_lower) if len(w) > 1 and w not in ['什么', '怎么', '如何', '哪些']]
            if keywords:
                return {
                    "steps": [
                        {
                            "tool": "speech_search",
                            "args": {
                                "keywords": keywords[:3],
                                "topk": 15
                            }
                        }
                    ],
                    "source": "heuristic_rule"
                }

        return None  # 未匹配规则，使用LLM规划
    async def _chat_react(self, *, job_id: Optional[str], message: str, scope: Dict[str, Any], reasoning_expanded: bool) -> ChatResult:
        self._ensure_online()
        llm = LLMService()
        sys_prompt = self._react_system_prompt()
        history: List[Dict[str, Any]] = []
        max_rounds = 3
        for round_idx in range(1, max_rounds + 1):
            plan = await self._react_plan_llm_only(
                llm=llm,
                sys_prompt=sys_prompt,
                user_query=message,
                round_index=round_idx,
                history_summary=self._build_history_summary(history),
                history_records=history,
            )
            exec_result = await asyncio.wait_for(self._react_execute_plan(plan, scope), timeout=10.0)
            summary = self._summarize_exec_result(exec_result, message)
            history.append({
                "round": round_idx,
                "plan": plan,
                "result": exec_result,
                "summary": summary,
            })
            should_stop = await self._react_should_stop(llm, message, history)
            if should_stop:
                break

        timeout = float(os.getenv("DEMO_AGENT_LLM_TIMEOUT", str(DEFAULT_DEMO_AGENT_LLM_TIMEOUT)))
        final_result = await asyncio.wait_for(self._react_finalize(llm, message, history), timeout=timeout)
        trace_payload = self._build_trace_payload(history, reasoning_expanded)
        total_hits = sum(item["result"].get("hit_count", 0) for item in history)
        return ChatResult(
            answer=final_result.text,
            trace=trace_payload,
            processing_time=None,
            memory_hits=total_hits,
            fallback=final_result.fallback,
        )

    async def _chat_stream_react(self, *, job_id: Optional[str], message: str, scope: Dict[str, Any]):
        self._ensure_online()
        llm = LLMService()
        sys_prompt = self._react_system_prompt()
        history: List[Dict[str, Any]] = []
        yield {"type": "start", "content": "🧠 进入专家模式（ReAct≤3轮）", "metadata": {}}
        max_rounds = 3
        for round_idx in range(1, max_rounds + 1):
            history_summary = self._build_history_summary(history)
            plan = await self._react_plan_llm_only(
                llm=llm,
                sys_prompt=sys_prompt,
                user_query=message,
                round_index=round_idx,
                history_summary=history_summary,
                history_records=history,
            )
            # 兼容 plan 为 dict/list 两种结构（用于展示规划步骤）
            _plan_steps = plan.get("steps", []) if isinstance(plan, dict) else (plan if isinstance(plan, list) else [])
            yield {
                "type": "thinking",
                "content": f"第{round_idx}轮规划完成",
                "metadata": {
                    "phase": "reasoning",
                    "round": round_idx,
                    "plan": _plan_steps,
                },
            }
            # 兼容 plan 为 dict/list 两种结构
            _steps = plan.get("steps", []) if isinstance(plan, dict) else (plan if isinstance(plan, list) else [])
            tools = []
            for s in _steps:
                if isinstance(s, dict):
                    tools.append(s.get("tool"))
                else:
                    tools.append(str(s))
            yield {
                "type": "search",
                "content": "执行工具",
                "metadata": {"round": round_idx, "tools": tools},
            }
            exec_result = await asyncio.wait_for(self._react_execute_plan(plan, scope), timeout=10.0)
            summary = self._summarize_exec_result(exec_result, message)
            record = {
                "round": round_idx,
                "plan": plan,
                "result": exec_result,
                "summary": summary,
            }
            history.append(record)
            top_examples = self._collect_top_examples(exec_result)
            _steps_meta = plan.get("steps", []) if isinstance(plan, dict) else (plan if isinstance(plan, list) else [])
            yield {
                "type": "search_result",
                "content": f"第{round_idx}轮工具完成",
                "metadata": {
                    "round": round_idx,
                    "hit_count": exec_result.get("hit_count"),
                    "steps": _steps_meta,
                    "top_examples": top_examples,
                    "summary": summary,
                },
            }
            should_stop = await self._react_should_stop(llm, message, history)
            # 获取reason（如果存在）
            stop_reason = history[-1].get("stop_reason", "") if history else ""
            decision_msg = (
                f"✅ 信息充分，准备生成最终回答" if should_stop
                else "🔄 继续下一轮检索以补充信息"
            )
            # 添加reason到消息中
            if stop_reason:
                decision_msg += f"\n原因: {stop_reason}"
            yield {
                "type": "thinking",
                "content": decision_msg,
                "metadata": {"phase": "reasoning", "round": round_idx, "should_stop": should_stop, "reason": stop_reason},
            }
            if should_stop:
                break

        timeout = float(os.getenv("DEMO_AGENT_LLM_TIMEOUT", str(DEFAULT_DEMO_AGENT_LLM_TIMEOUT)))
        try:
            final_result = await asyncio.wait_for(self._react_finalize(llm, message, history), timeout=timeout)
            final_answer = final_result.text
        except asyncio.TimeoutError:
            # 回退：使用执行结果的摘要作为最终回答
            fallback_summary = history[-1].get("summary") if history else "抱歉，本轮未检索到可用信息。"
            yield {"type": "content", "content": fallback_summary or "抱歉，生成超时。", "metadata": {"fallback": True, "reason": "timeout"}}
            yield {"type": "complete", "content": "完成", "metadata": {"rounds": len(history), "fallback": True}}
            return
        except Exception as e:
            # 回退：用摘要给出结果，避免报错中断
            fallback_summary = history[-1].get("summary") if history else "抱歉，本轮未检索到可用信息。"
            yield {"type": "content", "content": fallback_summary or f"抱歉，生成失败: {str(e)}", "metadata": {"fallback": True, "error": str(e), "type": type(e).__name__}}
            yield {"type": "complete", "content": "完成", "metadata": {"rounds": len(history), "fallback": True}}
            return

        fallback_used = getattr(final_result, "fallback", False)
        if not final_answer or not final_answer.strip():
            yield {"type": "error", "content": "❌ LLM返回空答案", "metadata": {"error": "empty_answer"}}
            return

        metadata = {
            "model_used": llm.model,
            "rounds": len(history),
            "fallback": fallback_used,
        }
        yield {"type": "content", "content": final_answer, "metadata": metadata}
        yield {"type": "complete", "content": "完成", "metadata": {"rounds": len(history)}}

    def _react_system_prompt(self) -> str:
        return (
            "系统角色：你是专家模式记忆检索 Agent，必须100%依赖真实工具结果，禁止编造。\n"
            "可用工具（返回 JSON steps≤3）：\n"
            "1) timeline_summary(query?, start_time, end_time, max_segments?, filters?) → 生成时间线摘要；\n"
            "2) speech_search(keywords[], speaker?, filters?, time_range?) → 检索对话片段；\n"
            "3) object_search(objects[], scene?, query?, filters?) → 检索画面中的对象/场景；\n"
            "4) entity_event_anchor(entity, action, time_hint?, filters?) → 锚定人物-行为-时间；\n"
            "5) memory_search(query, topk, filters?, expand_graph?) → 通用向量+图检索。\n"
            "输出规范：严格返回 JSON：{\"steps\":[{\"tool\": \"...\", \"args\": {...}}]}；不得返回文字描述。\n"
            "【强制要求】\n"
            "- timeline_summary 必须给出 start_time/end_time 数值（必须！）。若用户未提供时间，需依据语义推断：\n"
            "  * '开始/前'→start_time=0, end_time=60\n"
            "  * '最后/后'→start_time=540, end_time=600（假设视频600秒）\n"
            "  * '中间'→start_time=200, end_time=400\n"
            "  * '全部/整个'→start_time=0, end_time=600\n"
            "- speech_search 必须给出关键词数组（拆分人名、动作、主题），不得只传 query；\n"
            "- object_search 必须给出 objects 数组（提取实体名，如 电视/沙发/屏幕）；\n"
            "- entity_event_anchor 必须给出 entity 与 action，不能为空；\n"
            "- memory_search 必须包含 query 和 topk（默认10）。\n"
            "决策准则：时间段问题优先 timeline_summary；对话/说话问题提取关键词用于 speech_search；询问物体/场景必须列出 objects；人物+动作必须提取实体与行为，并优先使用 entity_event_anchor（例如 query 中出现 Face.* 或 “他/她做了什么”）。\n"
            "禁止重复：若上一轮某工具命中数=0，下一轮必须改用不同工具或明显不同的参数，不得继续用同一方案；只在确实获取到证据后才生成最终回答。"
        )

    def _build_history_summary(self, history: List[Dict[str, Any]]) -> str:
        if not history:
            return ""
        snippets = []
        for item in history:
            round_no = item.get("round")
            summary = item.get("summary") or ""
            plan_obj = item.get("plan")
            if isinstance(plan_obj, dict):
                steps = plan_obj.get("steps", [])
            elif isinstance(plan_obj, list):
                steps = plan_obj
            else:
                steps = []
            try:
                plan_steps = ", ".join((s.get("tool", "?") if isinstance(s, dict) else str(s)) for s in steps)
            except Exception:
                plan_steps = ""
            hit_count = item.get("result", {}).get("hit_count")
            snippets.append(f"第{round_no}轮: 工具={plan_steps or '无'} 命中={hit_count} 摘要={summary}")
        return "\n".join(snippets)

    def _build_plan_history_context(self, history: List[Dict[str, Any]]) -> str:
        if not history:
            return "[]"
        payload = []
        for item in history[-2:]:
            plan_obj = item.get("plan")
            if isinstance(plan_obj, dict):
                steps = plan_obj.get("steps", [])
            elif isinstance(plan_obj, list):
                steps = plan_obj
            else:
                steps = []
            payload.append({
                "round": item.get("round"),
                "hit_count": item.get("result", {}).get("hit_count"),
                "steps": steps,
                "summary": item.get("summary"),
            })
        return json.dumps(payload, ensure_ascii=False, indent=2)

    async def _react_plan_llm_only(
        self,
        *,
        llm: LLMService,
        sys_prompt: str,
        user_query: str,
        round_index: int,
        history_summary: str,
        history_records: Optional[List[Dict[str, Any]]] = None,
    ) -> Dict[str, Any]:
        history_block = history_summary or "暂无历史上下文。"
        history_ctx = self._build_plan_history_context(history_records or [])
        user_content = (
            f"当前轮次: {round_index}\n"
            f"用户问题: {user_query}\n"
            f"已有结果:\n{history_block}\n"
            f"最近两轮明细(JSON):\n{history_ctx}\n"
            "请输出 JSON：{\"steps\":[{\"tool\": \"timeline_summary\", \"args\": {\"start_time\": 0, \"end_time\": 600, \"query\": \"...\"}}]}\n"
            "【重要】若使用timeline_summary工具，必须提供start_time和end_time数值（单位：秒）\n"
            "【自检】如果已有结果显示某个工具命中=0，禁止在下一轮继续以相同参数调用该工具，必须改换其他更合适的工具或参数。\n"
            "不要添加任何文字解释，只返回JSON。"
        )
        response = await llm.complete([
            {"role": "system", "content": sys_prompt},
            {"role": "user", "content": user_content},
        ])
        # 容错：空响应或JSON解析失败时，回退到启发式或通用搜索
        if not response or not response.strip():
            heuristic = self._detect_plan(user_query)
            if heuristic:
                return heuristic
            return {"steps": [{"tool": "memory_search", "args": {"query": user_query, "topk": 10}}]}
        try:
            parsed = json.loads(response)
        except json.JSONDecodeError:
            heuristic = self._detect_plan(user_query)
            if heuristic:
                return heuristic
            return {"steps": [{"tool": "memory_search", "args": {"query": user_query, "topk": 10}}]}

        # 支持 LLM 直接返回 steps 列表
        if isinstance(parsed, list):
            plan_obj = {"steps": parsed}
        elif isinstance(parsed, dict):
            plan_obj = parsed
        else:
            plan_obj = {"steps": []}

        try:
            normalized_steps = self._validate_plan_steps(plan_obj, user_query)
            return {"steps": normalized_steps}
        except Exception:
            heuristic = self._detect_plan(user_query)
            if heuristic:
                return heuristic
            return {"steps": [{"tool": "memory_search", "args": {"query": user_query, "topk": 10}}]}

    def _validate_plan_steps(self, plan: Dict[str, Any], user_query: str) -> List[Dict[str, Any]]:
        raw_steps = plan.get("steps")
        if not isinstance(raw_steps, list) or not raw_steps:
            raise ValueError("LLM 没有返回 steps")
        normalized: List[Dict[str, Any]] = []
        for step in raw_steps[:3]:
            if not isinstance(step, dict):
                continue
            tool = str(step.get("tool") or "").strip()
            if tool not in REACT_ALLOWED_TOOLS:
                raise ValueError(f"不支持的工具: {tool}")
            args = step.get("args")
            if not isinstance(args, dict):
                raise ValueError("args 必须为对象")
            if tool == "timeline_summary":
                if "start_time" not in args or "end_time" not in args:
                    raise ValueError("timeline_summary 需要 start_time/end_time")
                args["start_time"] = float(args["start_time"])
                args["end_time"] = float(args["end_time"])
                if args["start_time"] > args["end_time"]:
                    args["start_time"], args["end_time"] = args["end_time"], args["start_time"]
                args.setdefault("query", user_query)
            elif tool == "speech_search":
                keywords = args.get("keywords")
                if not isinstance(keywords, list) or not keywords:
                    raise ValueError("speech_search 需要 keywords 列表")
                cleaned = [str(k).strip() for k in keywords if str(k).strip()]
                if not cleaned:
                    raise ValueError("speech_search 关键词为空")
                args["keywords"] = cleaned
            elif tool == "object_search":
                objects = args.get("objects")
                if not isinstance(objects, list) or not objects:
                    raise ValueError("object_search 需要 objects 列表")
                cleaned = [str(o).strip() for o in objects if str(o).strip()]
                if not cleaned:
                    raise ValueError("object_search objects 为空")
                args["objects"] = cleaned
            elif tool == "entity_event_anchor":
                entity = str(args.get("entity") or "").strip()
                action = str(args.get("action") or "").strip()
                if not entity or not action:
                    raise ValueError("entity_event_anchor 需要 entity 与 action")
                args["entity"] = entity
                args["action"] = action
            elif tool == "memory_search":
                query = str(args.get("query") or "").strip()
                if not query:
                    raise ValueError("memory_search 需要 query")
                args["query"] = query
                args["topk"] = int(args.get("topk") or 10)
            normalized.append({"tool": tool, "args": args})
        if not normalized:
            raise ValueError("无有效 steps")
        return normalized

    async def _react_should_stop(self, llm: LLMService, user_query: str, history: List[Dict[str, Any]]) -> bool:
        history_brief = []
        for item in history:
            plan_obj = item.get("plan") if isinstance(item, dict) else None
            if isinstance(plan_obj, dict):
                psteps = plan_obj.get("steps", [])
            elif isinstance(plan_obj, list):
                psteps = plan_obj
            else:
                psteps = []
            history_brief.append({
                "round": item.get("round") if isinstance(item, dict) else None,
                "plan": psteps,
                "summary": item.get("summary") if isinstance(item, dict) else None,
            })
        evaluation_prompt = (
            "你负责评估是否需要继续调用工具。"
            "输出 JSON：{\"decision\":\"YES|NO\",\"next_tool\":\"name 或 NONE\",\"reason\":\"简短说明\"}。"
            "YES 表示信息充分，可以生成最终答案；NO 表示需要继续。"
        )
        reply = await llm.complete([
            {"role": "system", "content": evaluation_prompt},
            {
                "role": "user",
                "content": f"用户问题: {user_query}\n已执行轮次: {json.dumps(history_brief, ensure_ascii=False)}",
            },
        ])
        if not reply or not reply.strip():
            return True
        try:
            parsed = json.loads(reply)
            decision = str(parsed.get("decision") or "").strip().upper()
            reason = str(parsed.get("reason") or "").strip()
            # 存储reason供前端展示
            if reason:
                # 将reason添加到最近一条历史记录中
                if history and len(history) > 0:
                    history[-1]["stop_reason"] = reason
        except json.JSONDecodeError:
            decision = reply.strip().upper()
        result = decision.startswith("YES")
        return result

    async def _react_finalize(self, llm: LLMService, user_query: str, history: List[Dict[str, Any]]) -> FinalAnswer:
        if not history:
            raise RuntimeError("ReAct流程未执行任何工具，无法生成答案")

        history_payload = self._build_history_payload_for_llm(history)

        final_prompt = (
            "你是专家模式记忆检索 Agent，请严格依据工具结果进行内容理解和复述。"
            "【强制要求】：\n"
            "1. 必须用自己的话重新组织和表达内容，禁止直接复制粘贴工具输出\n"
            "2. 理解和分析检索到的信息，提取关键要点\n"
            "3. 引用时间戳/片段编号作为依据\n"
            "4. 给出结构化的中文回答，包含：问题理解、主要发现、详细分析、结论\n"
            "5. 禁止臆测未出现在证据中的信息\n"
            "6. 禁止直接输出工具原始结果，必须经过理解和重新组织"
        )
        history_json = json.dumps(history_payload, ensure_ascii=False, indent=2)
        user_content = (
            f"用户问题: {user_query}\n"
            f"工具执行结果:\n{history_json}\n"
            "请仔细阅读和分析上述工具检索结果，用自己的话回答用户问题。\n"
            "【回答格式】：\n"
            "1. 问题理解：简要说明用户询问的核心问题\n"
            "2. 主要发现：总结检索到的关键信息点\n"
            "3. 详细分析：基于时间戳和证据内容进行深入分析\n"
            "4. 结论总结：给出明确答案\n"
            "【重要】：必须用自己的语言复述内容，绝对禁止直接复制工具输出的JSON或原始数据。"
        )

        try:
            result_text = (await llm.complete([
                {"role": "system", "content": final_prompt},
                {"role": "user", "content": user_content},
            ])).strip()
            if result_text:
                return FinalAnswer(text=result_text, fallback=False)
        except Exception:
            raise

        fallback_text = self._build_history_fallback_answer(history, user_query)
        if fallback_text:
            return FinalAnswer(text=fallback_text, fallback=True)
        raise RuntimeError("LLM 返回空答案，且无法根据工具结果生成回退回答")

    def _build_history_payload_for_llm(self, history: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
        payload: List[Dict[str, Any]] = []
        for item in history:
            steps = item.get("result", {}).get("steps", [])
            plan_obj = item.get("plan")
            if isinstance(plan_obj, dict):
                psteps = plan_obj.get("steps", [])
            elif isinstance(plan_obj, list):
                psteps = plan_obj
            else:
                psteps = []
            payload.append({
                "round": item.get("round"),
                "plan": psteps,
                "summary": item.get("summary"),
                "stop_reason": item.get("stop_reason"),
                "evidence": self._extract_key_facts_for_llm(steps),
            })
        return payload

    def _extract_key_facts_for_llm(self, steps: List[Dict[str, Any]], max_facts: int = 15) -> List[Dict[str, Any]]:
        facts: List[Dict[str, Any]] = []
        if not isinstance(steps, list):
            return facts
        for step in steps:
            if len(facts) >= max_facts:
                break
            tool = step.get("tool")
            if step.get("error"):
                facts.append({"type": "error", "tool": tool, "message": step.get("error")})
                continue
            output = step.get("output")
            # 类型安全检查：如果output不是dict，跳过
            if not isinstance(output, dict):
                continue
            if tool == "timeline_summary":
                events = output.get("events") or []
                for ev in events[:5]:
                    if not isinstance(ev, dict):
                        continue
                    desc = ev.get("description") or ev.get("text") or ev.get("summary") or ""
                    facts.append({
                        "type": "timeline_event",
                        "time_range": ev.get("time_range"),
                        "description": desc,
                    })
                    if len(facts) >= max_facts:
                        break
            elif tool == "speech_search":
                utterances = output.get("utterances") or []
                for utt in utterances[:4]:
                    if not isinstance(utt, dict):
                        continue
                    facts.append({
                        "type": "utterance",
                        "start": utt.get("start"),
                        "end": utt.get("end"),
                        "text": utt.get("text"),
                    })
                    if len(facts) >= max_facts:
                        break
            elif tool == "object_search":
                items = output.get("items") or []
                for item in items[:3]:
                    if not isinstance(item, dict):
                        continue
                    obj_label = item.get("object") or item.get("label")
                    for hit in (item.get("hits") or [])[:2]:
                        if not isinstance(hit, dict):
                            continue
                        facts.append({
                            "type": "object",
                            "object": obj_label or hit.get("label") or hit.get("name"),
                            "score": hit.get("score"),
                        })
                        if len(facts) >= max_facts:
                            break
                    if len(facts) >= max_facts:
                        break
            elif tool == "entity_event_anchor":
                triples = output.get("triples") or []
                for triple in triples[:5]:
                    if not isinstance(triple, dict):
                        continue
                    facts.append({
                        "type": "entity_event",
                        "entity": triple.get("entity"),
                        "action": triple.get("action"),
                        "time_range": triple.get("time_range"),
                    })
                    if len(facts) >= max_facts:
                        break
            elif tool == "memory_search":
                hits = output.get("hits") or []
                for hit in hits[:3]:
                    if not isinstance(hit, dict):
                        continue
                    entry = hit.get("entry") or {}
                    snippet = ""
                    contents = entry.get("contents")
                    if isinstance(contents, list) and contents:
                        snippet = str(contents[0])[:120]
                    elif isinstance(contents, str):
                        snippet = contents[:120]
                    elif entry.get("text"):
                        snippet = str(entry.get("text"))[:120]
                    snippet = snippet or str(hit.get("summary") or hit.get("text") or "")[:120]
                    facts.append({
                        "type": "memory_hit",
                        "score": hit.get("score"),
                        "text": snippet,
                    })
                    if len(facts) >= max_facts:
                        break
        return facts[:max_facts]

    def _build_history_fallback_answer(self, history: List[Dict[str, Any]], user_query: str) -> str:
        if not history:
            return ""
        lines: List[str] = []
        for record in history:
            summary = (record.get("summary") or "").strip()
            if summary:
                lines.append(f"第{record.get('round')}轮：{summary}")
        if lines:
            return "根据已执行的工具结果，初步结论如下：\n" + "\n".join(lines)
        try:
            last_exec = history[-1].get("result") or {}
            return self._summarize_exec_result(last_exec, user_query)
        except Exception:
            return ""

    def _collect_top_examples(self, exec_result: Dict[str, Any]) -> List[Dict[str, Any]]:
        examples: List[Dict[str, Any]] = []
        for step in exec_result.get("steps", []):
            if step.get("error"):
                continue
            output = step.get("output")
            # 类型安全检查：如果output不是dict，跳过
            if not isinstance(output, dict):
                continue
            out = output
            tool = step.get("tool")
            if tool == "timeline_summary":
                events = out.get("events") or []
                for ev in events[:10]:  # 显示更多样本
                    if not isinstance(ev, dict):
                        continue
                    examples.append({
                        "id": f"clip-{ev.get('clip')}" if ev.get('clip') is not None else ev.get("id"),
                        "content": ev.get("description"),
                        "time_range": ev.get("time_range"),
                    })
                # 添加总数量信息
                if len(events) > 10:
                    examples.append({
                        "id": "more",
                        "content": f"... 还有 {len(events) - 10} 个clip未显示",
                        "time_range": "展开查看全部",
                        "is_placeholder": True,
                        "total": len(events)
                    })
            elif tool == "speech_search":
                utterances = out.get("utterances") or []
                for utt in utterances[:10]:  # 显示更多样本
                    if not isinstance(utt, dict):
                        continue
                    examples.append({
                        "id": f"utter-{utt.get('clip')}",
                        "content": utt.get("text"),
                        "start": utt.get("start"),
                        "end": utt.get("end"),
                    })
                if len(utterances) > 10:
                    examples.append({
                        "id": "more",
                        "content": f"... 还有 {len(utterances) - 10} 个语音片段未显示",
                        "time_range": "展开查看全部",
                        "is_placeholder": True,
                        "total": len(utterances)
                    })
            elif tool == "object_search":
                items = out.get("items") or []
                for item in items[:5]:  # 显示更多项目
                    if not isinstance(item, dict):
                        continue
                    for hit in (item.get("hits") or [])[:5]:  # 每个项目更多命中
                        if not isinstance(hit, dict):
                            continue
                        examples.append({
                            "id": hit.get("id") or hit.get("label"),
                            "content": hit.get("label") or hit.get("name"),
                            "score": hit.get("score"),
                        })
                total_hits = sum(len((it.get("hits") or [])) for it in items)
                if total_hits > 25:
                    examples.append({
                        "id": "more",
                        "content": f"... 还有 {total_hits - 25} 个对象未显示",
                        "time_range": "展开查看全部",
                        "is_placeholder": True,
                        "total": total_hits
                    })
            elif tool == "entity_event_anchor":
                triples = out.get("triples") or []
                for triple in triples[:10]:  # 显示更多样本
                    if not isinstance(triple, dict):
                        continue
                    trange = triple.get("time_range") or {}
                    examples.append({
                        "id": triple.get("entity"),
                        "content": f"{triple.get('entity')} {triple.get('action')}",
                        "time_range": f"[{trange.get('start')}–{trange.get('end')}]",
                    })
                if len(triples) > 10:
                    examples.append({
                        "id": "more",
                        "content": f"... 还有 {len(triples) - 10} 个事件未显示",
                        "time_range": "展开查看全部",
                        "is_placeholder": True,
                        "total": len(triples)
                    })
        return examples

    def _build_trace_payload(self, history: List[Dict[str, Any]], reasoning_expanded: bool) -> List[Dict[str, Any]]:
        trace: List[Dict[str, Any]] = []
        for record in history:
            plan_obj = record.get("plan")
            if isinstance(plan_obj, dict):
                plan_steps = plan_obj.get("steps", [])
            elif isinstance(plan_obj, list):
                plan_steps = plan_obj
            else:
                plan_steps = []
            steps_executed = []
            try:
                steps_executed = record.get("result", {}).get("steps", [])
            except Exception:
                steps_executed = []
            trace.append({
                "stage": f"react_round_{record.get('round')}",
                "steps": steps_executed,
                "metadata": {
                    "round": record.get("round"),
                    "plan": plan_steps,
                    "summary": record.get("summary"),
                },
                "default_expanded": reasoning_expanded,
            })
        return trace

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

        raw_steps: Any
        if isinstance(plan, dict):
            raw_steps = plan.get("steps", [])
        else:
            raw_steps = plan
        if not isinstance(raw_steps, list):
            return {
                "steps": [{"tool": "(global)", "error": "invalid_plan_structure"}],
                "hit_count": 0,
            }

        for step_cfg in raw_steps:
            tool = str(step_cfg.get("tool") or "").strip()
            args = dict(step_cfg.get("args") or {})
            try:
                output = await self._execute_single_tool(service=service, tool=tool, args=args, scope_filters=filters)
                steps_out.append({"tool": tool, "output": output})
                hit_count += self._count_hits(tool, output)

                # Fallback：针对 timeline_summary 命中为 0 的情况，自动放宽时间窗口或退化为 memory_search
                if tool == "timeline_summary":
                    try:
                        ts_hits = self._count_hits(tool, output)
                    except Exception:
                        ts_hits = 0
                    # 放宽时间窗口重试
                    if ts_hits == 0:
                        broaden_args = dict(args)
                        broaden_args.pop("start_time", None)
                        broaden_args.pop("end_time", None)
                        try:
                            out2 = await self._execute_single_tool(
                                service=service, tool="timeline_summary", args=broaden_args, scope_filters=filters
                            )
                            steps_out.append({
                                "tool": "timeline_summary",
                                "output": {**out2, "_fallback": {"strategy": "broaden_time"}},
                            })
                            ts2 = self._count_hits("timeline_summary", out2)
                            hit_count += ts2
                            ts_hits = ts2
                        except Exception:
                            ts_hits = 0
                    # 若仍然 0，则追加一次通用 memory_search 兜底
                    if ts_hits == 0:
                        try:
                            ms_args = {"query": args.get("query") or "", "topk": 10, "expand_graph": True}
                            out3 = await self._execute_single_tool(
                                service=service, tool="memory_search", args=ms_args, scope_filters=filters
                            )
                            steps_out.append({"tool": "memory_search", "output": out3, "_note": "fallback"})
                            hit_count += self._count_hits("memory_search", out3)
                        except Exception:
                            pass
            except Exception as exc:
                steps_out.append({"tool": tool or "unknown", "error": str(exc)})
        return {"steps": steps_out, "hit_count": hit_count}

    async def _execute_single_tool(self, *, service, tool: str, args: Dict[str, Any], scope_filters: Dict[str, Any]) -> Dict[str, Any]:
        filters = self._as_filters(scope_filters)
        if tool == "timeline_summary":
            res = await service.timeline_summary(
                query=args.get("query"),
                filters=filters,
                start_time=args.get("start_time"),
                end_time=args.get("end_time"),
                max_segments=int(args.get("max_segments") or 50),
                include_semantic=True,
            )
            return self._normalize_tool_output(tool, res)
        if tool == "object_search":
            res = await service.object_search(
                objects=args.get("objects") or [],
                scene=args.get("scene"),
                query=args.get("query"),
                filters=filters,
                modalities=args.get("modalities"),
                graph_params=args.get("graph_params"),
                topk=int(args.get("topk") or 20),
            )
            return self._normalize_tool_output(tool, res)
        if tool == "speech_search":
            res = await service.speech_search(
                keywords=args.get("keywords") or [],
                speaker=args.get("speaker"),
                filters=filters,
                time_range=args.get("time_range"),
                topk=int(args.get("topk") or 20),
            )
            return self._normalize_tool_output(tool, res)
        if tool == "entity_event_anchor":
            res = await service.entity_event_anchor(
                entity=args.get("entity") or "",
                action=args.get("action"),
                time_hint=args.get("time_hint"),
                filters=filters,
                graph_params=args.get("graph_params"),
                topk=int(args.get("topk") or 20),
            )
            return self._normalize_tool_output(tool, res)
        if tool == "memory_search":
            merged_filters = dict(scope_filters)
            if isinstance(args.get("filters"), dict):
                merged_filters.update(args["filters"])
            search_result = await service.search(
                args.get("query") or "",
                topk=int(args.get("topk") or 10),
                filters=self._as_filters(merged_filters),
                expand_graph=bool(args.get("expand_graph", True)),
                threshold=args.get("threshold"),
            )
            try:
                output = search_result.model_dump()
            except Exception:
                output = {"hits": getattr(search_result, "hits", [])}
            return self._normalize_tool_output(tool, output)
        raise ValueError(f"unsupported_tool: {tool}")

    def _normalize_tool_output(self, tool: str, res: Any) -> Dict[str, Any]:
        """将工具返回值统一规整为 dict，避免上层处理分支爆炸。"""
        try:
            if hasattr(res, "model_dump"):
                return res.model_dump()
            if isinstance(res, dict):
                return res
            # 常见列表/元组结果：包装为 items
            if isinstance(res, (list, tuple)):
                return {"items": list(res)}
            # 其他可序列化对象
            return {"value": res}
        except Exception:
            try:
                return json.loads(json.dumps(res, ensure_ascii=False))  # 尝试序列化后再解析
            except Exception:
                return {"value": str(res)}

    def _count_hits(self, tool: str, output: Dict[str, Any]) -> int:
        if not isinstance(output, dict):
            return 0
        if tool == "timeline_summary":
            events = output.get("events")
            if isinstance(events, list):
                return len(events)
            try:
                segments = output.get("segments")
                return int(segments) if segments is not None else 0
            except Exception:
                return 0
        if tool == "object_search":
            items = output.get("items") or []
            return sum(len((it.get("hits") or [])) for it in items if isinstance(it, dict))
        if tool == "speech_search":
            utterances = output.get("utterances") or []
            return len(utterances)
        if tool == "entity_event_anchor":
            triples = output.get("triples") or []
            return len(triples)
        if tool == "memory_search":
            hits = output.get("hits") or []
            return len(hits)
        return 0

    def _summarize_exec_result(self, exec_result: Dict[str, Any], user_query: str) -> str:
        """当 LLM 不可用时，根据工具结果生成可读答复。"""
        steps = exec_result.get("steps") or []
        if not steps:
            return "未检索到相关结果。"
        # 优先使用时间线
        for s in steps:
            if s.get("tool") == "timeline_summary":
                output = s.get("output")
                if not isinstance(output, dict):
                    continue
                events = output.get("events") or output.get("items")
                if not isinstance(events, list) or not events:
                    continue
                lines = []
                for ev in events[:6]:
                    if not isinstance(ev, dict):
                        continue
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
            if s.get("tool") == "speech_search":
                output = s.get("output")
                if not isinstance(output, dict):
                    continue
                utts = output.get("utterances") or []
                lines = []
                for u in utts[:6]:
                    if not isinstance(u, dict):
                        continue
                    lines.append(f"- [{u.get('start')}–{u.get('end')}] {u.get('text')}")
                if lines:
                    return "检索到以下对话片段：\n" + "\n".join(lines)
        # 物体/场景
        for s in steps:
            if s.get("tool") == "object_search":
                output = s.get("output")
                if not isinstance(output, dict):
                    continue
                items = output.get("items") or []
                lines = []
                for it in items:
                    if not isinstance(it, dict):
                        continue
                    for h in (it.get("hits") or [])[:3]:
                        if not isinstance(h, dict):
                            continue
                        label = h.get("label") or h.get("name") or h.get("id")
                        score = h.get("score")
                        lines.append(f"- {label} (score={score})")
                if lines:
                    return "相关对象/场景：\n" + "\n".join(lines[:8])
        # 人-事-时
        for s in steps:
            if s.get("tool") == "entity_event_anchor":
                output = s.get("output")
                if not isinstance(output, dict):
                    continue
                triples = output.get("triples") or []
                lines = []
                for tr in triples[:6]:
                    if not isinstance(tr, dict):
                        continue
                    e = tr.get("entity")
                    a = tr.get("action")
                    trange = tr.get("time_range") or {}
                    lines.append(f"- {e} {a} @ [{trange.get('start')}–{trange.get('end')}]")
                if lines:
                    return "锚定事件：\n" + "\n".join(lines)
        # 通用记忆搜索
        for s in steps:
            if s.get("tool") == "memory_search":
                output = s.get("output")
                if not isinstance(output, dict):
                    continue
                hits = output.get("hits") or []
                lines = []
                for hit in hits[:5]:
                    if not isinstance(hit, dict):
                        continue
                    score = hit.get("score")
                    entry = hit.get("entry") or {}
                    text = ""
                    if isinstance(entry, dict):
                        contents = entry.get("contents") or entry.get("content") or []
                        if isinstance(contents, list) and contents:
                            text = str(contents[0])[:100]
                        elif isinstance(contents, str):
                            text = contents[:100]
                        elif entry.get("text"):
                            text = str(entry.get("text"))[:100]
                    text = text or str(hit.get("text") or hit.get("summary") or "")[:100]
                    lines.append(f"- score={score} {text}")
                if lines:
                    return "通用记忆检索结果：\n" + "\n".join(lines)
        return "未检索到可用的结构化结果。"

    def _as_filters(self, fdict: Dict[str, Any]):
        try:
            from modules.memory.contracts.memory_models import SearchFilters
            return SearchFilters.model_validate(fdict)
        except Exception:
            return None
