# `memorization.config.yaml` 参数指南

本文档详细说明了 `memorization.config.yaml` 文件中所有可配置的参数。此文件是 `Memorization Agent` 的主配置文件，用于控制其核心行为，从文件监听到任务编排，再到与 `Memory` 模块的交互。

---

## 1. `watcher` - 文件监听器配置

此部分用于配置代理如何发现和处理输入文件。

| 参数 | 类型 | 默认值 | 描述 |
| :--- | :--- | :--- | :--- |
| `paths` | `list` | `[]` | 需要监听的目录路径列表。 |
| `patterns` | `list` | `["*.mp4"]` | 需要处理的文件的 glob 匹配模式。 |
| `ignore` | `list` | `[]` | 需要忽略的文件的 glob 匹配模式。 |
| `stability_window_sec` | `integer` | `5` | 文件大小在此秒数内无变化，才被视作“稳定”并进行处理。设为 `0` 可立即处理。 |
| `state_file` | `string` | `.state/memorization_watcher.json` | 用于持久化 Watcher 状态的文件路径，确保重启后不重复处理已发现的任务。 |
| `state_save_interval_sec` | `integer` | `60` | 将状态保存到 `state_file` 的时间间隔（秒）。 |

---

## 2. `routing` - 路由规则配置

此部分定义了如何根据文件路径，自动为记忆分配 `memory_domain` 和 `user_id`。

- **`rules`**: 一个规则列表，按顺序匹配。一旦匹配成功，则停止后续匹配。

每条规则包含：

| 参数 | 类型 | 描述 |
| :--- | :--- | :--- |
| `if_path_prefix` | `string` | 如果文件路径以此前缀开头，则应用此规则。 |
| `memory_domain` | `string` | 将记忆归属到此“记忆域”。 |
| `user_id_append` | `list` | 将列表中的用户 ID 追加到该记忆的 `user_id` 列表中。 |

**示例**:
```yaml
rules:
  - if_path_prefix: "/data/videos/work"
    memory_domain: "work"
    user_id_append: ["alice"]
```

---

## 3. `pipeline` - 流水线与编排配置

此部分是配置的核心，控制着整个处理流水线的行为。

### 3.1 并发、队列与超时

| 参数 | 类型 | 默认值 | 描述 |
| :--- | :--- | :--- | :--- |
| `parallel_videos` | `integer` | `2` | 可同时并行处理的视频数量。 |
| `queue_maxsize` | `integer` | `100` | 任务等待队列的最大长度。当队列满时，`Watcher` 会感知到背压并暂停。 |
| `rate_limit_per_sec` | `integer` | `10` | 每秒从队列中取出并开始处理的最大任务数。 |
| `step_timeout_ms` | `integer` | `60000` | 流水线中每个步骤（如 `vision`, `audio`）的最大执行时间（毫秒）。超时后任务会失败并可能重试。 |
| `max_retries` | `integer` | `2` | 单个任务失败后的最大重试次数。 |

### 3.2 路径配置

| 参数 | 类型 | 默认值 | 描述 |
| :--- | :--- | :--- | :--- |
| `cache_dir` | `string` | `.cache/memorization` | 存放中间产物（如 `faces.json`）的缓存目录。 |
| `artifacts_dir` | `string` | `.artifacts/memorization` | 存放最终产物（如 `summary.json`）的目录。 |

### 3.3 多模态算子开关

| 参数 | 类型 | 默认值 | 描述 |
| :--- | :--- | :--- | :--- |
| `enable_diarization` | `boolean` | `false` | 是否启用音频处理中的说话人分离功能。需要额外依赖。 |

### 3.4 `co_occurs` - 共现关系生成策略

控制 `co_occurs` 边的生成，以避免关系爆炸。

| 参数 | 类型 | 默认值 | 描述 |
| :--- | :--- | :--- | :--- |
| `time_window_s` | `float` | `3.0` | 在同一视频片段 (clip) 内，只有时间戳之差小于此窗口的两个事件才会建立 `co_occurs` 关系。 |
| `entity_overlap_only`| `boolean` | `false` | 是否只为共享至少一个实体（如人脸、声音）的事件建立 `co_occurs` 关系。 |
| `max_pairs_per_clip` | `integer` | `20` | 每个视频片段内允许建立的 `co_occurs` 关系对的最大数量。 |

### 3.5 `llm_semantic` - LLM 语义增强配置

控制通过 LLM 提取语义事实的行为。

| 参数 | 类型 | 默认值 | 描述 |
| :--- | :--- | :--- | :--- |
| `enable` | `boolean` | `false` | 是否开启 LLM 语义增强功能。 |
| `provider` | `string` | `m3_style` | 内部使用的提示风格，不影响上游 LLM 的选择。 |
| `attach_frames` | `integer` | `2` | 在提示中附加的视频帧数。设为 `0` 可禁用。 |
| `max_samples_per_type`| `integer` | `3` | 在提示中包含的 `episodic` 和 `semantic` 样本的最大数量。 |
| `max_text_len` | `integer` | `120` | 注入样本的单条文本最大长度。 |
| `include_samples` | `boolean` | `true` | 是否在提示中包含样本文本。 |
| `include_tag_summaries`| `boolean` | `true` | 是否在提示中包含标签摘要（如 face_1 在哪些 clip 中出现）。 |
| `include_allowed_tags`| `boolean` | `true` | 是否在提示中包含“允许的标签”白名单。 |
| `prompt_profile` | `string` | `strict_json` | 提示模板风格。`strict_json` 强制 LLM 输出稳定 JSON；`rich_context` 提供更丰富的上下文。 |
| `equivalence_min_conf`| `float` | `0.0` | 等价关系（equivalence）的最小置信度阈值。只有当 LLM 返回的等价对包含 `score` 或 `conf` 字段时生效。 |

### 3.6 `merge_policy` - 合并策略配置

定义如何处理与 `Memory` 中现有记忆相似的新记忆。

| 参数 | 类型 | 默认值 | 描述 |
| :--- | :--- | :--- | :--- |
| `mode` | `string` | `rule` | 合并决策模式。`rule`: 基于文本相似度规则；`llm`: 使用 LLM 决策（需实现）；`hybrid`: 优先 LLM，失败则回退到规则。 |
| `auto_apply_update` | `boolean` | `false` | 是否自动应用 `UPDATE` 建议。开启后，相似度高的记忆将不会被重复写入，而是对现有记忆发送一个最小化的更新补丁。 |
| `auto_apply_reinforce`| `boolean` | `false` | 是否自动应用 `REINFORCE` 建议。开启后，会对中等相似度的现有记忆进行“强化”标记。 |

### 3.7 `sampling_log` - 采样日志配置

| 参数 | 类型 | 默认值 | 描述 |
| :--- | :--- | :--- | :--- |
| `enabled` | `boolean` | `true` | 是否开启采样日志。 |
| `path` | `string` | `logs/mema_runs.jsonl` | 日志文件路径。 |
| `sample_rate` | `float` | `1.0` | 采样率，`1.0` 表示记录所有运行。 |
| `masking` | `object` | `{...}` | 日志脱敏配置，可对人脸/声音标签和文本内容进行屏蔽。 |

---

## 4. `memory` - 记忆后端配置

| 参数 | 类型 | 默认值 | 描述 |
| :--- | :--- | :--- | :--- |
| `mode` | `string` | `local` | 写入 `Memory` 的方式。`local`: 直接调用服务；`http`: 通过 HTTP API 写入。 |
| `base_url` | `string` | `http://127.0.0.1:8000` | 当 `mode` 为 `http` 时，`Memory` 服务的地址。 |