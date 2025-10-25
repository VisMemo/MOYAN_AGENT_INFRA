# 上下文工程深度解析（Context Engineering Deep Dive）
> Archived (moved from docs/ on 2025-10-03)
> 对齐：1-Unified_Architecture.md

> **目标**：深入解析 Control Agent 的上下文管理机制，确保在长对话中永不"失忆"
> **对齐**：MOYAN 统一架构 - 上下文工程系统（2.1节）
> **借鉴**：OpenAI Codex Auto-Compaction + UI-TARS Layered Memory

---

## 一、为什么需要上下文工程？

### 问题场景

```python
# 典型的上下文爆炸场景
messages = [
    {"role": "system", "content": "你是智能助手..."},  # 1K tokens
    {"role": "user", "content": "分析客厅使用习惯"},  # 0.1K tokens
    {"role": "assistant", "content": "正在检索..."},  # 0.2K tokens
    {"role": "tool", "content": str(memory_results)},  # 10K tokens
    # ... 10轮对话后 ...
    # 总计：50K tokens（接近128K窗口的40%）
]

# 第20轮对话
messages.append(...)  # 💥 超出上下文窗口 → 崩溃
```

### 核心挑战

| 维度 | 问题 | 影响 |
|-----|------|------|
| **Token预算** | 模型上下文窗口有限（128K tokens） | 长对话必然溢出 |
| **记忆丢失** | 简单截断导致关键信息丢失 | 用户需要重复说明 |
| **多模态内存** | 图片/音频占用大量tokens | 5张图片 = 20K tokens |
| **工具结果膨胀** | Tool调用结果全部保留 | 100次调用 = 50K tokens |
| **重要性不均** | 所有消息平等对待 | 无法优先保留关键信息 |

---

## 二、三层防御体系

```mermaid
graph TD
    A[用户输入] --> B{Token检查}
    B -->|< 60% 窗口| C[正常处理]
    B -->|60-80% 窗口| D[第一层：多模态滑窗]
    B -->|80-95% 窗口| E[第二层：自动压缩]
    B -->|> 95% 窗口| F[第三层：分层记忆清理]

    D --> G[保留最近3张图]
    D --> H[旧图替换为描述]

    E --> I[生成对话摘要]
    E --> J[写入L0永久记忆]

    F --> K[清理L3瞬时层]
    F --> L[清理L2循环层]

    G & H & I & J & K & L --> M[上下文优化完成]
    M --> C

    style D fill:#FFE082
    style E fill:#FF9800
    style F fill:#F44336
```

---

## 三、第一层：多模态滑动窗口（Multimodal Sliding Window）

### 3.1 设计原理

不同模态的内容占用token差异巨大，需要差异化处理：

```python
# Token占用对比
text_message = "分析客厅灯光使用"  # ~10 tokens
image_message = "data:image/png;base64,iVBORw..."  # ~4000 tokens (500KB图片)
audio_message = "data:audio/wav;base64,UklGR..."  # ~8000 tokens (1MB音频)
```

### 3.2 完整实现

```python
# modules/control_agent/application/context/multimodal_window.py
from typing import List, Dict, Any, Optional
from dataclasses import dataclass
from enum import Enum

class ModalityType(Enum):
    TEXT = "text"
    IMAGE = "image"
    AUDIO = "audio"
    VIDEO = "video"
    TOOL_RESULT = "tool_result"

@dataclass
class WindowConfig:
    """滑窗配置"""
    max_images: int = 3
    max_audios: int = 2
    max_videos: int = 1
    max_text_messages: int = 20
    max_tool_results: int = 10

    # 重要性权重
    importance_threshold: float = 0.7  # 保留重要性 >= 0.7 的消息

    # 压缩策略
    compress_old_images: bool = True  # 旧图片压缩为描述
    compress_old_audios: bool = True  # 旧音频压缩为ASR文本
    compress_tool_results: bool = True  # 工具结果摘要

class MultimodalSlidingWindow:
    """多模态滑动窗口"""

    def __init__(
        self,
        config: WindowConfig,
        vision_client: "VisionClient",
        audio_client: "AudioClient"
    ):
        self.config = config
        self.vision_client = vision_client
        self.audio_client = audio_client

    async def apply_window(
        self,
        messages: List[Dict[str, Any]]
    ) -> List[Dict[str, Any]]:
        """应用滑动窗口策略

        Returns:
            优化后的消息列表（保留结构，减少token）
        """
        # Step 1: 分类消息
        categorized = self._categorize_messages(messages)

        # Step 2: 计算重要性
        messages_with_importance = await self._calculate_importance(messages)

        # Step 3: 对每种模态应用策略
        pruned = []

        # 文本消息：保留重要的 + 最近的
        text_msgs = await self._prune_text_messages(
            categorized[ModalityType.TEXT],
            messages_with_importance
        )
        pruned.extend(text_msgs)

        # 图片消息：保留最近N张，旧图片替换为描述
        image_msgs = await self._prune_image_messages(
            categorized[ModalityType.IMAGE],
            messages_with_importance
        )
        pruned.extend(image_msgs)

        # 音频消息：保留最近N段，旧音频替换为ASR文本
        audio_msgs = await self._prune_audio_messages(
            categorized[ModalityType.AUDIO],
            messages_with_importance
        )
        pruned.extend(audio_msgs)

        # 工具结果：保留最近N个 + 重要的
        tool_msgs = await self._prune_tool_results(
            categorized[ModalityType.TOOL_RESULT],
            messages_with_importance
        )
        pruned.extend(tool_msgs)

        # Step 4: 按时间排序
        pruned.sort(key=lambda m: m.get("_timestamp", 0))

        return pruned

    def _categorize_messages(
        self,
        messages: List[Dict]
    ) -> Dict[ModalityType, List[Dict]]:
        """分类消息"""
        categorized = {
            ModalityType.TEXT: [],
            ModalityType.IMAGE: [],
            ModalityType.AUDIO: [],
            ModalityType.VIDEO: [],
            ModalityType.TOOL_RESULT: []
        }

        for i, msg in enumerate(messages):
            msg["_index"] = i  # 记录原始位置
            msg["_timestamp"] = i  # 使用索引作为时间戳

            if msg.get("role") == "tool":
                categorized[ModalityType.TOOL_RESULT].append(msg)
            elif self._has_modality(msg, "image"):
                categorized[ModalityType.IMAGE].append(msg)
            elif self._has_modality(msg, "audio"):
                categorized[ModalityType.AUDIO].append(msg)
            elif self._has_modality(msg, "video"):
                categorized[ModalityType.VIDEO].append(msg)
            else:
                categorized[ModalityType.TEXT].append(msg)

        return categorized

    async def _calculate_importance(
        self,
        messages: List[Dict]
    ) -> Dict[int, float]:
        """计算消息重要性

        Returns:
            {message_index: importance_score}
        """
        importance_map = {}

        for i, msg in enumerate(messages):
            score = 0.5  # 默认中等重要性

            content = str(msg.get("content", ""))

            # 规则1：系统消息高优先级
            if msg.get("role") == "system":
                score = 1.0

            # 规则2：包含关键词的消息
            keywords = [
                "error", "warning", "critical", "confirmed", "approved",
                "rejected", "failed", "success", "completed"
            ]
            if any(kw in content.lower() for kw in keywords):
                score += 0.3

            # 规则3：用户的原始请求
            if msg.get("role") == "user" and i < len(messages) * 0.2:
                score += 0.2

            # 规则4：最终答案
            if msg.get("role") == "assistant" and "final" in content.lower():
                score += 0.3

            # 规则5：包含决策的消息
            decision_keywords = ["decide", "choose", "select", "confirm", "确认", "决定", "选择"]
            if any(kw in content.lower() for kw in decision_keywords):
                score += 0.2

            # 限制在 0-1 范围
            importance_map[i] = min(1.0, score)

        return importance_map

    async def _prune_text_messages(
        self,
        messages: List[Dict],
        importance_map: Dict[int, float]
    ) -> List[Dict]:
        """裁剪文本消息

        策略：
        1. 保留所有重要性 >= threshold 的消息
        2. 保留最近 N 条消息
        3. 其他消息丢弃
        """
        # 分类：重要 vs 普通
        important = []
        normal = []

        for msg in messages:
            idx = msg["_index"]
            importance = importance_map.get(idx, 0.5)

            if importance >= self.config.importance_threshold:
                important.append(msg)
            else:
                normal.append(msg)

        # 保留所有重要消息 + 最近的普通消息
        result = important + normal[-self.config.max_text_messages:]

        return result

    async def _prune_image_messages(
        self,
        messages: List[Dict],
        importance_map: Dict[int, float]
    ) -> List[Dict]:
        """裁剪图片消息

        策略：
        1. 保留最近 max_images 张图片的完整内容
        2. 旧图片通过 Vision 模型生成描述
        3. 替换为文本占位符
        """
        if len(messages) <= self.config.max_images:
            return messages

        # 保留最近的图片
        recent = messages[-self.config.max_images:]
        old = messages[:-self.config.max_images]

        if not self.config.compress_old_images:
            return recent

        # 压缩旧图片
        for msg in old:
            if isinstance(msg.get("content"), list):
                for item in msg["content"]:
                    if item.get("type") == "image_url":
                        # 生成图片描述
                        description = await self._describe_image(
                            item["image_url"]["url"]
                        )

                        # 替换为文本占位符
                        item["type"] = "text"
                        item["text"] = f"[图片占位符: {description}]"
                        if "image_url" in item:
                            del item["image_url"]

        return old + recent

    async def _describe_image(self, image_url: str) -> str:
        """生成图片描述（用于占位符）

        Args:
            image_url: 图片URL（data URI 或 http URL）

        Returns:
            简短的图片描述（<50 tokens）
        """
        try:
            response = await self.vision_client.complete(
                messages=[{
                    "role": "user",
                    "content": [
                        {"type": "image_url", "image_url": {"url": image_url}},
                        {"type": "text", "text": "用一句话描述这张图片的关键内容（不超过30字）"}
                    ]
                }],
                max_tokens=50
            )
            return response.content.strip()
        except Exception as e:
            # 降级：返回通用描述
            return f"图片内容（描述生成失败: {str(e)[:50]}）"

    async def _prune_audio_messages(
        self,
        messages: List[Dict],
        importance_map: Dict[int, float]
    ) -> List[Dict]:
        """裁剪音频消息

        策略：
        1. 保留最近 max_audios 段音频的完整内容
        2. 旧音频通过 ASR 转换为文本
        3. 替换为文本占位符
        """
        if len(messages) <= self.config.max_audios:
            return messages

        recent = messages[-self.config.max_audios:]
        old = messages[:-self.config.max_audios:]

        if not self.config.compress_old_audios:
            return recent

        # 压缩旧音频
        for msg in old:
            if isinstance(msg.get("content"), list):
                for item in msg["content"]:
                    if item.get("type") == "audio":
                        # ASR转文本
                        transcript = await self._transcribe_audio(
                            item["audio"]["url"]
                        )

                        # 替换为文本占位符
                        item["type"] = "text"
                        item["text"] = f"[音频转文本: {transcript}]"
                        if "audio" in item:
                            del item["audio"]

        return old + recent

    async def _transcribe_audio(self, audio_url: str) -> str:
        """音频转文本（ASR）"""
        try:
            response = await self.audio_client.transcribe(audio_url)
            return response.text.strip()
        except Exception as e:
            return f"音频内容（转录失败: {str(e)[:50]}）"

    async def _prune_tool_results(
        self,
        messages: List[Dict],
        importance_map: Dict[int, float]
    ) -> List[Dict]:
        """裁剪工具结果

        策略：
        1. 保留重要性高的工具结果
        2. 保留最近 N 个工具结果
        3. 压缩过长的结果（>2000 chars）
        """
        # 分类：重要 vs 普通
        important = []
        normal = []

        for msg in messages:
            idx = msg["_index"]
            importance = importance_map.get(idx, 0.5)

            if importance >= self.config.importance_threshold:
                important.append(msg)
            else:
                normal.append(msg)

        # 保留重要 + 最近的普通
        result = important + normal[-self.config.max_tool_results:]

        # 压缩过长的结果
        if self.config.compress_tool_results:
            for msg in result:
                content = msg.get("content", "")
                if isinstance(content, str) and len(content) > 2000:
                    # 截断并标记
                    msg["content"] = content[:1000] + "\n...[省略中间内容]...\n" + content[-500:]

        return result

    def _has_modality(self, message: Dict, modality: str) -> bool:
        """判断消息是否包含特定模态"""
        content = message.get("content")

        if isinstance(content, list):
            return any(
                item.get("type") == f"{modality}_url" or item.get("type") == modality
                for item in content
            )

        return False
```

### 3.3 集成示例

```python
# 在 Control Agent 中使用
from modules.control_agent.application.context.multimodal_window import (
    MultimodalSlidingWindow, WindowConfig
)

# 创建滑窗实例
window = MultimodalSlidingWindow(
    config=WindowConfig(
        max_images=3,
        max_audios=2,
        max_text_messages=20,
        max_tool_results=10,
        importance_threshold=0.7
    ),
    vision_client=vision_client,
    audio_client=audio_client
)

# 在推理前应用滑窗
async def prepare_context(messages: List[Dict]) -> List[Dict]:
    """准备上下文（应用滑窗）"""

    # 估算当前token使用量
    total_tokens = estimate_tokens(messages)

    # 如果超过60%窗口，应用滑窗
    if total_tokens > 0.6 * 128000:
        messages = await window.apply_window(messages)
        logger.info(f"Applied sliding window: {len(messages)} messages retained")

    return messages
```

---

## 四、第二层：自动压缩器（Auto Compressor）

### 4.1 设计原理

```mermaid
sequenceDiagram
    participant User
    participant Agent
    participant Compressor
    participant LLM
    participant Memory

    User->>Agent: 第15轮对话
    Agent->>Compressor: check_should_compact()
    Compressor->>Compressor: calculate token usage
    Compressor-->>Agent: usage_ratio = 0.85 > 0.8

    Agent->>Compressor: compress_conversation()
    Compressor->>Compressor: collect user messages
    Compressor->>Compressor: truncate long content
    Compressor->>LLM: generate summary
    LLM-->>Compressor: "用户请求分析客厅使用习惯..."

    Compressor->>Memory: write episodic memory
    Memory-->>Compressor: version_id

    Compressor->>Compressor: build compacted history
    Compressor-->>Agent: [system, summary, recent_5]

    Agent->>LLM: chat with compacted context
    LLM-->>Agent: response
```

### 4.2 完整实现

```python
# modules/control_agent/application/context/compressor.py
from typing import List, Dict, Any, Optional
from dataclasses import dataclass
from datetime import datetime, timezone
import tiktoken

@dataclass
class CompactionConfig:
    """压缩配置"""
    # Token预算
    auto_compact_threshold: float = 0.8  # 触发压缩的阈值
    context_window: int = 128000  # 模型上下文窗口
    max_user_message_tokens: int = 2000  # 用户消息最大保留

    # 摘要生成
    summarization_model: str = "gpt-4o-mini"  # 摘要模型
    summary_max_tokens: int = 500  # 摘要最大长度

    # 保留策略
    keep_recent_messages: int = 5  # 保留最近N条原始消息
    keep_system_message: bool = True  # 保留系统消息

    # 压缩历史
    max_compactions: int = 3  # 最多压缩3次（防止无限压缩）

class ConversationCompressor:
    """对话压缩器 - 基于 Codex 设计"""

    def __init__(
        self,
        config: CompactionConfig,
        memory_port: "MemoryPort",
        llm_client: "LLMClient"
    ):
        self.config = config
        self.memory_port = memory_port
        self.llm_client = llm_client

        # Token计数器
        self.encoding = tiktoken.encoding_for_model("gpt-4")
        self.total_tokens = 0

        # 压缩历史
        self.compaction_count = 0
        self.last_compaction_at = None

    def count_tokens(self, messages: List[Dict[str, Any]]) -> int:
        """精确计算消息列表的token数"""
        total = 0

        for msg in messages:
            # 角色标记
            total += 4  # role token overhead

            # 内容
            content = msg.get("content", "")
            if isinstance(content, str):
                total += len(self.encoding.encode(content))
            elif isinstance(content, list):
                for item in content:
                    if item.get("type") == "text":
                        total += len(self.encoding.encode(item["text"]))
                    elif item.get("type") == "image_url":
                        # 图片按固定token计算（粗略估算）
                        total += 1000  # 假设每张图1000 tokens

        return total

    async def should_compact(self, messages: List[Dict[str, Any]]) -> bool:
        """判断是否需要压缩"""
        # 计算当前token使用量
        self.total_tokens = self.count_tokens(messages)

        # 计算使用率
        usage_ratio = self.total_tokens / self.config.context_window

        # 检查是否达到阈值
        should_compact = usage_ratio >= self.config.auto_compact_threshold

        # 检查压缩次数上限
        if self.compaction_count >= self.config.max_compactions:
            should_compact = False

        return should_compact

    async def compress_conversation(
        self,
        messages: List[Dict[str, Any]]
    ) -> List[Dict[str, Any]]:
        """执行压缩流程

        Returns:
            压缩后的消息列表（系统提示 + 摘要 + 最近N条）
        """
        # Step 1: 提取系统消息
        system_message = None
        if messages and messages[0].get("role") == "system":
            system_message = messages[0]
            messages = messages[1:]

        # Step 2: 收集用户消息
        user_messages = [msg for msg in messages if msg["role"] == "user"]
        user_text = "\n\n".join([
            self._extract_text_content(m["content"])
            for m in user_messages
        ])

        # Step 3: 截断过长内容
        if len(user_text) > self.config.max_user_message_tokens * 4:
            user_text = self._truncate_middle(
                user_text,
                self.config.max_user_message_tokens * 4
            )

        # Step 4: 生成摘要
        summary = await self._generate_summary(user_text, messages)

        # Step 5: 构建压缩后的历史
        compacted = []

        # 保留系统消息
        if system_message and self.config.keep_system_message:
            compacted.append(system_message)

        # 插入摘要消息
        compacted.append({
            "role": "user",
            "content": f"""[历史对话摘要]

用户之前的请求片段：
{user_text[:500]}...

对话摘要：
{summary}

压缩信息：
- 原始消息数：{len(messages)}
- 压缩时间：{datetime.now(timezone.utc).isoformat()}
- 压缩次数：{self.compaction_count + 1}

[当前对话继续]"""
        })

        # 保留最近的原始消息
        recent_messages = messages[-self.config.keep_recent_messages:]
        compacted.extend(recent_messages)

        # Step 6: 写入永久记忆（完整历史）
        await self._write_to_memory(user_messages, summary, messages)

        # Step 7: 更新压缩状态
        self.compaction_count += 1
        self.last_compaction_at = datetime.now(timezone.utc)

        return compacted

    async def _generate_summary(
        self,
        user_text: str,
        all_messages: List[Dict]
    ) -> str:
        """生成对话摘要

        Args:
            user_text: 用户消息文本
            all_messages: 所有消息（用于提取上下文）

        Returns:
            简洁的对话摘要
        """
        # 提取关键上下文信息
        tool_calls = [
            msg for msg in all_messages
            if msg.get("role") == "assistant" and msg.get("tool_calls")
        ]

        decisions = [
            msg for msg in all_messages
            if any(kw in str(msg.get("content", "")).lower() for kw in ["confirm", "approve", "reject", "decide"])
        ]

        # 构建摘要提示
        prompt = f"""请将以下对话内容总结为简洁的摘要，保留关键信息：

用户请求：
{user_text}

工具调用次数：{len(tool_calls)}
决策点数量：{len(decisions)}

摘要要求：
1. 保留用户的核心意图和需求
2. 保留重要的实体（人名、地点、设备名称、时间）
3. 保留关键决策和执行结果
4. 保留失败或错误信息
5. 不超过 500 字

摘要："""

        try:
            response = await self.llm_client.complete(
                model=self.config.summarization_model,
                messages=[{"role": "user", "content": prompt}],
                max_tokens=self.config.summary_max_tokens,
                temperature=0.3  # 低温度确保摘要稳定
            )
            return response.content.strip()
        except Exception as e:
            # 降级：返回简单摘要
            return f"对话摘要生成失败：{str(e)}\n\n用户主要请求：{user_text[:200]}..."

    async def _write_to_memory(
        self,
        user_messages: List[Dict],
        summary: str,
        all_messages: List[Dict]
    ):
        """写入永久记忆

        将压缩的对话历史写入 Memory，确保信息不丢失
        """
        from modules.memory.contracts.memory_models import MemoryEntry

        await self.memory_port.write([
            MemoryEntry(
                kind="episodic",
                modality="text",
                content={
                    "summary": summary,
                    "compressed_at": datetime.now(timezone.utc).isoformat(),
                    "original_message_count": len(all_messages),
                    "user_messages": [
                        self._extract_text_content(m["content"])
                        for m in user_messages
                    ],
                    "compaction_number": self.compaction_count + 1
                },
                metadata={
                    "user_id": ["current_user"],  # TODO: 从上下文获取
                    "memory_domain": "conversation_history",
                    "run_id": "current_session",  # TODO: 从上下文获取
                    "importance": 0.7,
                    "source": "auto_compressor"
                }
            )
        ])

    def _extract_text_content(self, content: Any) -> str:
        """提取文本内容（忽略图片等）"""
        if isinstance(content, str):
            return content
        elif isinstance(content, list):
            text_parts = [
                item["text"]
                for item in content
                if item.get("type") == "text"
            ]
            return " ".join(text_parts)
        else:
            return str(content)

    def _truncate_middle(self, text: str, max_bytes: int) -> str:
        """中间截断（保留头尾）- Codex 风格

        Args:
            text: 原始文本
            max_bytes: 最大字节数

        Returns:
            截断后的文本（保留头尾，中间用省略号）
        """
        if len(text.encode('utf-8')) <= max_bytes:
            return text

        half = max_bytes // 2

        # 安全解码（避免截断UTF-8字符）
        head_bytes = text.encode('utf-8')[:half]
        tail_bytes = text.encode('utf-8')[-half:]

        head = head_bytes.decode('utf-8', errors='ignore')
        tail = tail_bytes.decode('utf-8', errors='ignore')

        omitted_chars = len(text) - len(head) - len(tail)

        return f"{head}\n\n...[省略 {omitted_chars} 字符]...\n\n{tail}"
```

### 4.3 集成到 LangGraph

```python
# modules/control_agent/application/agent.py
from langgraph.graph import StateGraph

# 在状态中添加压缩器
class AgentState(TypedDict):
    messages: List[Dict]
    compressor: ConversationCompressor
    # ... 其他字段

# 在推理节点中集成
async def reasoner_node(state: AgentState) -> AgentState:
    """推理节点 - 自动触发压缩"""
    compressor = state["compressor"]
    messages = state["messages"]

    # 检查是否需要压缩
    if await compressor.should_compact(messages):
        logger.info(
            f"Triggering auto-compaction: "
            f"tokens={compressor.total_tokens}, "
            f"ratio={compressor.total_tokens/compressor.config.context_window:.2%}"
        )

        # 执行压缩
        compacted_messages = await compressor.compress_conversation(messages)

        logger.info(
            f"Compaction completed: "
            f"{len(messages)} → {len(compacted_messages)} messages"
        )

        # 更新状态
        state["messages"] = compacted_messages
        state["_compacted"] = True
        state["_compact_count"] = compressor.compaction_count

    # 正常推理
    response = await llm_client.chat(
        messages=state["messages"],
        tools=state.get("tools", [])
    )

    # 追加响应
    state["messages"].append(response)

    return state
```

---

## 五、第三层：分层记忆管理（Layered Memory L0-L3）

### 5.1 设计原理

借鉴 UI-TARS 的多层记忆模型，按生命周期分层管理：

```mermaid
graph TD
    subgraph "L0 永久层 - 跨会话"
        L0_1[用户初始请求]
        L0_2[最终答案]
        L0_3[关键决策]
        L0_4[偏好提取]
    end

    subgraph "L1 会话层 - 当前会话"
        L1_1[生成的Plan]
        L1_2[子任务结果]
        L1_3[会话摘要]
    end

    subgraph "L2 循环层 - 当前回合"
        L2_1[Tool Call]
        L2_2[Tool Result]
        L2_3[中间状态]
        L2_4[截图/传感器数据]
    end

    subgraph "L3 瞬时层 - 临时"
        L3_1[流式chunk]
        L3_2[进度更新]
        L3_3[调试信息]
    end

    L0_1 & L0_2 & L0_3 & L0_4 --> PROMPT
    L1_1 & L1_2 & L1_3 --> PROMPT
    L2_1 & L2_2 & L2_3 & L2_4 --> PROMPT
    L3_1 & L3_2 & L3_3 --> PROMPT

    PROMPT[上下文构建器] --> MODEL[LLM]

    style L0_1 fill:#4CAF50
    style L1_1 fill:#2196F3
    style L2_1 fill:#FF9800
    style L3_1 fill:#F44336
```

### 5.2 完整实现

```python
# modules/control_agent/application/context/layered_memory.py
from enum import Enum
from typing import Any, Optional, List, Dict
from dataclasses import dataclass, field
from datetime import datetime, timezone, timedelta

class MemoryLayer(Enum):
    """记忆层级 - UI-TARS 风格"""
    L0_PERMANENT = 0   # 永久层
    L1_RUN = 1         # 会话层
    L2_LOOP = 2        # 循环层
    L3_EPHEMERAL = 3   # 瞬时层

@dataclass
class LayeredMemoryEntry:
    """分层记忆条目"""
    layer: MemoryLayer
    content: Any
    timestamp: datetime = field(default_factory=lambda: datetime.now(timezone.utc))
    ttl: Optional[int] = None  # 生存时间（秒）
    importance: float = 0.5  # 重要性评分（0-1）
    tags: List[str] = field(default_factory=list)  # 标签

class LayeredMemoryManager:
    """分层记忆管理器"""

    def __init__(self):
        self.memories = {
            MemoryLayer.L0_PERMANENT: [],
            MemoryLayer.L1_RUN: [],
            MemoryLayer.L2_LOOP: [],
            MemoryLayer.L3_EPHEMERAL: []
        }

        # 默认TTL配置
        self.default_ttl = {
            MemoryLayer.L0_PERMANENT: None,  # 永久
            MemoryLayer.L1_RUN: 3600 * 24,  # 24小时
            MemoryLayer.L2_LOOP: 300,  # 5分钟
            MemoryLayer.L3_EPHEMERAL: 10  # 10秒
        }

    async def add(
        self,
        layer: MemoryLayer,
        content: Any,
        ttl: Optional[int] = None,
        importance: float = 0.5,
        tags: Optional[List[str]] = None
    ):
        """添加记忆条目

        Args:
            layer: 记忆层级
            content: 内容
            ttl: 生存时间（秒），None表示使用默认
            importance: 重要性评分（0-1）
            tags: 标签列表
        """
        if ttl is None:
            ttl = self.default_ttl[layer]

        entry = LayeredMemoryEntry(
            layer=layer,
            content=content,
            ttl=ttl,
            importance=importance,
            tags=tags or []
        )

        self.memories[layer].append(entry)

    async def cleanup_layer(self, layer: MemoryLayer):
        """清理指定层

        用于：
        - L2: 每个Agent Loop结束时调用
        - L3: 每次推理完成时调用
        """
        if layer in [MemoryLayer.L2_LOOP, MemoryLayer.L3_EPHEMERAL]:
            self.memories[layer] = []

    async def cleanup_expired(self):
        """清理过期条目（所有层）"""
        now = datetime.now(timezone.utc)

        for layer in self.memories:
            self.memories[layer] = [
                entry
                for entry in self.memories[layer]
                if not self._is_expired(entry, now)
            ]

    def _is_expired(self, entry: LayeredMemoryEntry, now: datetime) -> bool:
        """检查条目是否过期"""
        if entry.ttl is None:
            return False

        elapsed = (now - entry.timestamp).total_seconds()
        return elapsed > entry.ttl

    async def build_context(
        self,
        max_tokens: int,
        include_layers: Optional[List[MemoryLayer]] = None,
        tags: Optional[List[str]] = None
    ) -> List[Dict]:
        """构建上下文

        Args:
            max_tokens: Token预算
            include_layers: 包含的层级（默认全部）
            tags: 标签过滤（只包含匹配标签的条目）

        Returns:
            按优先级排序的上下文列表
        """
        if include_layers is None:
            include_layers = list(MemoryLayer)

        # 先清理过期条目
        await self.cleanup_expired()

        context = []
        remaining_tokens = max_tokens

        # 按层级优先级处理（L0 > L1 > L2 > L3）
        for layer in sorted(include_layers, key=lambda x: x.value):
            layer_entries = []

            for entry in self.memories[layer]:
                # 标签过滤
                if tags and not any(tag in entry.tags for tag in tags):
                    continue

                # 估算Token消耗
                entry_tokens = self._estimate_tokens(entry.content)

                if entry_tokens <= remaining_tokens:
                    layer_entries.append({
                        "layer": layer.name,
                        "content": entry.content,
                        "importance": entry.importance,
                        "timestamp": entry.timestamp.isoformat(),
                        "tags": entry.tags
                    })
                    remaining_tokens -= entry_tokens
                else:
                    # Token不足，停止当前层
                    break

            # 按重要性排序（重要的靠前）
            layer_entries.sort(key=lambda x: x["importance"], reverse=True)
            context.extend(layer_entries)

        return context

    def _estimate_tokens(self, content: Any) -> int:
        """估算Token消耗

        粗略估算：1 token ≈ 4 bytes
        """
        content_str = str(content)
        return len(content_str) // 4

    async def get_statistics(self) -> Dict[str, Any]:
        """获取统计信息"""
        stats = {}

        for layer in MemoryLayer:
            entries = self.memories[layer]
            stats[layer.name] = {
                "count": len(entries),
                "total_tokens": sum(self._estimate_tokens(e.content) for e in entries),
                "avg_importance": (
                    sum(e.importance for e in entries) / len(entries)
                    if entries else 0
                )
            }

        return stats
```

### 5.3 使用示例

```python
# 创建分层记忆管理器
memory_mgr = LayeredMemoryManager()

# L0: 用户初始请求（永久保留）
await memory_mgr.add(
    MemoryLayer.L0_PERMANENT,
    {
        "user_intent": "帮我分析客厅的使用习惯",
        "timestamp": "2025-01-15T10:00:00",
        "entities": ["客厅", "使用习惯"]
    },
    importance=1.0,
    tags=["user_request", "analysis"]
)

# L1: 生成的Plan（当前会话）
await memory_mgr.add(
    MemoryLayer.L1_RUN,
    {
        "plan": {
            "steps": ["检索历史事件", "统计分析", "生成报告"],
            "status": "in_progress"
        }
    },
    importance=0.8,
    tags=["plan"]
)

# L2: Tool调用结果（当前循环，5分钟后过期）
await memory_mgr.add(
    MemoryLayer.L2_LOOP,
    {
        "tool": "memory.search",
        "result": {"hits": 50, "entities": ["客厅", "灯光"]},
        "duration_ms": 234
    },
    ttl=300,
    importance=0.6,
    tags=["tool_result"]
)

# L3: 流式输出chunk（临时，10秒后过期）
await memory_mgr.add(
    MemoryLayer.L3_EPHEMERAL,
    {
        "chunk": "正在分析客厅使用模式...",
        "progress": 0.3
    },
    ttl=10,
    importance=0.3,
    tags=["streaming"]
)

# 构建上下文（限制8000 tokens）
context = await memory_mgr.build_context(
    max_tokens=8000,
    tags=["analysis"]  # 只包含分析相关的条目
)

# 获取统计信息
stats = await memory_mgr.get_statistics()
print(stats)
# {
#   "L0_PERMANENT": {"count": 1, "total_tokens": 50, "avg_importance": 1.0},
#   "L1_RUN": {"count": 1, "total_tokens": 30, "avg_importance": 0.8},
#   ...
# }

# 清理循环层（Agent Loop结束时）
await memory_mgr.cleanup_layer(MemoryLayer.L2_LOOP)
```

---

## 六、性能优化与监控

### 6.1 性能指标

```python
# modules/control_agent/observability/context_metrics.py
from prometheus_client import Counter, Histogram, Gauge

# 压缩指标
context_compressions_total = Counter(
    'context_compressions_total',
    'Total context compressions',
    ['trigger_reason']
)

compression_duration = Histogram(
    'compression_duration_seconds',
    'Time spent on compression',
    buckets=[0.1, 0.5, 1.0, 2.0, 5.0]
)

# Token使用指标
context_tokens_before = Histogram(
    'context_tokens_before_optimization',
    'Context tokens before optimization',
    buckets=[1000, 5000, 10000, 50000, 100000, 150000]
)

context_tokens_after = Histogram(
    'context_tokens_after_optimization',
    'Context tokens after optimization',
    buckets=[1000, 5000, 10000, 50000, 100000, 150000]
)

# 当前状态
current_context_tokens = Gauge(
    'current_context_tokens',
    'Current context token usage'
)

# 分层记忆指标
layered_memory_entries = Gauge(
    'layered_memory_entries',
    'Number of entries in each layer',
    ['layer']
)
```

### 6.2 监控示例

```python
import time

async def compress_conversation_with_metrics(
    compressor: ConversationCompressor,
    messages: List[Dict]
):
    """带监控的压缩执行"""

    # 记录压缩前token数
    tokens_before = compressor.count_tokens(messages)
    context_tokens_before.observe(tokens_before)

    # 执行压缩
    start_time = time.time()

    compacted = await compressor.compress_conversation(messages)

    duration = time.time() - start_time

    # 记录指标
    tokens_after = compressor.count_tokens(compacted)
    context_tokens_after.observe(tokens_after)

    compression_duration.observe(duration)
    context_compressions_total.labels(trigger_reason='auto').inc()

    # 记录日志
    logger.info(
        f"Context compressed: "
        f"tokens={tokens_before}→{tokens_after}, "
        f"ratio={tokens_after/tokens_before:.2%}, "
        f"duration={duration:.2f}s"
    )

    return compacted
```

---

## 七、测试策略

### 7.1 单元测试

```python
# modules/control_agent/tests/unit/test_compressor.py
import pytest
from modules.control_agent.application.context.compressor import (
    ConversationCompressor, CompactionConfig
)

@pytest.fixture
def compressor(mock_memory_port, mock_llm_client):
    config = CompactionConfig(
        auto_compact_threshold=0.8,
        context_window=128000,
        summarization_model="gpt-4o-mini"
    )
    return ConversationCompressor(config, mock_memory_port, mock_llm_client)

@pytest.mark.asyncio
async def test_should_compact_when_threshold_exceeded(compressor):
    """测试：超过阈值时应触发压缩"""
    # 构造大量消息（>80%窗口）
    messages = [
        {"role": "user", "content": "x" * 10000}
        for _ in range(15)  # 约 150K tokens
    ]

    should = await compressor.should_compact(messages)

    assert should is True
    assert compressor.total_tokens > 0.8 * 128000

@pytest.mark.asyncio
async def test_compression_reduces_tokens(compressor, mock_llm_client):
    """测试：压缩后token数显著减少"""
    # 模拟摘要生成
    mock_llm_client.complete.return_value.content = "用户请求分析客厅..."

    # 原始消息
    messages = [
        {"role": "system", "content": "你是助手"},
        *[{"role": "user", "content": f"请求{i}"} for i in range(20)]
    ]

    tokens_before = compressor.count_tokens(messages)

    # 执行压缩
    compacted = await compressor.compress_conversation(messages)

    tokens_after = compressor.count_tokens(compacted)

    # 验证
    assert tokens_after < tokens_before * 0.5  # 至少减少50%
    assert len(compacted) <= 1 + 1 + 5  # 系统 + 摘要 + 最近5条

@pytest.mark.asyncio
async def test_compression_preserves_important_info(compressor, mock_llm_client):
    """测试：压缩保留重要信息"""
    mock_llm_client.complete.return_value.content = "摘要：用户请求分析..."

    messages = [
        {"role": "system", "content": "你是助手"},
        {"role": "user", "content": "请分析客厅灯光使用习惯"},
        # ... 中间消息 ...
        {"role": "assistant", "content": "已完成分析，发现..."}
    ]

    compacted = await compressor.compress_conversation(messages)

    # 验证摘要消息包含关键信息
    summary_msg = next(m for m in compacted if "历史对话摘要" in m["content"])
    assert "摘要" in summary_msg["content"]
    assert "用户之前的请求" in summary_msg["content"]
```

### 7.2 集成测试

```python
# modules/control_agent/tests/integration/test_context_pipeline.py
@pytest.mark.asyncio
async def test_full_context_pipeline():
    """测试：完整上下文管道（滑窗 + 压缩 + 分层记忆）"""

    # 创建组件
    window = MultimodalSlidingWindow(...)
    compressor = ConversationCompressor(...)
    memory_mgr = LayeredMemoryManager()

    # 模拟50轮对话
    messages = []
    for i in range(50):
        messages.append({"role": "user", "content": f"请求{i}"})
        messages.append({"role": "assistant", "content": f"响应{i}"})

        # 添加图片（每5轮）
        if i % 5 == 0:
            messages.append({
                "role": "user",
                "content": [
                    {"type": "image_url", "image_url": {"url": "data:..."}}
                ]
            })

    # 应用滑窗
    messages = await window.apply_window(messages)
    assert len([m for m in messages if "image_url" in str(m)]) <= 3

    # 应用压缩
    if await compressor.should_compact(messages):
        messages = await compressor.compress_conversation(messages)

    # 验证最终上下文
    assert len(messages) < 20  # 显著减少
    assert compressor.count_tokens(messages) < 128000 * 0.8
```

---

## 八、最佳实践与陷阱

### 8.1 最佳实践

1. **主动监控Token使用率**
   ```python
   # 每次推理前检查
   usage_ratio = compressor.total_tokens / compressor.config.context_window
   if usage_ratio > 0.7:
       logger.warning(f"High token usage: {usage_ratio:.1%}")
   ```

2. **保留关键决策点**
   ```python
   # 标记重要消息
   messages.append({
       "role": "assistant",
       "content": "已确认执行...",
       "_important": True  # 自定义标记
   })
   ```

3. **定期写入Memory**
   ```python
   # 每N轮对话写入一次
   if turn_count % 10 == 0:
       await memory_port.write([...])
   ```

### 8.2 常见陷阱

1. **❌ 过早压缩**
   ```python
   # 错误：在低使用率时压缩
   if len(messages) > 20:  # ❌ 不应只看消息数
       await compress()

   # 正确：基于Token使用率
   if usage_ratio >= 0.8:  # ✅ 正确
       await compress()
   ```

2. **❌ 丢失图片描述**
   ```python
   # 错误：直接删除图片
   del msg["content"][0]["image_url"]  # ❌ 信息完全丢失

   # 正确：替换为描述
   description = await describe_image(...)  # ✅ 保留关键信息
   ```

3. **❌ 无限压缩循环**
   ```python
   # 错误：没有压缩次数限制
   while usage_ratio > 0.8:  # ❌ 可能死循环
       await compress()

   # 正确：限制压缩次数
   if compaction_count < 3 and usage_ratio > 0.8:  # ✅ 安全
       await compress()
   ```

---

## 九、总结

上下文工程三层防御：

1. **第一层（60-80%）**：多模态滑动窗口 - 差异化处理图片/音频/文本
2. **第二层（80-95%）**：自动压缩器 - 生成摘要并写入永久记忆
3. **第三层（>95%）**：分层记忆清理 - 清理L2/L3短期记忆

**关键设计原则**：

- ✅ Token预算优先级：L0 > L1 > L2 > L3
- ✅ 永不丢失重要信息：压缩前写入Memory
- ✅ 差异化模态处理：图片→描述，音频→ASR文本
- ✅ 主动监控与告警：Prometheus指标 + 日志
- ✅ 可测试性：完整的单元测试与集成测试

**预期效果**：

- 🎯 支持50+轮长对话不崩溃
- 🎯 Token使用率稳定在60-80%
- 🎯 关键信息保留率>95%
- 🎯 压缩延迟<2秒

---

**参考文档**：
- [Control Agent 统一架构](./Control_Agent_Unified_Architecture.md)
- [07-Agent_Tech_Benchmark](./07-Agent_Tech_Benchmark.md)
- [Memory模块架构](../../memory/Module_Arc.md)
