# Memorization Agent 代码质量修复计划

## Phase 1: P0问题修复（本周，3天）

### 1.1 配置统一化（Day 1）

**目标**: 所有魔法数字迁移到配置文件

**文件**: `config/processing_config.json`（扩展）
```json
{
  "fps_fallback": 5.0,
  "slice_duration_default": 30.0,
  "streaming": {
    "similarity_threshold": 5,
    "max_frames_in_memory": 1200,
    "jpeg_quality_clip": 80,
    "jpeg_quality_face": 85
  },
  "aggregation": {
    "sample_cap": 12,
    "thumbnail_count": 3,
    "thumbnail_width": 256
  },
  "zero_shot": {
    "top_k": 1,
    "min_score": 0.25
  }
}
```

**代码修改**: `pipeline_steps.py`
- 移除所有硬编码数字
- 统一从`_ensure_processing_config(ctx)`读取
- Fallback值也从配置读取

### 1.2 异常处理规范化（Day 2）

**规则**: 替换所有裸`except Exception`为：

```python
# ❌ 禁止
try:
    risky_op()
except Exception:
    pass

# ✅ 必须
try:
    risky_op()
except SpecificError as e:
    logger.warning(f"Operation failed: {e}", exc_info=True)
    # 根据情况：重抛、降级、记录指标
    inc("mema_risky_op_failures_total")
    raise  # 或返回默认值
```

**修改清单**:
- `pipeline_steps.py`: 52处裸except
- `llm_provider.py`: 28处裸except
- `orchestrator.py`: 15处裸except

### 1.3 临时ID生成稳定化（Day 2）

**问题代码**: `pipeline_steps.py:1656`
```python
ex.id = f"tmp-extra-{idx}"  # ❌ 不稳定
```

**修复**:
```python
# 基于内容哈希
import hashlib
content_hash = hashlib.sha256(
    f"{ex.kind}:{ex.modality}:{ex.contents}:{ex.metadata.get('clip_id')}:{ex.metadata.get('timestamp')}".encode()
).hexdigest()[:16]
ex.id = f"tmp-extra-{content_hash}"
```

### 1.4 Contents字段Schema明确化（Day 3）

**创建**: `domain/models.py`
```python
from dataclasses import dataclass
from typing import List, Union

@dataclass
class NodeContents:
    """VideoGraph节点的contents字段统一schema"""
    
    # 文本节点：单一字符串
    text: str | None = None
    
    # 图像节点：URL列表
    image_urls: List[str] | None = None
    
    # 结构化节点：标签列表
    labels: List[str] | None = None
    
    @classmethod
    def from_raw(cls, raw: Any) -> 'NodeContents':
        """兼容旧格式的转换器"""
        if isinstance(raw, str):
            return cls(text=raw)
        if isinstance(raw, list):
            if all(isinstance(x, str) for x in raw):
                return cls(labels=raw)
        return cls()
```

## Phase 2: P1问题修复（下周，2天）

### 2.1 提示词外部化（Day 4）

**创建**: `prompts/llm_semantic/`目录
```
prompts/llm_semantic/
  ├── rich_context.txt
  ├── equivalence_focus.txt
  ├── strict_json.txt
  └── fallback_simple.txt
```

**修改**: `llm_provider.py`
```python
class PromptLoader:
    @staticmethod
    def load(profile: str) -> str:
        path = f"prompts/llm_semantic/{profile}.txt"
        with open(path) as f:
            return f.read()

# 使用
prompt = PromptLoader.load(profile)
```

### 2.2 动态并发控制（Day 5）

**配置**: `memorization.config.yaml`
```yaml
llm_semantic:
  concurrency:
    max_concurrent: 15
    adaptive: true  # 根据成功率动态调整
    min_concurrent: 5
    max_concurrent: 20
```

**实现**: 令牌桶 + 成功率监控

### 2.3 分层重试策略（Day 5）

**配置**: `memorization.config.yaml`
```yaml
retry_policy:
  vision:
    max_retries: 3
    backoff_base_ms: 500
  llm:
    max_retries: 2
    backoff_base_ms: 1000
  memory_write:
    max_retries: 5
    backoff_base_ms: 200
```

## Phase 3: 架构重构（下下周，3天）

### 3.1 配置层级统一

创建统一配置加载器:
```python
class ConfigLoader:
    """统一配置优先级：
    1. routing_ctx (运行时动态)
    2. memorization.config.yaml (持久化配置)
    3. processing_config.json (处理参数)
    4. 环境变量 (兜底)
    """
    def get(self, path: str, default: Any = None) -> Any:
        # 实现配置查找链
        pass
```

### 3.2 异常分层

```python
class MemorizationError(Exception):
    """基础异常"""

class VisionProcessingError(MemorizationError):
    """视觉处理失败"""

class LLMSemanticError(MemorizationError):
    """LLM语义增强失败"""

class MemoryWriteError(MemorizationError):
    """记忆写入失败"""
```

### 3.3 数据契约明确化

为每个模块定义清晰的输入输出契约，使用`pydantic`验证。

## 测试策略

每个修复必须配套单元测试：

```python
# test_config_override.py
def test_fps_from_config():
    """验证FPS从配置读取而非硬编码"""
    cfg = {"fps_fallback": 10.0}
    # 断言使用配置值而非5.0

# test_exception_handling.py  
def test_hash_failure_logged():
    """验证哈希失败时有日志记录"""
    # 断言异常被正确记录和上报
```

## 迁移路径

1. **Day 1**: 创建扩展配置 + 单元测试
2. **Day 2**: 修改代码读取配置（保持向后兼容）
3. **Day 3**: 异常处理规范化
4. **Day 4**: 提示词外部化
5. **Day 5**: 动态控制策略

## 兼容性保证

所有修复**必须**向后兼容：
- 旧配置文件仍然work
- 新增字段有默认值
- 环境变量作为兜底

## 验收标准

- [ ] 所有魔法数字迁移到配置
- [ ] 所有异常有明确类型和日志
- [ ] Contents字段有明确schema
- [ ] 配置优先级文档化
- [ ] 单元测试覆盖率 >80%
- [ ] 集成测试验证端到端流程
