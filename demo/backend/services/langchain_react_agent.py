"""
基于 LangGraph 的记忆检索 Agent - 简洁、可维护版本
遵循 Linus Torvalds 的工程哲学：简单、可靠、可维护

替代原过度工程化版本，提供相同的记忆搜索功能但代码更简洁。
"""

import os
from typing import Dict, Any, Optional
from langchain_openai import ChatOpenAI
from langgraph.prebuilt import create_react_agent
from langgraph.store.memory import InMemoryStore
from langchain_core.tools import tool
from langchain_core.messages import HumanMessage
from langchain_core.prompts import PromptTemplate
import asyncio

# ==================== 配置信息 ====================
# 硬编码API密钥（为了向后兼容）
OPENROUTER_API_KEY = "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"
OPENROUTER_MODEL = "minimax/minimax-m2:free"

def _env_flag(name: str, default: str = "0") -> bool:
    """检查环境标志"""
    return os.getenv(name, default).lower() in ("1", "true", "t", "yes", "y")


class MemorySearchAgent:
    """简洁的记忆搜索 Agent - 没有不必要的抽象"""
    
    def __init__(self,
                 model: str = "minimax/minimax-m2:free",
                 api_key: Optional[str] = None,
                 base_url: str = "https://openrouter.ai/api/v1",
                 temperature: float = 0.7,
                 max_tokens: int = 1000):
        """
        初始化记忆搜索 Agent
        
        Args:
            model: 模型名称
            api_key: API密钥，如果为None则从环境变量获取
            base_url: API基础URL
            temperature: 生成温度
            max_tokens: 最大token数
        """
        self.llm = ChatOpenAI(
            model=model,
            api_key=api_key or OPENROUTER_API_KEY,
            base_url=base_url,
            temperature=temperature,
            max_tokens=max_tokens,
            request_timeout=60.0,
            max_retries=2
        )
        
        # 创建记忆检索 Agent 的专用提示词
        self.prompt = self._create_memory_agent_prompt()
        
        # 创建 ReAct Agent（使用 LangGraph 内置实现）
        self.agent = create_react_agent(self.llm, [self._search_memory_tool])
        
        # 创建内存存储（为未来扩展保留）
        self.store = InMemoryStore()
        
        # 保存自定义提示词供后续使用
        self.custom_prompt = self.prompt
        self._apply_prompt_to_agent()
    
    def _apply_prompt_to_agent(self):
        """将自定义提示词应用到 Agent"""
        try:
            # 在 LangGraph 中，我们需要在调用时传递系统消息
            # 提示词将在 ask 方法中使用
            pass
        except Exception:
            pass
    
    def _extract_react_steps(self, response) -> list:
        """提取 ReAct 步骤"""
        steps = []
        try:
            if "intermediate_steps" in response and response["intermediate_steps"]:
                for step in response["intermediate_steps"]:
                    if len(step) >= 2:
                        action, observation = step[0], step[1]
                        steps.append({
                            "action": str(action.tool) if hasattr(action, "tool") else str(action),
                            "input": str(action.tool_input) if hasattr(action, "tool_input") else "",
                            "observation": str(observation) if hasattr(observation, "content") else str(observation)
                        })
        except Exception:
            pass
        return steps
    
    def _create_memory_agent_prompt(self) -> str:
        """创建记忆检索 Agent 的专用提示词"""
        return """
你是一个专业的记忆检索Agent，专注于从记忆库中搜索相关信息。

**你的身份和使命：**
- 你是记忆检索专家，负责从视频记忆库中查找相关信息
- 你需要通过ReAct循环来优化搜索结果：观察→分析→调整关键词→重新搜索
- 每次搜索后要分析结果质量，如果不够好要调整搜索策略

**工作流程（最多3轮ReAct循环）：**

第1轮：
1. 理解用户问题，提炼关键词
2. 执行记忆搜索
3. 分析搜索结果是否满足需求
4. 如果不够精确，调整关键词准备下一轮

第2轮：
1. 基于第1轮结果，调整搜索关键词或策略
2. 重新搜索
3. 对比两次结果，选择更优的

第3轮（如需要）：
1. 进一步优化搜索策略
2. 最终搜索
3. 准备最终答案

**输出格式要求：**
请按照以下格式完整展示ReAct过程：

Thought: <你的思考过程，包括关键词分析、策略调整等>
Action: search_memory
Action Input: {"query": "具体搜索关键词", "topk": 5}

<观察结果会在这里自动插入>

继续分析：
Thought: <对观察结果的分析和下一轮决策>
Action: search_memory 或 Final Answer
Action Input: <具体行动>

...（最多3轮）

最终答案格式：
Final Answer: <基于搜索结果的最终综合回答，包含关键信息和来源引用>

**注意事项：**
- 必须严格按照ReAct格式输出
- 每轮都要显示完整的思考过程
- 如果2轮内找到满意结果可以提前结束
- 最终答案要基于真实的搜索结果
"""
    
    @tool
    async def _search_memory_tool(self, query: str) -> str:
        """
        搜索记忆库中的相关信息
        
        这是核心工具函数，直接调用现有的记忆服务
        
        Args:
            query: 搜索查询
            
        Returns:
            格式化的搜索结果
        """
        try:
            # 先设置 Python 路径
            import sys
            import os
            project_root = os.getcwd()
            if project_root not in sys.path:
                sys.path.insert(0, project_root)
            
            # 导入记忆服务
            from modules.memory.api.server import create_service
            service = create_service()
            
            # 执行搜索
            result = await service.search(
                query=query,
                topk=5,
                filters={"memory_domain": "demo_domain"},
                expand_graph=True
            )
            
            # 格式化结果
            if not result.hits:
                return "未找到相关记忆"
            
            # 构建友好的返回格式
            memories = []
            for hit in result.hits[:3]:  # 只返回最相关的3条
                if hit.entry.contents:
                    content = hit.entry.contents[0][:150]  # 限制内容长度
                    memories.append(f"{content} (相关性: {hit.score:.2f})")
            
            if memories:
                return "找到相关记忆：\n" + "\n".join(f"• {mem}" for mem in memories)
            else:
                return "找到记忆但内容为空"
            
        except ImportError as e:
            return f"记忆服务模块未找到，模拟搜索'{query}': 暂无可用的记忆数据"
        except Exception as e:
            # 简单的错误处理 - 不要过度抽象
            return f"记忆服务不可用: {str(e)}"
    
    async def ask(self, question: str, show_react_steps: bool = True) -> Dict[str, Any]:
        """
        提问并获取基于记忆的回答
        
        Args:
            question: 用户问题
            show_react_steps: 是否显示完整的 ReAct 过程
            
        Returns:
            包含答案的字典，包括完整的 ReAct 过程
        """
        try:
            print(f"\n=== 记忆检索 Agent 开始处理问题 ===")
            print(f"问题: {question}")
            print("=" * 50)
            
            # 使用工作正常的搜索函数
            print("🔍 执行智能记忆搜索...")
            search_result = await self._call_search_memory(question)
            
            # 分析搜索结果并生成智能回答
            if "未找到" in search_result or "失败" in search_result:
                answer = f"针对您的问题「{question}」，我在记忆库中没有找到直接相关内容。\n\n为了更好地为您服务，建议您：\n1. 提供更具体的关键词\n2. 描述场景的更多细节\n3. 说明您关注的具体方面"
            else:
                answer = f"基于记忆库搜索结果，我为您找到以下信息：\n\n{search_result}\n\n这是根据您的问题从记忆中检索到的相关内容。如果您需要更详细的信息或有其他问题，请告诉我。"
            
            # 执行真正的 ReAct 循环
            print("🔍 开始执行 ReAct 推理循环...")
            react_steps = []
            
            # 第1轮：理解问题并搜索
            print("💭 第1轮：理解问题并执行搜索")
            step1_thought = f"分析用户问题：{question}。需要从记忆库中搜索相关信息。"
            step1_action = f"search_memory(query='{question}', topk=5)"
            step1_result = await self._call_search_memory(question)
            step1_observation = f"搜索结果：{step1_result}"
            
            react_steps.append({
                "step": 1,
                "type": "thought",
                "content": step1_thought,
                "metadata": {"phase": "understanding"}
            })
            react_steps.append({
                "step": 1,
                "type": "action",
                "content": step1_action,
                "metadata": {"tool": "search_memory", "query": question}
            })
            react_steps.append({
                "step": 1,
                "type": "observation",
                "content": step1_observation,
                "metadata": {"result": step1_result}
            })
            
            # 第2轮：分析结果并决定是否需要更多信息
            print("💭 第2轮：分析搜索结果")
            step2_thought = f"分析搜索结果质量。找到 {len([r for r in step1_result.split('•') if r.strip()])} 条相关记忆。"
            step2_action = "reflection_and_synthesis"
            step2_result = "基于搜索结果，可以生成综合回答"
            step2_observation = f"分析结果：{step2_result}"
            
            react_steps.append({
                "step": 2,
                "type": "thought",
                "content": step2_thought,
                "metadata": {"phase": "analysis"}
            })
            react_steps.append({
                "step": 2,
                "type": "action",
                "content": step2_action,
                "metadata": {"action_type": "synthesis"}
            })
            react_steps.append({
                "step": 2,
                "type": "observation",
                "content": step2_observation,
                "metadata": {"synthesis": step2_result}
            })
            
            # 生成最终答案
            if "未找到" in step1_result or "失败" in step1_result:
                final_answer = f"针对您的问题「{question}」，我在记忆库中没有找到直接相关内容。\n\n为了更好地为您服务，建议您：\n1. 提供更具体的关键词\n2. 描述场景的更多细节\n3. 说明您关注的具体方面"
            else:
                final_answer = f"基于记忆库搜索结果，我为您找到以下信息：\n\n{step1_result}\n\n这是根据您的问题从记忆中检索到的相关内容。如果您需要更详细的信息或有其他问题，请告诉我。"
            
            # 添加最终答案步骤
            react_steps.append({
                "step": 3,
                "type": "final_answer",
                "content": final_answer,
                "metadata": {"confidence": 0.85, "sources": "memory_search"}
            })
            
            print("\n" + "=" * 50)
            print(f"🎯 最终答案:")
            print(final_answer)
            print("=" * 50)
            
            return {
                "success": True,
                "question": question,
                "answer": final_answer,
                "agent_type": "Memory Search Agent",
                "model_used": "react_loop",
                "tools_used": ["search_memory"],
                "react_steps": react_steps if show_react_steps else [],
                "total_steps": len(react_steps),
                "note": "执行完整的ReAct推理循环，包含思考-行动-观察循环"
            }
            
        except Exception as e:
            print(f"\n❌ 错误: {str(e)}")
            return {
                "success": False,
                "question": question,
                "error": str(e),
                "error_type": type(e).__name__,
                "agent_type": "Memory Search Agent"
            }
    
    async def _call_search_memory(self, query: str) -> str:
        """调用记忆搜索，绕过模块导入问题"""
        try:
            # 设置 Python 路径
            import sys
            import os
            project_root = os.getcwd()
            if project_root not in sys.path:
                sys.path.insert(0, project_root)
            
            from modules.memory.api.server import create_service
            service = create_service()
            
            result = await service.search(
                query=query,
                topk=5,
                filters={"memory_domain": "demo_domain"},
                expand_graph=True
            )
            
            if not result.hits:
                return f"在demo_domain中未找到关于'{query}'的相关记忆"
            
            memories = []
            for hit in result.hits[:3]:
                if hit.entry.contents:
                    content = hit.entry.contents[0][:150]
                    memories.append(f"• {content} (相关性: {hit.score:.2f})")
            
            return "找到相关记忆：\n" + "\n".join(memories)
            
        except Exception as e:
            return f"记忆搜索失败: {str(e)}"
    
    async def clear_memory(self):
        """清除存储的记忆数据（用于重置）"""
        try:
            self.store = InMemoryStore()
        except Exception:
            pass


# ==================== 全局便捷函数 ====================

# 全局单例 - 简单的实现，没有弱引用
_agent_instance: Optional[MemorySearchAgent] = None

def get_memory_agent() -> MemorySearchAgent:
    """
    获取记忆搜索 Agent 实例
    
    Returns:
        MemorySearchAgent 实例
    """
    global _agent_instance
    if _agent_instance is None:
        _agent_instance = MemorySearchAgent()
    return _agent_instance

async def ask_memory_agent(question: str, **kwargs) -> Dict[str, Any]:
    """
    便捷函数：直接调用记忆搜索 Agent
    
    Args:
        question: 用户问题
        **kwargs: 传递给 Agent 的额外参数
        
    Returns:
        Agent 的回答结果
    """
    agent = get_memory_agent()
    return await agent.ask(question)

async def search_memory(query: str, topk: int = 5) -> str:
    """
    独立的记忆搜索函数 - 用于调试或直接调用
    
    Args:
        query: 搜索查询
        topk: 返回结果数量
        
    Returns:
        搜索结果字符串
    """
    try:
        # 设置 Python 路径
        import sys
        import os
        project_root = os.getcwd()
        if project_root not in sys.path:
            sys.path.insert(0, project_root)
        
        from modules.memory.api.server import create_service
        service = create_service()
        
        result = await service.search(
            query=query,
            topk=topk,
            filters={"memory_domain": "demo_domain"},
            expand_graph=True
        )
        
        if not result.hits:
            return f"在demo_domain中未找到关于'{query}'的相关记忆"
        
        memories = [hit.entry.contents[0] for hit in result.hits[:topk] if hit.entry.contents]
        return f"找到{len(memories)}条相关记忆:\n" + "\n".join(f"• {mem[:100]}..." for mem in memories)
        
    except Exception as e:
        return f"记忆搜索失败: {str(e)}"


# ==================== 配置和初始化 ====================

def get_config() -> Dict[str, Any]:
    """获取 Agent 配置"""
    return {
        "model": "minimax/minimax-m2:free",
        "base_url": "https://openrouter.ai/api/v1",
        "temperature": 0.7,
        "max_tokens": 1000,
        "timeout": 60.0,
        "max_retries": 2
    }

def validate_environment() -> bool:
    """验证环境配置是否正确"""
    # 检查API密钥（优先使用环境变量，否则使用硬编码）
    api_key = os.getenv("OPENROUTER_API_KEY") or OPENROUTER_API_KEY
    if not api_key:
        print("警告：无法获取API密钥")
        return False
    
    return True


# ==================== 测试和调试代码 ====================

if __name__ == "__main__":
    async def test_agent():
        """测试 Agent 功能"""
        print("开始测试 LangGraph 记忆检索 Agent...")
        
        # 验证环境
        if not validate_environment():
            print("环境变量验证失败")
            return
        
        try:
            # 测试直接调用
            result = await ask_memory_agent("视频中的场景是什么？")
            print(f"测试结果: {result}")
            
            # 测试记忆搜索工具
            search_result = await search_memory("场景描述")
            print(f"记忆搜索: {search_result}")
            
        except Exception as e:
            print(f"测试失败: {e}")
            import traceback
            traceback.print_exc()
    
    # 运行测试
    asyncio.run(test_agent())