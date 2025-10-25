# 配置档案 (Profiles) 指南

本文档旨在解释 `dev` 和 `prod` 两种预设配置档案（Profiles）的用途、区别以及如何使用它们。

## 1. 什么是配置档案？

配置档案（Profiles）是预先配置好的 `.yaml` 文件，它们为不同的运行环境（如本地开发和线上生产）提供了一套完整的、开箱即用的参数设置。通过使用档案，您可以在不同环境间快速切换，而无需手动修改主配置文件中的大量参数。

- **`profile.dev.yaml`**: 为本地开发和快速验证设计。
- **`profile.prod.yaml`**: 为线上生产环境设计，注重性能和可靠性。

## 2. `dev` vs `prod` 档案对比

| 参数类别 | 配置项 | `profile.dev.yaml` (开发) | `profile.prod.yaml` (生产) | 主要区别与考量 |
| :--- | :--- | :--- | :--- | :--- |
| **核心性能** | `parallel_videos` | `1` | `4` | 生产环境并发更高，以提升吞吐量。 |
| | `queue_maxsize` | `10` | `1000` | 生产环境队列更长，以应对任务峰值。 |
| | `rate_limit_per_sec` | `5` | `50` | 生产环境限速更高。 |
| **功能开关** | `enable_diarization` | `false` | `true` | 开发时默认关闭重型的说话人分离功能。 |
| | `llm_semantic.enable` | `true` | `true` | 默认都开启语义增强，但可在开发时手动关闭以加速。 |
| **日志与监控** | `sampling_log.enabled`| `false` | `true` | 生产环境默认开启采样日志用于问题追溯。 |
| | `sampling_log.sample_rate`| `1.0` | `0.1` | 生产环境只记录 10% 的运行日志，避免日志量过大。 |
| **记忆后端** | `memory.mode` | `local` | `http` | 开发时直连本地服务，生产环境通过 HTTP API 访问。 |
| **可靠性** | `step_timeout_ms` | `120000` | `60000` | 开发时超时更长，便于调试；生产时更短，快速失败。 |
| | `merge_policy.auto_apply_update`| `false` | `true` | 生产环境默认开启自动合并，减少数据冗余。 |

## 3. 如何使用

### 3.1 选择一个档案来运行

在运行 `Memorization Agent` 的相关脚本时，通过 `--config` 参数指定要使用的档案路径。

- **使用 `dev` 档案运行 E2E 示例**:
  ```bash
  python -m modules.memorization_agent.scripts.e2e_minimal_demo /path/to/video.mp4 --config MOYAN_Agent_Infra/modules/memorization_agent/config/profile.dev.yaml
  ```

- **使用 `prod` 档案启动监听服务**:
  ```bash
  python -m modules.memorization_agent.scripts.watch_and_run --config MOYAN_Agent_Infra/modules/memorization_agent/config/profile.prod.yaml
  ```

### 3.2 校验一个档案

在启动服务前，可以使用 `mema_validate_config.py` 脚本来检查档案中的配置是否合法。

```bash
# 校验 dev 档案
python -m modules.memorization_agent.scripts.mema_validate_config --config MOYAN_Agent_Infra/modules/memorization_agent/config/profile.dev.yaml

# 校验 prod 档案
python -m modules.memorization_agent.scripts.mema_validate_config --config MOYAN_Agent_Infra/modules/memorization_agent/config/profile.prod.yaml
```
如果校验通过，脚本将以退出码 `0` 结束；否则将打印错误信息并以退出码 `1` 结束。