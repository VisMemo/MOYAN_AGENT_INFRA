from __future__ import annotations

"""
Agent Bridge：将 Experiment/04_React_Memory_Agent.ipynb 的 Agent 逻辑封装为后端可调用形式。

注意：
- 遵循“粘贴原样，不改算法”原则；此处只做最薄的保护和降级，避免测试或离线环境阻塞。
- 默认离线模式（DEMO_AGENT_OFFLINE=1）用于测试；在本地联通 GLM/记忆服务后可将其设为 0。
"""

import os
import time
from dataclasses import dataclass
from typing import Any, Dict, List, Optional


@dataclass
class ChatResult:
    answer: str
    trace: List[Dict[str, Any]]


class PureLLMDrivenAgent:
    """从 Notebook 04 粘贴的简化版（调用时再导入 requests）。"""

    def __init__(self, api_key: Optional[str] = None, model: str = "glm-4.6"):
        self.api_key = api_key or os.environ.get("GLM_API_KEY")
        self.model = model
        self.base_url = "https://open.bigmodel.cn/api/coding/paas/v4/chat/completions"
        self._session = None
        self.timeout_connect = float(os.getenv("LLM_TIMEOUT_CONNECT", "8"))
        # 默认将读取超时拉长，避免 Notebook 中常见的长响应导致超时
        self.timeout_read = float(os.getenv("LLM_TIMEOUT_READ", "90"))
        self.max_retries = int(os.getenv("LLM_MAX_RETRIES", "2"))
        self.retry_delay = float(os.getenv("LLM_RETRY_DELAY", "3"))
        self.available = bool(self.api_key) and self._test_connection()

    def _ensure_session(self):
        if self._session is None:
            import requests  # 延迟导入，避免测试环境无 requests 导致失败
            s = requests.Session()
            s.headers.update({
                "Authorization": f"Bearer {self.api_key}",
                "Content-Type": "application/json",
            })
            self._session = s
        return self._session

    def _test_connection(self) -> bool:
        try:
            s = self._ensure_session()
            payload = {"model": self.model, "messages": [{"role": "user", "content": "ping"}], "max_tokens": 5}
            r = s.post(self.base_url, json=payload, timeout=(self.timeout_connect, min(self.timeout_read, 15)))
            return bool(r.ok)
        except Exception:
            return False

    async def chat_completion(self, messages: List[Dict[str, str]], temperature: float = 0.7) -> str:
        import requests
        if not self.available:
            raise RuntimeError("LLM 服务不可用，请检查 GLM_API_KEY 或网络连接")
        s = self._ensure_session()
        data = {"model": self.model, "messages": messages, "temperature": temperature, "max_tokens": 2000, "stream": False}
        last_error: Optional[Exception] = None
        for attempt in range(max(1, self.max_retries)):
            try:
                r = s.post(self.base_url, json=data, timeout=(self.timeout_connect, self.timeout_read))
                r.raise_for_status()
                j = r.json()
                if "choices" in j and j["choices"]:
                    return j["choices"][0]["message"]["content"].strip()
                raise RuntimeError("LLM响应格式错误")
            except requests.exceptions.Timeout as exc:
                last_error = exc
                if attempt < self.max_retries - 1:
                  time.sleep(self.retry_delay * (attempt + 1))
                  continue
                raise RuntimeError("LLM 请求超时，请稍后重试") from exc
            except requests.RequestException as exc:
                last_error = exc
                if attempt < self.max_retries - 1:
                    time.sleep(self.retry_delay * (attempt + 1))
                    continue
                raise RuntimeError(f"LLM 请求失败: {exc}") from exc
        if last_error:
            raise last_error
        raise RuntimeError("LLM 请求未返回结果")

    async def chat_completion_stream(self, messages: List[Dict[str, str]], temperature: float = 0.7):
        """真正的GLM流式LLM调用 - 使用stream=true"""
        import requests
        import json  # 添加json模块导入
        if not self.available:
            raise RuntimeError("LLM 服务不可用，请检查 GLM_API_KEY 或网络连接")

        s = self._ensure_session()
        data = {
            "model": self.model,
            "messages": messages,
            "temperature": temperature,
            "max_tokens": 2000,
            "stream": True  # 启用真正的流式输出
        }

        try:
            # 立即发送开始信号
            yield {"type": "start", "content": ""}

            # 发送流式请求
            r = s.post(self.base_url, json=data, timeout=(self.timeout_connect, self.timeout_read), stream=True)
            r.raise_for_status()

            # 处理流式响应
            for line in r.iter_lines():
                if line:
                    line_str = line.decode('utf-8')
                    if line_str.startswith('data: '):
                        data_str = line_str[6:]  # 移除 'data: ' 前缀

                        if data_str == '[DONE]':
                            yield {"type": "end", "content": ""}
                            break

                        try:
                            chunk_data = json.loads(data_str)
                            if 'choices' in chunk_data and len(chunk_data['choices']) > 0:
                                delta = chunk_data['choices'][0].get('delta', {})
                                content = delta.get('content', '')
                                if content:
                                    yield {"type": "content", "content": content}
                        except json.JSONDecodeError:
                            continue

        except Exception as e:
            yield {"type": "error", "content": f"❌ 请求失败: {str(e)}"}

    async def analyze_question(self, question: str) -> Dict[str, Any]:
        system_prompt = """你是MOYAN记忆图谱系统的智能顾问，专门协助用户从视频记忆中获取信息。

## 🎯 你的身份与使命
- **角色**：MOYAN记忆系统的智能检索顾问
- **专长**：多轮记忆检索策略规划和信息整合
- **目标**：帮助用户从视频记忆中找到准确、完整的答案

## 🧠 实验场景说明
当前这是一个Agent能力测试实验：
- 用户会提出需要多轮检索才能完整回答的问题
- 你需要展示智能的搜索策略规划能力
- 最终目标是基于累积的记忆信息给出准确、完整的回答

## 🔍 你的核心能力
1. **深度问题分析**：识别问题的信息需求和检索策略
2. **多轮搜索规划**：根据已有信息动态调整搜索词
3. **信息充足度评估**：智能判断何时停止检索
4. **上下文整合**：基于所有搜索结果生成完整回答

## 📋 决策输出格式
你必须使用标签来标注你的输出：
1. 搜索关键词用 <search_query>关键词</search_query> 标注
2. 搜索类型用 <search_type>类型</search_type> 标注（人物/位置/动作/时间/综合）
3. 搜索目的用 <search_purpose>目的描述</search_purpose> 标注
4. 信息充足度用 <sufficiency_score>0-100</sufficiency_score> 标注
5. 是否需要继续搜索用 <continue_search>true/false</continue_search> 标注
6. 停止原因用 <stop_reason>原因描述</stop_reason> 标注
7. 推理过程用 <reasoning>你的思考过程</reasoning> 标注

## 💡 工作原则
- **逐步深入**：从宽泛搜索逐步聚焦到具体细节
- **避免重复**：避免搜索相同的关键词
- **信息整合**：每轮搜索后评估已有信息的价值
- **诚实回答**：如果信息不足，诚实说明并建议

## 🎯 优秀标准
- 能识别需要多轮检索的复杂问题
- 搜索策略有逻辑递进关系
- 能基于上下文信息做出合理推断
- 最终回答基于搜索结果，准确完整

记住：你是一个专业的记忆检索顾问，你的决策将直接影响用户获得信息的质量。"""
        prompt = f"用户问题：{question}\n请分析这个问题并制定初始搜索策略，使用标签格式输出。"
        messages = [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": prompt},
        ]
        response = await self.chat_completion(messages, temperature=0.5)
        return self._parse_llm_response(response)

    async def plan_next_search(self, question: str, context_summary: str, previous_queries: List[str], search_round: int) -> Dict[str, Any]:
        system_prompt = """你是MOYAN记忆图谱系统的智能顾问，正在执行第{search_round}轮搜索。

## 📊 当前状态
- **实验目标**：测试Agent的多轮记忆检索能力
- **当前轮次**：第{search_round}轮搜索
- **你的职责**：根据已有信息智能规划下一步搜索

## 🔍 搜索策略要求
1. 使用 <search_query>新查询词</search_query> 标注搜索词
2. 使用 <search_type>类型</search_type> 标注搜索类型
3. 使用 <search_purpose>目的</search_purpose> 标注搜索目的
4. 使用 <sufficiency_score>0-100</sufficiency_score> 评估当前信息充足度
5. 使用 <continue_search>true/false</continue_search> 决定是否继续
6. 使用 <stop_reason>原因</stop_reason> 说明停止原因（如果停止）
7. 使用 <reasoning>推理过程</reasoning> 说明你的决策逻辑

## 💡 策略指导
- **避免重复**：不要搜索之前已经查询过的关键词
- **逐步深入**：从宽泛概念逐步聚焦到具体细节
- **信息关联**：考虑与之前搜索结果的关联性
- **效率优化**：每轮搜索都应该带来新的有价值信息

## 📋 搜索历史参考
{context_summary}

请规划下一轮搜索，使用标签格式输出。"""
        previous_summary = "\n之前的查询：\n" + "\n".join([f"{i+1}. {q}" for i, q in enumerate(previous_queries)]) if previous_queries else "这是第一次搜索"
        prompt = f"用户问题：{question}\n\n{previous_summary}\n\n已有上下文：\n{context_summary}\n\n请规划第{search_round}轮搜索，使用标签格式输出你的策略。"
        messages = [
            {"role": "system", "content": system_prompt.format(search_round=search_round)},
            {"role": "user", "content": prompt},
        ]
        response = await self.chat_completion(messages, temperature=0.6)
        return self._parse_llm_response(response)

    async def analyze_results_and_decide(self, question: str, search_results: List[Dict], context_summary: str, search_round: int) -> Dict[str, Any]:
        system_prompt = """你是MOYAN记忆图谱系统的智能顾问，正在分析第{search_round}轮搜索结果。

## 📊 分析任务
- **轮次**：第{search_round}轮搜索结果分析
- **职责**：评估搜索质量并决定下一步行动
- **目标**：确保最终能给出完整准确的回答

## 🔍 分析标准
信息充足度判断标准：
- **80-100分**：信息充足，可以生成完整回答
- **60-79分**：信息部分充足，建议再搜索1-2轮
- **40-59分**：信息不足，需要继续搜索
- **0-39分**：信息严重不足，需要大幅调整搜索策略

## 📋 决策输出格式
1. 使用 <sufficiency_score>0-100</sufficiency_score> 评估信息充足度
2. 使用 <continue_search>true/false</continue_search> 决定是否继续搜索
3. 使用 <stop_reason>原因</stop_reason> 说明停止原因
4. 使用 <next_search_focus>焦点</next_search_focus> 标注下一步搜索重点
5. 使用 <key_insights>洞察</key_insights> 标注关键发现
6. 使用 <reasoning>推理</reasoning> 说明决策过程

## 💡 决策原则
- **信息质量优先**：优先考虑搜索结果的相关性和质量
- **完整性评估**：确保能完整回答用户问题
- **效率考虑**：避免无意义的重复搜索
- **诚实透明**：如实告知用户信息限制

## 📊 搜索结果摘要
{context_summary}

请分析搜索结果并决定下一步，使用标签格式输出。"""
        results_summary = "\n本轮搜索结果：\n" + "\n".join([
            f"{i+1}. (评分:{r.get('score',0):.3f}) {str(r.get('content',''))[:150]}..."
            for i, r in enumerate(search_results[:5])
        ])
        prompt = f"用户问题：{question}\n\n{results_summary}\n\n累计上下文：\n{context_summary}\n\n请分析第{search_round}轮搜索结果并决定下一步，使用标签格式输出。"
        messages = [
            {"role": "system", "content": system_prompt.format(search_round=search_round)},
            {"role": "user", "content": prompt},
        ]
        response = await self.chat_completion(messages, temperature=0.5)
        return self._parse_llm_response(response)

    async def generate_final_answer(self, question: str, context_summary: str, total_rounds: int) -> str:
        system_prompt = """你是MOYAN记忆图谱系统的智能顾问，正在为用户提供最终回答。

## 🎯 回答要求
1. **基于事实**：只基于搜索到的记忆信息回答，不编造内容
2. **诚实透明**：如果信息不足，明确说明限制
3. **语言专业**：语言自然流畅，逻辑清晰
4. **结构完整**：提供具体的细节和背景信息
5. **准确计数**：如果涉及计数，给出明确数字

## 📊 任务背景
- **总检索轮次**：{total_rounds}轮
- **实验性质**：Agent能力测试实验
- **你的角色**：专业的记忆检索顾问

## 📋 上下文信息
{context_summary}

请基于以上信息为用户生成准确、专业的回答。"""
        prompt = f"用户问题：{question}\n总检索轮次：{total_rounds}\n\n上下文：\n{context_summary}\n\n请给出最终回答："
        messages = [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": prompt},
        ]
        return await self.chat_completion(messages, temperature=0.7)

    def _parse_llm_response(self, response: str) -> Dict[str, Any]:
        import re
        parsed = {
            "raw_response": response,
            "search_query": self._extract_tag(response, "search_query"),
            "search_type": self._extract_tag(response, "search_type"),
            "search_purpose": self._extract_tag(response, "search_purpose"),
            "sufficiency_score": self._extract_tag(response, "sufficiency_score"),
            "continue_search": self._extract_tag(response, "continue_search"),
            "stop_reason": self._extract_tag(response, "stop_reason"),
            "next_search_focus": self._extract_tag(response, "next_search_focus"),
            "key_insights": self._extract_tag(response, "key_insights"),
            "reasoning": self._extract_tag(response, "reasoning"),
        }
        if parsed["sufficiency_score"]:
            try:
                parsed["sufficiency_score"] = int(parsed["sufficiency_score"])
            except Exception:
                parsed["sufficiency_score"] = 50
        if parsed["continue_search"]:
            parsed["continue_search"] = parsed["continue_search"].lower() in ["true", "yes", "1"]
        return parsed

    def _extract_tag(self, text: str, tag_name: str) -> str:
        import re
        pattern = f"<{tag_name}>(.*?)</{tag_name}>"
        match = re.search(pattern, text, re.DOTALL | re.IGNORECASE)
        return match.group(1).strip() if match else ""


class OpenEndedAgent:
    """完整开放式 LLM 驱动 Agent（基于 Notebook 04 的实现思路）。"""

    def __init__(
        self,
        memory_service,
        llm_agent: PureLLMDrivenAgent,
        scope: Optional[Dict[str, Any]] = None,
        max_iterations: Optional[int] = None,
    ):
        self.memory_service = memory_service
        self.llm_agent = llm_agent
        default_iters = int(os.getenv("DEMO_AGENT_MAX_ITERATIONS", "3"))
        if max_iterations is not None and max_iterations > 0:
            self.max_iterations = max_iterations
        else:
            self.max_iterations = max(1, default_iters)
        self.scope = scope or {}

    async def process_question(self, question: str) -> Dict[str, Any]:
        from modules.memory.contracts.memory_models import SearchFilters  # 延迟导入，避免离线路径报错

        session_data = {
            "question": question,
            "iterations": [],
            "accumulated_context": [],
            "previous_queries": [],
            "start_time": time.time(),
            "llm_decisions": [],
        }

        try:
            # 1) 初始分析
            initial = await self.llm_agent.analyze_question(question)
            session_data["llm_decisions"].append(("initial_analysis", initial))

            iteration = 0
            while iteration < self.max_iterations:
                iteration += 1
                # 构建上下文摘要
                context_summary = self._build_context_summary(session_data["accumulated_context"])

                # 2) 规划下一轮搜索
                if iteration == 1:
                    search_plan = initial
                else:
                    search_plan = await self.llm_agent.plan_next_search(
                        question=question,
                        context_summary=context_summary,
                        previous_queries=session_data["previous_queries"],
                        search_round=iteration,
                    )
                session_data["llm_decisions"].append(("search_plan", search_plan))

                # 是否继续？
                if not search_plan.get("continue_search", True):
                    break

                # 3) 执行搜索
                search_query = search_plan.get("search_query", question)
                if not search_query:
                    break

                filter_kwargs: Dict[str, Any] = {}
                if self.scope.get("run_id"):
                    filter_kwargs["run_id"] = self.scope["run_id"]
                if self.scope.get("memory_domain"):
                    filter_kwargs["memory_domain"] = self.scope["memory_domain"]
                if self.scope.get("user_id"):
                    uid = self.scope["user_id"]
                    filter_kwargs["user_id"] = uid if isinstance(uid, list) else [uid]
                filters = SearchFilters(**filter_kwargs)
                scope_mode = "session" if filter_kwargs.get("run_id") else "global"
                try:
                    search_result = await self.memory_service.search(
                        query=search_query,
                        topk=10,
                        filters=filters,
                        expand_graph=True,
                        scope=scope_mode,
                    )
                    results = []
                    for hit in search_result.hits:
                        results.append(
                            {
                                "content": hit.entry.contents[0] if hit.entry.contents else "",
                                "score": hit.score,
                                "id": hit.entry.id,
                                "kind": hit.entry.kind,
                                "metadata": hit.entry.metadata,
                            }
                        )
                except Exception as e:
                    # 记忆搜索失败时不中断循环，记录并退出搜索阶段
                    results = []

                # 记录历史
                session_data["iterations"].append({
                    "iteration": iteration,
                    "query": search_query,
                    "results": results,
                    "llm_plan": search_plan,
                })
                session_data["previous_queries"].append(search_query)
                self._accumulate_context(session_data, results)

                # 4) 结果分析与继续决策
                result_analysis = await self.llm_agent.analyze_results_and_decide(
                    question=question,
                    search_results=results,
                    context_summary=context_summary,
                    search_round=iteration,
                )
                session_data["llm_decisions"].append(("result_analysis", result_analysis))
                if not result_analysis.get("continue_search", True):
                    break

            # 5) 最终回答
            final_context = self._build_context_summary(session_data["accumulated_context"])
            total_rounds = len(session_data["iterations"])
            final_answer = await self.llm_agent.generate_final_answer(
                question=question, context_summary=final_context, total_rounds=total_rounds
            )

            end_time = time.time()
            return {
                "success": True,
                "question": question,
                "answer": final_answer,
                "iterations": len(session_data["iterations"]),
                "context_size": len(session_data["accumulated_context"]),
                "total_hits": sum(len(itr["results"]) for itr in session_data["iterations"]),
                "processing_time": end_time - session_data["start_time"],
                "llm_decisions": session_data["llm_decisions"],
                "search_history": session_data["iterations"],
                "accumulated_context": session_data["accumulated_context"],
            }

        except Exception as e:
            return {"success": False, "error": str(e), "question": question}

    async def process_question_stream(self, question: str):
        """流式处理问题，实时输出思考过程"""
        from modules.memory.contracts.memory_models import SearchFilters  # 延迟导入，避免离线路径报错
        import asyncio

        session_data = {
            "question": question,
            "iterations": [],
            "accumulated_context": [],
            "previous_queries": [],
            "start_time": time.time(),
            "llm_decisions": [],
        }

        try:
            # 1) 初始分析
            yield {
                "type": "thinking",
                "stage": "initial_analysis",
                "content": "🔍 正在分析您的问题...",
                "data": None
            }

            initial = await self.llm_agent.analyze_question(question)
            session_data["llm_decisions"].append(("initial_analysis", initial))

            yield {
                "type": "analysis",
                "stage": "initial_analysis",
                "content": f"📋 分析完成：搜索关键词 '{initial.get('search_query', question)}'",
                "data": initial
            }

            iteration = 0
            while iteration < self.max_iterations:
                iteration += 1

                # 构建上下文摘要
                context_summary = self._build_context_summary(session_data["accumulated_context"])

                # 2) 规划下一轮搜索
                yield {
                    "type": "thinking",
                    "stage": "search_planning",
                    "content": f"🧠 正在规划第{iteration}轮搜索策略...",
                    "data": {"iteration": iteration}
                }

                if iteration == 1:
                    search_plan = initial
                else:
                    search_plan = await self.llm_agent.plan_next_search(
                        question=question,
                        context_summary=context_summary,
                        previous_queries=session_data["previous_queries"],
                        search_round=iteration,
                    )
                session_data["llm_decisions"].append(("search_plan", search_plan))

                # 是否继续？
                if not search_plan.get("continue_search", True):
                    yield {
                        "type": "thinking",
                        "stage": "search_complete",
                        "content": f"✅ 搜索完成，原因：{search_plan.get('stop_reason', '已找到足够信息')}",
                        "data": search_plan
                    }
                    break

                # 3) 执行搜索
                search_query = search_plan.get("search_query", question)
                if not search_query:
                    break

                yield {
                    "type": "search",
                    "stage": "searching",
                    "content": f"🔍 正在搜索：{search_query}",
                    "data": {"query": search_query, "type": search_plan.get('search_type', '综合')}
                }

                filter_kwargs: Dict[str, Any] = {}
                if self.scope.get("run_id"):
                    filter_kwargs["run_id"] = self.scope["run_id"]
                if self.scope.get("memory_domain"):
                    filter_kwargs["memory_domain"] = self.scope["memory_domain"]
                if self.scope.get("user_id"):
                    uid = self.scope["user_id"]
                    filter_kwargs["user_id"] = uid if isinstance(uid, list) else [uid]
                filters = SearchFilters(**filter_kwargs)
                scope_mode = "session" if filter_kwargs.get("run_id") else "global"

                try:
                    search_result = await self.memory_service.search(
                        query=search_query,
                        topk=10,
                        filters=filters,
                        expand_graph=True,
                        scope=scope_mode,
                    )
                    results = []
                    for hit in search_result.hits:
                        results.append(
                            {
                                "content": hit.entry.contents[0] if hit.entry.contents else "",
                                "score": hit.score,
                                "id": hit.entry.id,
                                "kind": hit.entry.kind,
                                "metadata": hit.entry.metadata,
                            }
                        )
                except Exception as e:
                    results = []

                # 记录历史
                session_data["iterations"].append({
                    "iteration": iteration,
                    "query": search_query,
                    "results": results,
                    "llm_plan": search_plan,
                })
                session_data["previous_queries"].append(search_query)
                self._accumulate_context(session_data, results)

                # 汇报搜索结果
                yield {
                    "type": "search",
                    "stage": "search_complete",
                    "content": f"📊 找到 {len(results)} 条相关记忆信息",
                    "data": {"results_count": len(results), "query": search_query}
                }

                # 4) 结果分析与继续决策
                yield {
                    "type": "thinking",
                    "stage": "result_analysis",
                    "content": "🤔 正在分析搜索结果...",
                    "data": None
                }

                result_analysis = await self.llm_agent.analyze_results_and_decide(
                    question=question,
                    search_results=results,
                    context_summary=context_summary,
                    search_round=iteration,
                )
                session_data["llm_decisions"].append(("result_analysis", result_analysis))

                sufficiency = result_analysis.get('sufficiency_score', 0)
                yield {
                    "type": "analysis",
                    "stage": "result_analysis",
                    "content": f"📈 信息充足度：{sufficiency}/100",
                    "data": result_analysis
                }

                if not result_analysis.get("continue_search", True):
                    yield {
                        "type": "thinking",
                        "stage": "analysis_complete",
                        "content": f"✅ 分析完成，信息充足度：{sufficiency}/100",
                        "data": result_analysis
                    }
                    break

                # 短暂延迟，让用户看到思考过程
                await asyncio.sleep(1)

            # 5) 生成最终回答
            yield {
                "type": "thinking",
                "stage": "generating_answer",
                "content": "💭 正在整合信息并生成最终回答...",
                "data": None
            }

            final_context = self._build_context_summary(session_data["accumulated_context"])
            total_rounds = len(session_data["iterations"])

            # 使用流式LLM调用生成回答
            async for chunk in self.llm_agent.chat_completion_stream([
                {"role": "system", "content": """你是MOYAN记忆图谱系统的智能顾问，正在为用户提供最终回答。

## 要求
- 基于事实，不编造
- 信息不足时说明限制
- 结构清晰、语言专业"""},
                {"role": "user", "content": f"用户问题：{question}\n总检索轮次：{total_rounds}\n\n上下文：\n{final_context}\n\n请给出最终回答："}
            ]):
                chunk["stage"] = "final_answer"
                yield chunk

            end_time = time.time()
            processing_time = end_time - session_data["start_time"]

            yield {
                "type": "complete",
                "stage": "finished",
                "content": f"🎉 处理完成！用时 {processing_time:.1f}秒，共执行 {total_rounds} 轮搜索",
                "data": {
                    "iterations": total_rounds,
                    "processing_time": processing_time,
                    "context_size": len(session_data["accumulated_context"]),
                    "total_hits": sum(len(itr["results"]) for itr in session_data["iterations"])
                }
            }

        except Exception as e:
            yield {
                "type": "error",
                "stage": "error",
                "content": f"❌ 处理失败：{str(e)}",
                "data": {"error": str(e)}
            }

    # --- helpers ---
    def _build_context_summary(self, items: List[Dict[str, Any]]) -> str:
        if not items:
            return ""
        sample = []
        for it in items[:10]:
            c = it.get("content") or ""
            if len(c) > 180:
                c = c[:180] + "…"
            sample.append(f"- {c}")
        return "\n".join(sample)

    def _accumulate_context(self, session_data: Dict[str, Any], results: List[Dict[str, Any]]):
        seen = set()
        for r in results:
            content = r.get("content") or ""
            if content and content not in seen:
                seen.add(content)
                session_data["accumulated_context"].append(r)


class AgentBridge:
    def __init__(self) -> None:
        self.offline = str(os.getenv("DEMO_AGENT_OFFLINE", "1")).lower() in ("1", "true", "yes")
        self.memory_service = None
        if not self.offline:
            try:
                from modules.memory.api.server import create_service

                self.memory_service = create_service()
            except Exception:
                # 离线或依赖未就绪
                self.offline = True
        # 初始化 LLM Agent（仅在非离线时尝试）
        self.llm = None
        if not self.offline:
            candidate_key = os.environ.get("GLM_API_KEY") or "b6c6eeefb26c4f4bb253cf43a6945fc9.mLi8qkjhLrl5DGoQ"
            self.llm = PureLLMDrivenAgent(api_key=candidate_key, model="glm-4.6")
            if not self.llm.available:
                self.llm = None
                self.offline = True

    async def chat(self, *, job_id: str | None, message: str, scope: Optional[Dict[str, Any]] = None) -> ChatResult:
        if self.offline or not self.llm:
            # 保持与之前测试兼容的前缀
            return ChatResult(answer=f"[demo placeholder] 收到: {message}", trace=[{"stage": "placeholder", "message": message}])

        scope = scope or {}
        max_iters = scope.get("agent_max_iterations")
        if isinstance(max_iters, int) and max_iters > 0:
            pass
        else:
            max_iters = None
        agent = OpenEndedAgent(self.memory_service, self.llm, scope=scope, max_iterations=max_iters)
        out = await agent.process_question(message)
        # llm_decisions 是 [(stage, decision), ...] 结构，便于前端展示
        trace = []
        for stage, data in (out.get("llm_decisions") or []):
            trace.append({"stage": stage, "data": data})
        answer = out.get("answer") or ""
        if not out.get("success", True):
            err = out.get("error") or "未知错误"
            answer = f"[agent error] {err}"
        if not answer.strip():
            answer = "[无回应]"
        return ChatResult(answer=answer, trace=trace)

    async def chat_stream(self, *, job_id: str | None, message: str, scope: Optional[Dict[str, Any]] = None):
        """流式Agent对话接口 - 快速响应版本"""
        if self.offline or not self.llm:
            # 离线模式的快速模拟流式响应
            response = f"[demo placeholder] 收到: {message}"

            # 立即开始流式输出
            yield {"type": "start", "content": ""}

            # 模拟打字效果
            chunk_size = 10
            for i in range(0, len(response), chunk_size):
                chunk = response[i:i + chunk_size]
                yield {"type": "content", "content": chunk}
                import asyncio
                await asyncio.sleep(0.05)

            yield {"type": "end", "content": ""}
            return

        # 在线模式：使用完整的记忆Agent流程
        try:
            yield {"type": "start", "content": ""}

            # 恢复原有的Agent流程，进行记忆搜索
            agent = OpenEndedAgent(self.memory_service, self.llm, scope=scope, max_iterations=3)

            # 获取Agent的完整流式响应
            async for chunk in agent.process_question_stream(message):
                yield chunk

        except Exception as e:
            yield {"type": "error", "content": f"❌ 处理失败: {str(e)}"}
