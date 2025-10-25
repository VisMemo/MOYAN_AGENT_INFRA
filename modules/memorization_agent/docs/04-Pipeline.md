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
    H --> I[Memory 写入<br>映射为 Entry/Edge];
    I --> J[校验与报告];
```

- **触发**: 文件监听器 (`File Watcher`) 通过“稳定性窗口”策略确认新视频文件已完全写入后，触发处理流程。
- **流程**: `Probe` → `切片` → 并行执行`视觉/音频子流程` → `融合` → `VideoGraph`生成 → `Memory`写入 → `校验/报告`。
- **产物**: 每个阶段都会在缓存目录中生成中间产物 (如 `probe.json`, `shots.json`)，支持断点续跑；最终产出可供回放的 `videograph.pkl` 和写入 Memory 后返回的版本号。

## 二、阶段与 I/O 契约

| 阶段 | 输入 | 输出 | 中间产物 | 可观测指标 |
| :--- | :--- | :--- | :--- | :--- |
| **1. File Watcher** | 监控路径, 匹配/忽略规则, 稳定窗口 | 任务描述 (video_path, task_id) | - | 文件事件数, 触发任务数 |
| **2. Probe** | `video_path` | `media_meta` (duration, fps, etc.) | `probe.json` | Probe 用时, 失败率 |
| **3. 切片** | `media_meta` | `shots`, `keyframes` | `shots.json`, `keyframes/*.jpg` | 镜头数, 平均时长, 切片用时 |
| **4. 视觉子流程** | `keyframes` | `faces`, `objects`, `scenes`, `ocr` | `vision.json` | 各类检测计数, 均值置信度, 用时 |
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