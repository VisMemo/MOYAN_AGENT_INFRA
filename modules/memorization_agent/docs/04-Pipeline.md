# 流水线与 I/O 契约

本文详细描述了 `Memorization Agent` 从“文件被写入”到“记忆体写入”的端到端流水线 (Pipeline)，以及各阶段的输入/输出 (I/O) 契约和可观测性要点。

## 一、总览

整个处理流程被设计为一个有向无环图 (DAG)，由文件系统事件触发，到最终将结构化知识写入统一记忆模块。每个阶段都会生成可缓存的中间产物，以支持断点续跑和高效重试。

### 核心流水线

```mermaid
graph TD
    A[File Watcher<br>监听目录] --> B{文件稳定?};
    B -- 是 --> C[Probe<br>媒体探测];
    C --> D[切片<br>Shot/Scene Detection];
    D --> E(视觉子流程);
    D --> F(音频子流程);

    subgraph Vision Pipeline
        direction LR
        E --> E1[人脸检测];
        E --> E2[物体/场景识别];
        E --> E3[OCR];
    end

    subgraph Audio Pipeline
        direction LR
        F --> F1[语音识别 ASR];
        F --> F2[说话人分离 Diarization];
    end

    E1 & E2 & E3 & F1 & F2 --> G[融合<br>Time Alignment];
    G --> H[VideoGraph 生成];
    H --> I[Memory 写入<br>映射为 Entry/Edge<br>(含多向量/缩略图)];
    I --> J[校验与报告];
```

- **触发**: 文件监听器 (`File Watcher`) 通过“稳定性窗口”策略确认新视频文件已完全写入后，触发处理流程。
- **流程**: `Probe` → `切片` → 并行执行`视觉/音频子流程` → `融合` → `VideoGraph`生成 → `Memory`写入 → `校验/报告`。
- **产物**: 每个阶段都会在缓存目录中生成中间产物 (如 `probe.json`, `shots.json`)，支持断点续跑；最终产出可供回放的 `videograph.pkl` 和写入 Memory 后返回的版本号。

### 媒体探测与时间骨架

- `MediaProbeAdapter` 将 `ffprobe/scenedetect` 的输出规整为有序的时间轴骨架：`MediaSegmentRecord` 列表与相邻的 `NEXT_SEGMENT` 边，包含 `t_media_start/end`、`frame_rate`、`modality` 等字段。
- 段 ID 由 `source_id|start|end|modality` 的稳定哈希生成，避免重试导致的重复写入；零/负时长片段会在归一化过程中被滤除。

### 路由上下文与多租户头传递

```mermaid
sequenceDiagram
    participant Watcher
    participant Router as Routing Context Builder
    participant Pipeline
    participant Memory as Memory Adapter
    Watcher->>Router: video_path
    Router-->>Pipeline: routing_ctx {tenant_id, user_id[], memory_domain, run_id, trace_id}
    Pipeline-->>Memory: HTTP write/link/update with X-Tenant-ID/X-Run-ID/X-User-ID
```

- 路由上下文由 `application/services/routing.py::build_routing_context` 纯函数生成，字段包含 `tenant_id`、`user_id[]`、`memory_domain`、`run_id`、`trace_id`，并附带可直接复用的 `routing_headers`。
- `MemoryAdapter`（HTTP 模式）自动附加 `X-Tenant-ID`、`X-Run-ID`、`X-User-ID` 头，确保三键贯穿写入/更新/等价候选调用。

## 二、阶段与 I/O 契约

| 阶段 | 输入 | 输出 | 中间产物 | 可观测指标 |
| :--- | :--- | :--- | :--- | :--- |
| **1. File Watcher** | 监控路径, 匹配/忽略规则, 稳定窗口 | 任务描述 (video_path, task_id) | - | 文件事件数, 触发任务数 |
| **2. Probe** | `video_path` | `media_meta` (duration, fps, etc.) | `probe.json` | Probe 用时, 失败率 |
| **3. 切片** | `media_meta` | `shots`, `keyframes` | `shots.json`, `keyframes/*.jpg` | 镜头数, 平均时长, 切片用时 |
| **4. 视觉子流程** | `keyframes` | `faces`, `objects`, `scenes`, `ocr` | `vision.json` | 各类检测计数, 均值置信度, 用时 |
| **4.1 段级聚合** | 采样帧 | `clip_image_vec` | `segment_vectors.json` | 采样帧数, 聚合用时 |
| **4.2 代表帧** | 关键帧 | `thumbnail_urls (≤3/段)` | `.artifacts/memorization/thumbnails/` | 生成数, JPEG大小 |
| **5. 音频子流程** | 音频流 | `asr`, `diarization`, `speaker_vec` | `audio.json` | ASR 词错误率, 片段数, 用时 |
| **6. 融合** | `vision.json`, `audio.json` | `utterances`, `subjects`, `events` | `fusion.json` | 对齐覆盖率, 主体识别率, 用时 |
| **7. VideoGraph 生成**| `fusion.json` | `nodes`, `edges` | `videograph.pkl` | 节点/边计数与分布, 写盘用时 |
| **8. Memory 写入** | `VideoGraph` | `version` (写入版本号) | - | 写入条目数, 批处理统计, 失败/重试计数 |
| **9. 校验与报告** | `version`, `trace` | `summary.json` (处理报告) | - | 成功率, 异常分类 |

## 三、三键与规则

- **`user_id`**: 主要来自视觉主体 (人脸) 和声学主体 (声纹) 的识别结果，支持多值。也可以通过 `routing.rules` 配置，根据文件路径追加默认用户 ID。
- **`memory_domain`**: 通过 `routing.rules` 根据文件路径提取，例如 `/work/` 路径下的视频归入 `work` 域。默认值为 `general`。
- **`run_id`**: 默认为 `basename(video) + UTC_ts`，用于标识单次处理会话。对于批量处理同一事件的多个视频，可以由外部传入统一的 `run_id`。

## 四、映射到 Memory (示意)

- **Episodic (事件)**: `kind="episodic"`, `modality="text"`, `contents=["18:02 xxx"]`, `metadata: {timestamp, clip_id, ...}`
- **Semantic (事实)**: `kind="semantic"`, `modality="text"`, `contents=["Alice 喜欢科幻"]`, `metadata: {...}`
- **关系 (Edges)**:
  - `appears_in` (face|object|scene → episodic)
  - `said_by` (speaker|person → episodic)
  - `located_in` (episodic|object → room/scene)
  - `describes` (semantic → episodic)
  - `temporal_next` (episodic → episodic)
  - `equivalence` (face|voice → person) (候选关系，默认需确认)

### 五. 多向量与检索

- image 条目可同时拥有多个向量空间（索引时并行写入；检索时去重融合）：
  - `vectors.face` → collections.face（人脸身份空间，“找谁”）
  - `vectors.clip_image` → collections.clip_image（OpenCLIP 空间，“看什么/文本→图像”）
  - `vectors.image`（历史通道，逐步迁移）
- 默认 ANN 模态：[text, clip_image]；召回后按分数融合与去重，图扩展补全语义上下文。

### 六. 声脸共现与等价候选

- 在 `fusion` 步骤，按段统计 voice 与 face 的共现矩阵；为每个 voice 选取最高共现 face，
  将 `voice_<id>` 与 `face_<id>` 放入 `vg.character_mappings` 的同一“自动角色”下（如 `auto_char_face_<id>`）。
- 写入阶段 `mapper.extract_equivalence_candidates()` 将生成 `face/voice → character` 的候选等价关系；
  用 `adapter.link(confirm=False)` 写入 pending 记录，供人工确认或系统策略确认。

### 七. 等价确认工作流（API/CLI）

- API 端点（Memory Service）：
  - `GET  /equiv/pending`（列出）
  - `POST /equiv/pending/add`（新增 pending）
  - `POST /equiv/pending/confirm`（批量确认）
  - `POST /equiv/pending/remove`（移除）

- 简易 CLI：`scripts/equiv_cli.py`

```
# 列出待确认
scripts/equiv_cli.py list --base-url http://127.0.0.1:8000 --limit 50

# 批量确认
scripts/equiv_cli.py confirm --pairs '[["uuidA","uuidB"],["uuidC","uuidD"]]' --weight 0.1

# 批量移除
scripts/equiv_cli.py remove --pairs '[["uuidA","uuidB"]]'
```

### 八. 流式切片与缩略图对象存储

- `step_slice` 在切片阶段引入帧去重与最大帧数上限；默认不保留整段 `video_b64`；配置 `pipeline.streaming.*`
- `step_vision` 在代表帧生成后，通过 `shared/infra/blob_store` 将缩略图写入本地FS或 S3/MinIO，并执行 TTL/配额保留策略；
  返回 URL（若配置 `public_base_url`）或签名 URL（`sign_expire_seconds`）供上层展示/多模态模型二次理解。

### 九. 评测与权重调参

- 数据集：JSONL，包含 `query` 与 `gold_ids`
- 评测 CLI：`scripts/eval/evaluate_search.py dataset.jsonl --scan --grid default --out .artifacts/eval_report.json`
  - 生成 acc@k 与延迟报告，并给出最优的 `modality_weights` 候选；可用 `/config/search/modality_weights` 热更
