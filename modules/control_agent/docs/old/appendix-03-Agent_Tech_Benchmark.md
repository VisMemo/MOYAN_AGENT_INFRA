# 附录 03：Control Agent 技术借鉴方案：OpenAI Codex & UI-TARS 深度分析
> Archived (moved from docs/ on 2025-10-03)
> 对齐：1-Unified_Architecture.md

> **目标**：为 MOYAN Control Agent 提供可落地的技术方案，实现"居然能做这个！"的 WOW 时刻
> **战略对齐**：视觉长期记忆 AI 中枢 + 04 方案（LangGraph Python 栈）
> **调研来源**：OpenAI Codex (Rust) + ByteDance UI-TARS (TypeScript)

---

## 一、核心技术对比矩阵

| 维度 | OpenAI Codex | UI-TARS | MOYAN 当前 | 推荐方案 |
|-----|-------------|---------|-----------|---------|
| **上下文管理** | 自动压缩+Token预算 | L0/L1/L2/L3 分层记忆 | 未实现 | **采纳两者融合** |
| **工具执行** | MCP + 沙箱隔离 | ComposableAgent 插件化 | 基础工具 | **采纳 Codex 沙箱** |
| **并发模式** | Rust Tokio 异步 | Node.js 事件流 | asyncio | **保持 asyncio + 优化** |
| **多 Agent** | 单 Agent + MCP 工具 | ComposableAgent 组合 | 未实现 | **采纳 UI-TARS 插件** |
| **流式输出** | 事件驱动 | SSE + 选择性持久化 | 未实现 | **采纳两者** |
| **安全隔离** | Seatbelt/Seccomp 沙箱 | 无 | 无 | **P0 必做** |

---

## 二、【P0 必做】上下文工程：让 Agent 永不"失忆"

### 问题：为什么现有方案会"炸"？

```python
# 现状：LangGraph 的 AgentState 会无限膨胀
AgentState = {
    "messages": [msg1, msg2, ..., msg_1000],  # ❌ 无限增长
    "memory_context": {...},                   # ❌ 从不清理
    "tool_results": [...]                      # ❌ 全部保留
}

# 结果：
# - 10轮对话后 → 16K tokens
# - 20轮对话后 → 超出上下文窗口 → 崩溃
```

### 方案一：OpenAI Codex 的自动压缩机制（必学）

#### 核心原理

```mermaid
graph TD
    A[用户输入] --> B{Token 使用量检查}
    B -->|< 80% 上限| C[正常执行]
    B -->|≥ 80% 上限| D[触发自动压缩]
    D --> E[收集用户消息]
    D --> F[生成对话摘要]
    E & F --> G[构建压缩历史]
    G --> H[替换 ConversationHistory]
    H --> C

    style D fill:#ff9800
    style H fill:#4caf50
```

#### 实现细节（Python 移植）

```python
# modules/control_agent/application/context_compressor.py
from typing import List, Dict, Any
from dataclasses import dataclass

@dataclass
class CompactionConfig:
    """压缩配置"""
    auto_compact_threshold: float = 0.8  # Token 使用率阈值
    max_user_message_tokens: int = 2000  # 用户消息最大保留
    summarization_model: str = "gpt-4o-mini"  # 摘要模型

class ConversationCompressor:
    """对话压缩器 - 基于 Codex 的设计"""

    def __init__(self, config: CompactionConfig, memory_port: "MemoryPort"):
        self.config = config
        self.memory_port = memory_port
        self.total_tokens = 0
        self.context_window = 128000  # 模型上下文窗口

    async def should_compact(self) -> bool:
        """判断是否需要压缩"""
        usage_ratio = self.total_tokens / self.context_window
        return usage_ratio >= self.config.auto_compact_threshold

    async def compress_conversation(
        self,
        messages: List[Dict[str, Any]]
    ) -> List[Dict[str, Any]]:
        """执行压缩"""
        # Step 1: 收集用户消息
        user_messages = [
            msg for msg in messages
            if msg["role"] == "user"
        ]
        user_text = "\n".join([m["content"] for m in user_messages])

        # Step 2: 截断过长的用户消息
        if len(user_text) > self.config.max_user_message_tokens * 4:
            user_text = self._truncate_middle(
                user_text,
                self.config.max_user_message_tokens * 4
            )

        # Step 3: 生成摘要
        summary = await self._generate_summary(user_text)

        # Step 4: 构建压缩后的历史
        compacted_messages = [
            messages[0],  # 保留系统提示
            {
                "role": "user",
                "content": f"""[历史对话摘要]
用户之前的请求：
{user_text[:500]}...

对话摘要：
{summary}

[当前对话继续]"""
            }
        ]

        # Step 5: 写入记忆（永久保留完整历史）
        await self.memory_port.write([
            MemoryEntry(
                kind="episodic",
                modality="text",
                content={"summary": summary, "user_messages": user_messages},
                metadata={"compaction_timestamp": datetime.now().isoformat()}
            )
        ])

        return compacted_messages

    async def _generate_summary(self, text: str) -> str:
        """生成摘要"""
        prompt = f"""请将以下对话内容总结为简洁的摘要，保留关键信息：

对话内容：
{text}

摘要要求：
1. 保留用户的核心意图
2. 保留重要的实体（人名、地点、设备）
3. 保留关键决策和结果
4. 最多 500 字

摘要："""

        # 调用 LLM 生成摘要
        response = await self.llm_client.complete(
            model=self.config.summarization_model,
            messages=[{"role": "user", "content": prompt}],
            max_tokens=500
        )
        return response.content

    def _truncate_middle(self, text: str, max_bytes: int) -> str:
        """中间截断（保留头尾）"""
        if len(text.encode()) <= max_bytes:
            return text

        half = max_bytes // 2
        head = text[:half].encode()[:half].decode(errors='ignore')
        tail = text[-half:].encode()[-half:].decode(errors='ignore')
        return f"{head}\n...[省略 {len(text)-len(head)-len(tail)} 字符]...\n{tail}"
```

#### 集成到 LangGraph

```python
# modules/control_agent/application/agent.py
async def reasoner_node(state: dict) -> dict:
    """推理节点 - 集成压缩"""
    compressor = state["compressor"]

    # 检查是否需要压缩
    if await compressor.should_compact():
        state["messages"] = await compressor.compress_conversation(
            state["messages"]
        )
        state["_compacted"] = True

    # 正常推理
    response = await llm_client.chat(
        messages=state["messages"],
        tools=state["tools"]
    )

    return {"messages": state["messages"] + [response]}
```

---

### 方案二：UI-TARS 的多层记忆管理（提升点）

#### 核心设计

```python
# modules/control_agent/application/layered_memory.py
from enum import Enum

class MemoryLayer(Enum):
    L0_PERMANENT = 0   # 跨所有会话：用户初始输入、最终答案
    L1_RUN = 1         # 当前会话：Plan、关键决策
    L2_LOOP = 2        # 当前循环：Tool Call、Tool Result、截图
    L3_EPHEMERAL = 3   # 临时：流式 chunk、中间状态

@dataclass
class LayeredMemoryEntry:
    layer: MemoryLayer
    content: Any
    timestamp: datetime
    ttl: Optional[int] = None  # 生存时间（秒）

class LayeredMemoryManager:
    """分层记忆管理器"""

    def __init__(self):
        self.memories = {
            MemoryLayer.L0_PERMANENT: [],
            MemoryLayer.L1_RUN: [],
            MemoryLayer.L2_LOOP: [],
            MemoryLayer.L3_EPHEMERAL: []
        }

    async def add(self, layer: MemoryLayer, content: Any, ttl: Optional[int] = None):
        """添加记忆"""
        entry = LayeredMemoryEntry(
            layer=layer,
            content=content,
            timestamp=datetime.now(),
            ttl=ttl
        )
        self.memories[layer].append(entry)

    async def cleanup_layer(self, layer: MemoryLayer):
        """清理指定层（Loop/Ephemeral 结束时调用）"""
        self.memories[layer] = []

    async def build_context(self, max_tokens: int) -> List[Dict]:
        """构建上下文（优先级：L0 > L1 > L2 > L3）"""
        context = []
        remaining_tokens = max_tokens

        for layer in [MemoryLayer.L0_PERMANENT, MemoryLayer.L1_RUN,
                     MemoryLayer.L2_LOOP, MemoryLayer.L3_EPHEMERAL]:
            for entry in self.memories[layer]:
                # 检查 TTL
                if entry.ttl and (datetime.now() - entry.timestamp).seconds > entry.ttl:
                    continue

                # 估算 Token
                entry_tokens = len(str(entry.content)) // 4
                if entry_tokens <= remaining_tokens:
                    context.append({
                        "layer": layer.name,
                        "content": entry.content
                    })
                    remaining_tokens -= entry_tokens
                else:
                    break

        return context
```

#### 使用示例

```python
# 在 Control Agent 中使用
memory_mgr = LayeredMemoryManager()

# L0: 用户初始请求（永久保留）
await memory_mgr.add(MemoryLayer.L0_PERMANENT, {
    "user_intent": "帮我分析客厅的使用习惯",
    "timestamp": "2025-01-15T10:00:00"
})

# L1: 生成的 Plan（当前会话）
await memory_mgr.add(MemoryLayer.L1_RUN, {
    "plan": {
        "steps": ["检索历史事件", "分析模式", "生成报告"],
        "status": "in_progress"
    }
})

# L2: Tool Call 结果（当前循环）
await memory_mgr.add(MemoryLayer.L2_LOOP, {
    "tool": "memory.search",
    "result": {"hits": 50, "entities": ["客厅", "灯光"]}
}, ttl=300)  # 5分钟后过期

# L3: 流式输出 chunk（临时）
await memory_mgr.add(MemoryLayer.L3_EPHEMERAL, {
    "chunk": "正在分析...",
    "progress": 0.3
}, ttl=10)  # 10秒后过期

# 构建上下文
context = await memory_mgr.build_context(max_tokens=8000)
```

---

## 三、【P0 必做】沙箱执行：防止"删库跑路"

### 问题：现有工具执行的风险

```python
# 现状：直接执行用户提供的代码
async def tool_executor_node(state: dict):
    tool_call = state["tool_calls"][0]

    if tool_call["name"] == "execute_code":
        # ❌ 危险！直接 exec
        exec(tool_call["args"]["code"])

    elif tool_call["name"] == "shell_command":
        # ❌ 危险！直接 subprocess
        subprocess.run(tool_call["args"]["command"], shell=True)

# 恶意输入示例：
"""
import os
os.system('rm -rf /')  # 删除整个文件系统
"""
```

### 方案：Codex 的多层沙箱机制（必学）

#### 架构设计

```mermaid
graph TD
    A[Tool Call] --> B{风险评估}
    B -->|低风险| C[ReadOnly 沙箱]
    B -->|中风险| D[WorkspaceWrite 沙箱]
    B -->|高风险| E[用户确认]

    C --> F[Linux: Landlock + Seccomp]
    C --> G[macOS: Seatbelt]

    D --> F
    D --> G

    E -->|同意| D
    E -->|拒绝| H[拒绝执行]

    F --> I[执行结果]
    G --> I

    style E fill:#ff9800
    style H fill:#f44336
```

#### Python 实现（基于 Docker）

```python
# modules/control_agent/infra/sandbox.py
import docker
from typing import Dict, Any, Optional
from enum import Enum

class SandboxPolicy(Enum):
    READ_ONLY = "read-only"
    WORKSPACE_WRITE = "workspace-write"
    DANGER_FULL_ACCESS = "danger-full-access"

@dataclass
class SandboxConfig:
    policy: SandboxPolicy
    cpu_limit: str = "1.0"  # CPU 核数
    memory_limit: str = "512m"
    timeout_seconds: int = 30
    network_disabled: bool = True
    writable_roots: List[str] = None

class DockerSandbox:
    """Docker 沙箱执行器"""

    def __init__(self, config: SandboxConfig):
        self.config = config
        self.client = docker.from_env()

    async def execute(
        self,
        code: str,
        language: str = "python"
    ) -> Dict[str, Any]:
        """在沙箱中执行代码"""

        # 构建 Docker 容器配置
        container_config = self._build_container_config(language)

        try:
            # 创建并启动容器
            container = self.client.containers.run(
                image=f"python:3.11-alpine",  # 最小化镜像
                command=["python", "-c", code],
                detach=True,
                **container_config
            )

            # 等待执行完成（带超时）
            result = await self._wait_with_timeout(
                container,
                self.config.timeout_seconds
            )

            # 收集输出
            stdout = container.logs(stdout=True, stderr=False).decode()
            stderr = container.logs(stdout=False, stderr=True).decode()

            return {
                "status": "success" if result["StatusCode"] == 0 else "failed",
                "exit_code": result["StatusCode"],
                "stdout": stdout,
                "stderr": stderr,
                "execution_time_ms": int(result.get("Duration", 0) * 1000)
            }

        except docker.errors.ContainerError as e:
            return {
                "status": "failed",
                "error": str(e),
                "stderr": e.stderr.decode()
            }

        finally:
            # 清理容器
            try:
                container.remove(force=True)
            except:
                pass

    def _build_container_config(self, language: str) -> Dict:
        """构建容器配置"""
        config = {
            "cpu_quota": int(float(self.config.cpu_limit) * 100000),
            "cpu_period": 100000,
            "mem_limit": self.config.memory_limit,
            "memswap_limit": self.config.memory_limit,  # 禁用 swap
            "network_disabled": self.config.network_disabled,
            "pids_limit": 50,  # 限制进程数
            "read_only": self.config.policy == SandboxPolicy.READ_ONLY,
            "security_opt": ["no-new-privileges:true"],
            "cap_drop": ["ALL"],  # 移除所有 Linux capabilities
        }

        # 文件系统挂载
        if self.config.policy == SandboxPolicy.WORKSPACE_WRITE:
            config["volumes"] = {
                self.config.writable_roots[0]: {
                    "bind": "/workspace",
                    "mode": "rw"
                }
            }
            config["working_dir"] = "/workspace"

        return config

    async def _wait_with_timeout(self, container, timeout: int) -> Dict:
        """等待容器执行完成（带超时）"""
        try:
            return container.wait(timeout=timeout)
        except Exception:
            container.kill()
            raise TimeoutError(f"执行超时（{timeout}秒）")
```

#### 集成到 Tool Executor

```python
# modules/control_agent/application/agent.py
async def tool_executor_node(state: dict) -> dict:
    tool_call = state["tool_calls"][0]

    if tool_call["name"] == "execute_code":
        # ✅ 安全：使用沙箱
        sandbox = DockerSandbox(SandboxConfig(
            policy=SandboxPolicy.READ_ONLY,
            cpu_limit="0.5",
            memory_limit="256m",
            timeout_seconds=10,
            network_disabled=True
        ))

        result = await sandbox.execute(
            code=tool_call["args"]["code"],
            language="python"
        )

        return {"tool_results": [result]}
```

---

## 四、【P1 重要】多模态滑动窗口：让图片不"爆"内存

### 问题：视觉记忆的"坑"

```python
# 现状：图片全部保留在上下文
messages = [
    {"role": "user", "content": [
        {"type": "text", "text": "分析这张图"},
        {"type": "image_url", "image_url": "data:image/png;base64,iVBORw..."}  # 500KB
    ]},
    # ... 10 张图片后 ...
    # 总大小：5MB base64 = 约 20K tokens
    # ❌ 上下文窗口爆炸
]
```

### 方案：UI-TARS 的多模态窗口策略

```python
# modules/control_agent/application/multimodal_window.py
from typing import List, Dict, Any

class MultimodalSlidingWindow:
    """多模态滑动窗口"""

    def __init__(
        self,
        max_images: int = 3,
        max_text_messages: int = 20,
        max_tool_results: int = 10
    ):
        self.max_images = max_images
        self.max_text_messages = max_text_messages
        self.max_tool_results = max_tool_results

    async def apply_window(
        self,
        messages: List[Dict[str, Any]]
    ) -> List[Dict[str, Any]]:
        """应用滑动窗口"""

        # Step 1: 分类消息
        categorized = self._categorize_messages(messages)

        # Step 2: 对每种模态应用不同策略
        pruned = []

        # 文本消息：保留最近 N 条 + 重要的
        text_msgs = self._prune_text_messages(
            categorized["text"],
            self.max_text_messages
        )
        pruned.extend(text_msgs)

        # 图片消息：保留最近 N 张，旧图片替换为占位符
        image_msgs = await self._prune_image_messages(
            categorized["images"],
            self.max_images
        )
        pruned.extend(image_msgs)

        # Tool 结果：保留最近 N 个
        tool_msgs = self._prune_tool_results(
            categorized["tool_results"],
            self.max_tool_results
        )
        pruned.extend(tool_msgs)

        # Step 3: 按时间排序
        pruned.sort(key=lambda m: m.get("timestamp", 0))

        return pruned

    def _categorize_messages(
        self,
        messages: List[Dict]
    ) -> Dict[str, List[Dict]]:
        """分类消息"""
        categorized = {
            "text": [],
            "images": [],
            "tool_results": []
        }

        for msg in messages:
            if msg["role"] == "tool":
                categorized["tool_results"].append(msg)
            elif self._has_image(msg):
                categorized["images"].append(msg)
            else:
                categorized["text"].append(msg)

        return categorized

    def _prune_text_messages(
        self,
        messages: List[Dict],
        max_count: int
    ) -> List[Dict]:
        """保留最近的文本消息 + 重要的"""
        # 标记重要消息（包含确认、错误、关键决策）
        important = []
        normal = []

        for msg in messages:
            content = str(msg.get("content", ""))
            if any(kw in content.lower() for kw in [
                "confirm", "error", "warning", "critical",
                "approved", "rejected"
            ]):
                important.append(msg)
            else:
                normal.append(msg)

        # 保留所有重要消息 + 最近的普通消息
        return important + normal[-max_count:]

    async def _prune_image_messages(
        self,
        messages: List[Dict],
        max_count: int
    ) -> List[Dict]:
        """保留最近的图片，旧图片替换为占位符"""
        if len(messages) <= max_count:
            return messages

        # 保留最近的图片
        recent = messages[-max_count:]

        # 旧图片替换为占位符
        old = messages[:-max_count]
        for msg in old:
            # 将 base64 图片替换为文本描述
            if isinstance(msg["content"], list):
                for item in msg["content"]:
                    if item.get("type") == "image_url":
                        # 先通过 Vision 模型生成描述
                        description = await self._describe_image(
                            item["image_url"]["url"]
                        )
                        # 替换为文本
                        item["type"] = "text"
                        item["text"] = f"[图片占位符: {description}]"
                        del item["image_url"]

        return old + recent

    async def _describe_image(self, image_url: str) -> str:
        """生成图片描述（用于占位符）"""
        # 调用 Vision 模型生成简短描述
        response = await vision_client.complete(
            messages=[{
                "role": "user",
                "content": [
                    {"type": "image_url", "image_url": {"url": image_url}},
                    {"type": "text", "text": "用一句话描述这张图片的关键内容"}
                ]
            }],
            max_tokens=50
        )
        return response.content

    def _has_image(self, message: Dict) -> bool:
        """判断消息是否包含图片"""
        if isinstance(message.get("content"), list):
            return any(
                item.get("type") == "image_url"
                for item in message["content"]
            )
        return False
```

---

## 五、【WOW时刻】ComposableAgent：让多个专家"组队"

### 场景：超越单 Agent 的限制

```text
用户请求："帮我分析客厅的灯光使用习惯，并生成一份 HTML 报告，同时调整灯光为推荐亮度"

单 Agent 的困境：
- ❌ 需要同时处理：数据分析、HTML 生成、设备控制
- ❌ Tool 调用混乱：analysis → report → device 交错执行
- ❌ 上下文爆炸：每个子任务都增加上下文

多 Agent 的优势：
- ✅ AnalysisAgent 专注数据分析
- ✅ ReportAgent 专注生成报告
- ✅ DeviceAgent 专注设备控制
- ✅ 并行执行，互不干扰
```

### 方案：UI-TARS 的 ComposableAgent（架构级提升）

#### 核心设计

```python
# modules/control_agent/application/composable_agent.py
from abc import ABC, abstractmethod
from typing import List, Dict, Any, Optional

class AgentPlugin(ABC):
    """Agent 插件接口"""

    @property
    @abstractmethod
    def name(self) -> str:
        """插件名称"""
        pass

    @abstractmethod
    async def get_tools(self) -> List[Dict]:
        """提供工具列表"""
        pass

    async def on_llm_request(self, messages: List[Dict]) -> List[Dict]:
        """LLM 请求前钩子（修改消息）"""
        return messages

    async def on_llm_response(self, response: Dict) -> Dict:
        """LLM 响应后钩子（修改响应）"""
        return response

    async def on_tool_call(self, tool_name: str, args: Dict) -> Optional[Dict]:
        """工具调用钩子（可拦截）"""
        return None

    async def initialize(self):
        """初始化插件"""
        pass

class ComposableAgent:
    """可组合 Agent"""

    def __init__(
        self,
        plugins: List[AgentPlugin],
        llm_client: "LLMClient",
        memory_port: "MemoryPort"
    ):
        self.plugins = plugins
        self.llm_client = llm_client
        self.memory_port = memory_port
        self.tools = {}

    async def initialize(self):
        """初始化所有插件"""
        for plugin in self.plugins:
            await plugin.initialize()
            # 收集工具
            tools = await plugin.get_tools()
            for tool in tools:
                self.tools[tool["name"]] = (plugin, tool)

    async def run(self, user_input: str) -> str:
        """执行 Agent"""
        messages = [
            {"role": "system", "content": await self._build_system_prompt()},
            {"role": "user", "content": user_input}
        ]

        # 插件钩子：修改请求
        for plugin in self.plugins:
            messages = await plugin.on_llm_request(messages)

        # LLM 推理
        response = await self.llm_client.chat(
            messages=messages,
            tools=list(self.tools.values())
        )

        # 插件钩子：修改响应
        for plugin in self.plugins:
            response = await plugin.on_llm_response(response)

        # 处理 Tool Calls
        if response.get("tool_calls"):
            tool_results = await self._execute_tool_calls(response["tool_calls"])
            # 递归继续
            return await self.run(user_input)  # 简化示例

        return response["content"]

    async def _execute_tool_calls(self, tool_calls: List[Dict]) -> List[Dict]:
        """执行工具调用"""
        results = []

        for call in tool_calls:
            tool_name = call["function"]["name"]
            plugin, tool_def = self.tools[tool_name]

            # 插件钩子：可拦截工具调用
            intercepted = await plugin.on_tool_call(
                tool_name,
                call["function"]["arguments"]
            )

            if intercepted:
                results.append(intercepted)
            else:
                # 执行工具
                result = await self._execute_tool(tool_name, call["function"]["arguments"])
                results.append(result)

        return results

    async def _build_system_prompt(self) -> str:
        """构建系统提示（合并所有插件）"""
        prompt_parts = ["你是一个多功能 AI 助手，具备以下能力：\n"]

        for plugin in self.plugins:
            prompt_parts.append(f"\n## {plugin.name}")
            prompt_parts.append(await plugin.get_description())

        return "\n".join(prompt_parts)
```

#### 插件实现示例

```python
# modules/control_agent/plugins/analysis_plugin.py
class DataAnalysisPlugin(AgentPlugin):
    """数据分析插件"""

    @property
    def name(self) -> str:
        return "数据分析专家"

    async def get_tools(self) -> List[Dict]:
        return [
            {
                "type": "function",
                "function": {
                    "name": "analyze_usage_pattern",
                    "description": "分析设备使用模式",
                    "parameters": {
                        "type": "object",
                        "properties": {
                            "device_id": {"type": "string"},
                            "time_range": {"type": "string"}
                        },
                        "required": ["device_id"]
                    }
                }
            }
        ]

    async def on_tool_call(self, tool_name: str, args: Dict) -> Optional[Dict]:
        if tool_name == "analyze_usage_pattern":
            # 执行分析
            pattern = await self._analyze_pattern(
                args["device_id"],
                args.get("time_range", "7d")
            )
            return {
                "tool": tool_name,
                "result": pattern
            }
        return None

    async def _analyze_pattern(self, device_id: str, time_range: str) -> Dict:
        """实际分析逻辑"""
        # 从 MemoryPort 检索历史事件
        events = await self.memory_port.search(
            query=f"device:{device_id}",
            filters={"time_range": time_range}
        )

        # 统计分析
        usage_by_hour = {}
        for event in events:
            hour = event.timestamp.hour
            usage_by_hour[hour] = usage_by_hour.get(hour, 0) + 1

        # 找到高峰时段
        peak_hours = sorted(usage_by_hour.items(), key=lambda x: x[1], reverse=True)[:3]

        return {
            "device_id": device_id,
            "peak_hours": [h for h, _ in peak_hours],
            "total_events": len(events),
            "pattern": "工作日晚间为主" if peak_hours[0][0] >= 18 else "全天均匀"
        }

# modules/control_agent/plugins/report_plugin.py
class ReportGeneratorPlugin(AgentPlugin):
    """报告生成插件"""

    @property
    def name(self) -> str:
        return "报告生成专家"

    async def get_tools(self) -> List[Dict]:
        return [
            {
                "type": "function",
                "function": {
                    "name": "generate_html_report",
                    "description": "生成 HTML 格式报告",
                    "parameters": {
                        "type": "object",
                        "properties": {
                            "data": {"type": "object"},
                            "title": {"type": "string"}
                        },
                        "required": ["data", "title"]
                    }
                }
            }
        ]

    async def on_tool_call(self, tool_name: str, args: Dict) -> Optional[Dict]:
        if tool_name == "generate_html_report":
            html = await self._generate_report(args["data"], args["title"])
            return {
                "tool": tool_name,
                "result": {"html": html, "file_path": "/tmp/report.html"}
            }
        return None

# modules/control_agent/plugins/device_plugin.py
class DeviceControlPlugin(AgentPlugin):
    """设备控制插件"""

    def __init__(self, device_port: "DevicePort"):
        self.device_port = device_port

    @property
    def name(self) -> str:
        return "设备控制专家"

    async def get_tools(self) -> List[Dict]:
        return [
            {
                "type": "function",
                "function": {
                    "name": "control_device",
                    "description": "控制智能设备",
                    "parameters": {
                        "type": "object",
                        "properties": {
                            "device_id": {"type": "string"},
                            "action": {"type": "string"},
                            "args": {"type": "object"}
                        },
                        "required": ["device_id", "action"]
                    }
                }
            }
        ]

    async def on_tool_call(self, tool_name: str, args: Dict) -> Optional[Dict]:
        if tool_name == "control_device":
            result = await self.device_port.execute(Action(
                target=args["device_id"],
                name=args["action"],
                args=args.get("args", {})
            ))
            return {
                "tool": tool_name,
                "result": result
            }
        return None
```

#### 组装使用

```python
# app/main.py
async def create_composable_agent():
    """创建可组合 Agent"""

    # 创建插件
    analysis_plugin = DataAnalysisPlugin(memory_port)
    report_plugin = ReportGeneratorPlugin()
    device_plugin = DeviceControlPlugin(device_port)

    # 组装 Agent
    agent = ComposableAgent(
        plugins=[analysis_plugin, report_plugin, device_plugin],
        llm_client=llm_client,
        memory_port=memory_port
    )

    await agent.initialize()

    return agent

# 使用
agent = await create_composable_agent()
result = await agent.run(
    "分析客厅灯光使用习惯，生成 HTML 报告，并调整为推荐亮度"
)

# 内部执行流程：
# 1. LLM 推理 → 调用 analyze_usage_pattern
# 2. DataAnalysisPlugin 执行分析
# 3. LLM 推理 → 调用 generate_html_report
# 4. ReportGeneratorPlugin 生成报告
# 5. LLM 推理 → 调用 control_device
# 6. DeviceControlPlugin 控制设备
# 7. 返回最终结果
```

---

## 六、【性能优化】事件流架构：让进度"看得见"

### 问题：现有方案的"黑盒"

```python
# 现状：用户只能等
async def run_agent(user_input: str) -> str:
    # ... 内部执行 30 秒 ...
    return "已完成"  # ❌ 用户不知道发生了什么
```

### 方案：Tarko 的事件流 + SSE（体验提升）

#### 核心设计

```python
# modules/control_agent/application/event_stream.py
from enum import Enum
from typing import AsyncIterator, Dict, Any
import asyncio

class EventType(Enum):
    # 生命周期事件
    AGENT_RUN_START = "agent_run_start"
    AGENT_RUN_END = "agent_run_end"

    # 推理事件
    ASSISTANT_THINKING = "assistant_thinking"
    ASSISTANT_MESSAGE = "assistant_message"

    # 工具事件
    TOOL_CALL = "tool_call"
    TOOL_RESULT = "tool_result"

    # 进度事件
    PLAN_START = "plan_start"
    PLAN_UPDATE = "plan_update"
    PLAN_FINISH = "plan_finish"

    # 最终结果
    FINAL_ANSWER = "final_answer"

@dataclass
class AgentEvent:
    type: EventType
    data: Dict[str, Any]
    timestamp: float = field(default_factory=time.time)

class EventStreamAgent:
    """支持事件流的 Agent"""

    def __init__(self, base_agent: "ComposableAgent"):
        self.base_agent = base_agent
        self.event_queue = asyncio.Queue()

    async def run_streaming(
        self,
        user_input: str
    ) -> AsyncIterator[AgentEvent]:
        """流式执行 Agent"""

        # 发送开始事件
        await self._emit(EventType.AGENT_RUN_START, {
            "user_input": user_input
        })

        # 启动后台任务执行 Agent
        task = asyncio.create_task(
            self._run_agent_background(user_input)
        )

        # 持续产出事件
        while True:
            try:
                event = await asyncio.wait_for(
                    self.event_queue.get(),
                    timeout=0.5
                )
                yield event

                # 结束条件
                if event.type == EventType.AGENT_RUN_END:
                    break
            except asyncio.TimeoutError:
                # 心跳事件
                yield AgentEvent(
                    type=EventType.SYSTEM,
                    data={"message": "heartbeat"}
                )

        await task

    async def _run_agent_background(self, user_input: str):
        """后台执行 Agent"""
        try:
            # 执行 Agent（带钩子）
            result = await self._execute_with_hooks(user_input)

            # 发送最终结果
            await self._emit(EventType.FINAL_ANSWER, {
                "content": result
            })

        finally:
            # 发送结束事件
            await self._emit(EventType.AGENT_RUN_END, {
                "status": "completed"
            })

    async def _execute_with_hooks(self, user_input: str) -> str:
        """执行 Agent 并发送事件"""

        # Hook: 计划生成
        await self._emit(EventType.PLAN_START, {
            "message": "正在生成执行计划..."
        })

        plan = await self.base_agent.generate_plan(user_input)

        await self._emit(EventType.PLAN_UPDATE, {
            "plan": plan,
            "progress": 0.2
        })

        # Hook: 工具调用
        for i, step in enumerate(plan.steps):
            await self._emit(EventType.TOOL_CALL, {
                "tool_name": step.tool,
                "args": step.args,
                "step": i + 1,
                "total": len(plan.steps)
            })

            result = await self.base_agent.execute_tool(step.tool, step.args)

            await self._emit(EventType.TOOL_RESULT, {
                "tool_name": step.tool,
                "result": result,
                "progress": (i + 1) / len(plan.steps)
            })

        await self._emit(EventType.PLAN_FINISH, {
            "message": "计划执行完成"
        })

        # 生成最终答案
        return await self.base_agent.generate_answer()

    async def _emit(self, event_type: EventType, data: Dict[str, Any]):
        """发送事件"""
        await self.event_queue.put(AgentEvent(
            type=event_type,
            data=data
        ))
```

#### SSE 接口

```python
# interfaces/web/router.py
from fastapi import FastAPI
from fastapi.responses import StreamingResponse
import json

app = FastAPI()

@app.post("/agent/stream")
async def agent_stream(request: AgentRequest):
    """SSE 流式接口"""

    agent = create_event_stream_agent()

    async def event_generator():
        async for event in agent.run_streaming(request.user_input):
            # 转换为 SSE 格式
            sse_data = f"event: {event.type.value}\n"
            sse_data += f"data: {json.dumps(event.data)}\n\n"
            yield sse_data

    return StreamingResponse(
        event_generator(),
        media_type="text/event-stream"
    )
```

#### 前端使用示例

```javascript
// 前端连接 SSE
const eventSource = new EventSource('/agent/stream', {
  method: 'POST',
  body: JSON.stringify({ user_input: '分析客厅灯光习惯' })
});

// 监听不同事件
eventSource.addEventListener('agent_run_start', (e) => {
  console.log('Agent 开始执行', JSON.parse(e.data));
});

eventSource.addEventListener('plan_update', (e) => {
  const plan = JSON.parse(e.data);
  updateUI(plan);  // 更新进度条
});

eventSource.addEventListener('tool_call', (e) => {
  const tool = JSON.parse(e.data);
  addLog(`正在调用工具: ${tool.tool_name}...`);
});

eventSource.addEventListener('tool_result', (e) => {
  const result = JSON.parse(e.data);
  updateProgress(result.progress);  // 更新进度
});

eventSource.addEventListener('final_answer', (e) => {
  const answer = JSON.parse(e.data);
  displayResult(answer.content);
  eventSource.close();
});
```

---

## 七、落地路线图

### Phase 1: P0 必做（2周）

```mermaid
gantt
    title Control Agent 技术升级路线图
    dateFormat  YYYY-MM-DD
    section P0 必做
    上下文压缩机制           :p0-1, 2025-01-15, 3d
    沙箱执行（Docker）       :p0-2, after p0-1, 4d
    多模态滑动窗口           :p0-3, after p0-2, 3d
    事件流 + SSE            :p0-4, after p0-3, 4d

    section P1 重要
    ComposableAgent 架构     :p1-1, after p0-4, 5d
    分层记忆管理             :p1-2, after p1-1, 3d
    可观测性（metrics/trace）:p1-3, after p1-2, 4d

    section P2 优化
    性能调优                 :p2-1, after p1-3, 3d
    前端 UI 集成             :p2-2, after p2-1, 3d
```

### 验收标准

#### P0 完成标准

```text
✅ 上下文压缩
- [ ] 自动压缩触发（Token 使用率 > 80%）
- [ ] 手动压缩命令（/compact）
- [ ] 压缩后上下文 < 原始 50%
- [ ] 重要信息保留率 > 95%

✅ 沙箱执行
- [ ] Docker 沙箱隔离
- [ ] CPU/内存/超时限制
- [ ] 文件系统只读/可写模式
- [ ] 网络禁用
- [ ] 恶意代码无法逃逸

✅ 多模态窗口
- [ ] 图片数量限制（max 3 张）
- [ ] 旧图片替换为描述
- [ ] Tool 结果保留最近 10 个
- [ ] 上下文不超出窗口

✅ 事件流
- [ ] SSE 接口正常工作
- [ ] 前端实时显示进度
- [ ] 支持 8+ 种事件类型
- [ ] 心跳机制防止超时
```

---

## 八、预期"WOW时刻"场景

### 场景 1：智能压缩，永不"失忆"

```text
用户："帮我分析最近一个月的客厅活动，找出规律"

传统 Agent：
- ❌ 10 轮对话后上下文溢出
- ❌ 丢失历史信息，重复询问

MOYAN Control Agent：
- ✅ 自动压缩历史对话
- ✅ 保留关键信息（时间、地点、人物）
- ✅ 50 轮对话依然流畅
- 🎉 用户："它居然记得我一个月前说的话！"
```

### 场景 2：沙箱保护，安全执行代码

```text
用户："帮我写个 Python 脚本统计设备数量"

传统 Agent：
- ❌ 直接 exec() 执行
- ❌ 恶意代码可以删文件

MOYAN Control Agent：
- ✅ 在 Docker 沙箱中执行
- ✅ 限制 CPU/内存/网络
- ✅ 只读文件系统
- 🎉 用户："我可以放心让它执行任何代码！"
```

### 场景 3：多专家协作，一次搞定复杂任务

```text
用户："分析客厅灯光习惯 → 生成 HTML 报告 → 调整为推荐亮度"

传统 Agent：
- ❌ 单 Agent 处理混乱
- ❌ Tool 调用顺序错乱
- ❌ 需要多轮对话

MOYAN Control Agent：
- ✅ 3 个专家 Agent 并行工作
  - DataAnalysisPlugin：分析习惯
  - ReportGeneratorPlugin：生成报告
  - DeviceControlPlugin：调整设备
- ✅ 一次请求完成所有任务
- 🎉 用户："它居然一次就把三件事都做完了！"
```

### 场景 4：实时反馈，进度可见

```text
用户："帮我生成一个包含视频分析的完整报告"

传统 Agent：
- ❌ 等待 30 秒，不知道在干什么
- ❌ 看起来像"卡死"

MOYAN Control Agent：
- ✅ 实时 SSE 事件流
  - "正在分析视频..."（进度 20%）
  - "已提取 15 个关键帧"（进度 50%）
  - "正在生成报告..."（进度 80%）
  - "报告已生成"（进度 100%）
- 🎉 用户："我能看到它在一步步工作，太放心了！"
```

---

## 九、关键代码索引

```text
modules/control_agent/
├── application/
│   ├── context_compressor.py         # 上下文压缩（Codex 移植）
│   ├── layered_memory.py             # 分层记忆（UI-TARS 移植）
│   ├── multimodal_window.py          # 多模态窗口
│   ├── composable_agent.py           # 可组合 Agent（UI-TARS 移植）
│   └── event_stream.py               # 事件流架构（Tarko 移植）
├── infra/
│   └── sandbox.py                    # Docker 沙箱（Codex 思路）
├── plugins/
│   ├── analysis_plugin.py            # 数据分析插件
│   ├── report_plugin.py              # 报告生成插件
│   └── device_plugin.py              # 设备控制插件
└── docs/
    └── 07-Agent_Tech_Benchmark.md    # 本文档
```

---

## 十、总结：从"能用"到"好用"的跨越

| 维度 | 传统 Agent | MOYAN Control Agent | 提升 |
|-----|-----------|-------------------|------|
| **上下文管理** | 无限膨胀 → 崩溃 | 自动压缩 + 分层记忆 | 10倍对话轮数 |
| **安全性** | 裸奔执行 | Docker 沙箱隔离 | 零风险 |
| **多任务** | 单线程顺序 | 多 Agent 并行 | 3倍速度 |
| **用户体验** | 黑盒等待 | 实时进度反馈 | 焦虑感 -80% |
| **可靠性** | 经常卡死 | 事件流 + 心跳 | 稳定性 5倍 |

**最终目标**：让用户惊呼"它居然能做这个！"而不是"怎么又卡了..."

---

## 附录：技术参考

- **OpenAI Codex**：https://github.com/openai/codex
- **UI-TARS**：https://github.com/bytedance/UI-TARS-desktop
- **MOYAN 视觉记忆中枢**：`docs/视觉长期记忆AI中枢需求分析及架构设计.md`
- **Control Agent 04 方案**：`modules/control_agent/docs/04-Agent_Flow.md`
