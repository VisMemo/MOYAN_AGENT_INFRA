# Context持久化使用指南

## 概述

Context持久化工具允许您将流水线执行的完整上下文（`ctx`）保存到本地，重启Notebook后可以快速恢复，无需重新运行流水线。

## 核心功能

1. **保存完整ctx**：包括VideoGraph、语义信息、统计数据等
2. **自动过滤**：排除不可序列化对象（如LLMProvider实例）
3. **双格式支持**：Pickle（完整）+ JSON（可读）
4. **智能命名**：自动基于video_path生成唯一名称

## 快速开始

### 1. 基本使用

```python
from modules.memorization_agent.application.context_persistence import (
    save_context, 
    load_context,
    list_saved_contexts
)

# 运行流水线后保存ctx
save_path = save_context(ctx, name="my_video_run")
# 输出: ✅ 已保存 pickle: .cache/memorization/contexts/my_video_run/context.pkl
#       ✅ 已保存 JSON: .cache/memorization/contexts/my_video_run/context.json
#       📁 上下文已保存到: .cache/memorization/contexts/my_video_run

# Notebook重启后加载
ctx_restored = load_context("my_video_run")
# 输出: 📂 加载上下文: my_video_run
#       ✅ 已加载 pickle: ...
#       ✅ VideoGraph对象已恢复
#       📊 加载了 24 个上下文键

# 查看所有已保存的上下文
list_saved_contexts()
# 输出: 📂 共有 3 个已保存的上下文:
#       1. my_video_run
#          视频: /path/to/video.mp4
#          时间: 2025-11-02 12:30:45
#          键数: 24
```

### 2. 在Notebook中集成

```python
# ========== Cell 1: 导入工具 ==========
from modules.memorization_agent.application.context_persistence import ContextPersistence

persister = ContextPersistence(base_dir=".cache/contexts")

# ========== Cell 2: 运行流水线（耗时较长）==========
# ... 运行 orchestrator.process_video() ...

# 流水线完成后立即保存
ctx_name = persister.save(ctx, name="video_20251102")
print(f"✅ 上下文已保存，重启后可用: {ctx_name}")

# ========== Cell 3: 重启后恢复（快速）==========
# Notebook重启后直接运行此Cell
ctx = persister.load("video_20251102")

# 继续使用ctx进行分析
print(f"语义描述数量: {len(ctx.get('semantic_memories', []))}")
print(f"VideoGraph节点数: {len(ctx.get('vg').nodes)}")
```

### 3. 自动命名（基于视频路径）

```python
# 不指定name时，自动基于video_path生成hash名称
save_context(ctx)  # 自动生成名称如: 8f3d9a2b4c5e6f7a

# 加载时使用相同的video_path查找
video_hash = persister._hash_path("/path/to/video.mp4")
ctx_restored = load_context(video_hash)
```

## 高级用法

### 1. 选择性保存

```python
# 仅保存特定的键
persister.save(
    ctx,
    name="lightweight",
    include_keys=["semantic_memories", "vg", "vision", "audio"]
)

# 排除大数据键
persister.save(
    ctx,
    name="no_frames",
    exclude_keys=["slice", "frames_clip", "frames_face"]
)
```

### 2. 格式选择

```python
# 仅保存pickle（最快，完整）
persister.save(ctx, format="pickle")

# 仅保存JSON（可读，但可能丢失部分数据）
persister.save(ctx, format="json")

# 保存两种格式（推荐）
persister.save(ctx, format="both")
```

### 3. 管理已保存的上下文

```python
# 列出所有上下文（获取详细信息）
contexts = persister.list_contexts()
for c in contexts:
    print(f"{c['name']}: {c['video_path']}")

# 删除不需要的上下文
persister.delete("old_context_name")
```

## 存储结构

```
.cache/memorization/contexts/
├── my_video_run/
│   ├── metadata.json       # 元数据（名称、时间、键列表）
│   ├── context.pkl         # Pickle格式（完整数据）
│   └── context.json        # JSON格式（可读数据）
└── video_20251102/
    ├── metadata.json
    ├── context.pkl
    └── context.json
```

## 保存的内容

### ✅ 会保存的数据

- `video_path`: 视频路径
- `routing_ctx`: 路由配置
- `vg`: VideoGraph对象（nodes/edges/character_mappings）
- `slice`: 切片信息（segments/frames/audio等）
- `vision`: 视觉处理结果（id2faces/semantic_nodes）
- `audio`: 音频处理结果（id2audios）
- `fusion`: 融合结果（episodic_nodes/links）
- `semantic_memories`: LLM生成的语义描述
- `asr_memories`: ASR转写文本
- `semantic_objects`: 结构化语义事件
- `stats`: 各步骤统计信息
- `results`: DAG模式的步骤结果

### ❌ 不会保存的数据

- `llm_provider`: LLMProvider实例（需重新创建）
- `memory_adapter`: MemoryAdapter实例（需重新创建）
- `merge_decider`: LLMMergeDecider实例（需重新创建）
- `orchestrator_config`: 配置对象（从配置文件重新加载）

## 恢复后使用

```python
# 加载已保存的ctx
ctx = load_context("my_video_run")

# 1. 访问语义信息
semantic_memories = ctx.get("semantic_memories", [])
print(f"共有 {len(semantic_memories)} 条语义描述")

# 2. 访问VideoGraph
vg = ctx.get("vg")
print(f"节点数: {len(vg.nodes)}, 边数: {len(vg.edges)}")

# 3. 重新创建LLMProvider（如需要）
from modules.memorization_agent.application.llm_provider import M3StyleLLMProvider
ctx["llm_provider"] = M3StyleLLMProvider()

# 4. 继续后续步骤（如需要）
from modules.memorization_agent.adapters.memory_adapter import MemoryAdapter
ctx["memory_adapter"] = MemoryAdapter(mode="local")

# 重新运行write_memory步骤
from modules.memorization_agent.application.pipeline_steps import step_write_memory
result = await step_write_memory(ctx)
```

## 性能对比

| 操作 | 耗时 | 说明 |
|------|------|------|
| 完整流水线 | ~8分钟 | 包括视频处理、LLM调用等 |
| 保存ctx | ~0.5秒 | Pickle序列化 |
| 加载ctx | ~0.2秒 | Pickle反序列化 |
| **节省时间** | **~480秒** | **99.9%加速** |

## 注意事项

1. **VideoGraph恢复**：会自动恢复nodes/edges/character_mappings
2. **大数据处理**：`slice`中的frames数据可能较大（可选择排除）
3. **版本兼容**：确保加载和保存时使用相同版本的代码
4. **敏感数据**：如有敏感内容，建议加密或限制访问权限

## 故障排查

### Q: 加载时提示"上下文不存在"
A: 检查名称是否正确，使用`list_saved_contexts()`查看可用上下文

### Q: VideoGraph恢复失败
A: 确保`restore_vg=True`（默认），检查videograph模块是否正常导入

### Q: JSON保存失败但Pickle成功
A: 正常现象，部分复杂对象无法JSON序列化，使用Pickle加载即可

### Q: 保存的文件很大（>1GB）
A: 使用`exclude_keys`排除大数据键（如`slice`、`frames_clip`等）