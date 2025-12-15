# GLM E2E 测试指南

本文档介绍如何运行 GLM (智谱AI) 的端到端测试。

## 支持的模型

| Provider | 环境变量 | 测试模型 | 备注 |
|---------|---------|---------|------|
| GLM (智谱AI) | `E2E_GLM=1` | `glm-4.6` | 使用内置凭证 |

## 快速开始

### 1. 安装依赖

```bash
# 安装 lite_llm 和其他依赖
pip install litellm httpx
```

### 2. 运行 GLM 测试（内置凭证）

```bash
# 设置环境变量
export E2E_GLM=1

# 运行 Simple Mode 测试
cd MOYAN_Agent_Infra && pytest -q modules/control_agent/tests/integration/test_glm_e2e.py::test_glm_e2e_simple_direct_answer -v

# 运行 Complex Mode 测试
pytest -q modules/control_agent/tests/integration/test_glm_e2e.py::test_glm_e2e_complex_planning -v

# 运行所有 GLM 测试
pytest -q modules/control_agent/tests/integration/test_glm_e2e.py -v
```

## 测试覆盖范围

### Simple Mode 测试
- 验证 GLM 直接回答功能
- 检查响应非空且有意义
- 验证 trace_id 生成和追踪

### Complex Mode 测试
- 验证 GLM 计划生成
- 检查执行流程和确认机制
- 测试多步骤设备控制场景

## 手动测试

运行 Python 脚本进行快速验证：

```bash
cd MOYAN_Agent_Infra/modules/control_agent/tests/integration
python test_glm_e2e.py
```

## 故障排除

### 常见问题

1. **ModuleNotFoundError: No module named 'litellm'**
   ```bash
   pip install litellm
   ```

2. **GLM API 调用失败**
   - 检查网络连接
   - 确认 API 凭证有效
   - 查看详细错误信息

3. **响应为空**
   - 检查模型是否支持聊天功能
   - 验证消息格式是否正确

### 调试模式

添加 `-s` 标志查看详细输出：

```bash
pytest -q modules/control_agent/tests/integration/test_glm_e2e.py -v -s
```

## Pytest 插件屏蔽与推荐运行方式

在带有 ROS/ament 插件的环境中，pytest 收集可能触发未知 hook 错误。建议运行本目录或全量测试时先禁用自动插件加载，并指定本地 uv 缓存目录：

```bash
PYTEST_DISABLE_PLUGIN_AUTOLOAD=1 UV_CACHE_DIR=.cache/uv uv run pytest modules/control_agent/tests/integration -q
```

如需联动其他模块测试（如 memorization_agent），保持相同环境变量，追加路径或使用 `-k` 过滤即可。

## 架构说明

### LiteLLM 集成
- 使用 `litellm` 包统一 LLM Provider 接口
- 自动处理认证和 API 调用细节
- 支持流式响应和工具调用（预留）

### 测试架构
```
Test Runner → LiteLLMAdapter → StateMachine → GLM API
               ↓
            Dummy Memory + Dummy Device (隔离外部依赖)
```

### 可观测性
- 所有测试自动生成 trace_id
- 支持日志记录和指标收集
- 与现有监控系统无缝集成
