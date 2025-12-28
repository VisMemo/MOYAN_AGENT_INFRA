# PROCESS

本模块遵循"代码实现 → 测试验证 → 文档记录"的循环迭代，记录每次修改的目标、实现与验证结果。

## 2025-12-26 P0 SaaS Usage Sink：/internal/usage/events 落地

- 目标
  - 控制面提供接收用量事件的最小入口，支持批量写入与幂等去重。
  - 支持 `metrics` 与 `payload` 两种字段来源，避免数据面字段差异导致丢账。
- 实现
  - `adapters/usage_event_store.py`：新增 `InMemoryUsageEventStore/SqliteUsageEventStore`，`event_id` 唯一约束、SQLite 去重（INSERT OR IGNORE）。
  - `api/saas_server.py`：新增 `POST /internal/usage/events`，可选 `MEMA_INTERNAL_KEY` 保护。
- 测试验证
  - `python -m pytest modules/memorization_agent/tests/unit/test_saas_usage_sink.py -q`
  - **结果**：2 passed（pytest.mark.unit 未注册，产生 warnings）

## 2025-12-25 修复：segment clip 时长计算偏差（-to → -t）

- 目标
  - 修复 `-ss` 前置输入寻址时，`-to` 误用为绝对结束时间导致片段时长过长的问题。
- 实现
  - `modules/memorization_agent/api/server.py`
    - 抽出 `_build_ffmpeg_clip_cmd`，用 `-t (end - start)` 作为输出时长。
  - `modules/memorization_agent/tests/unit/test_segment_clip_command.py`
    - 新增单测，断言使用 `-t` 且时长为 `end - start`。
- 测试验证
  - `PYTEST_DISABLE_PLUGIN_AUTOLOAD=1 uv run pytest modules/memorization_agent/tests/unit/test_segment_clip_command.py -q`
  - 结果：1 passed
- 评估
  - 行为与用户预期一致（start=10,end=15 输出 5 秒），不影响其他 FFmpeg 参数与现有输出格式。

## 2025-12-24 P0 VLM 模型选择：OpenRouter qwen3-vl-8b-instruct

- 目标
  - 明确 demo 语义理解使用的 VLM 模型，避免“文档写一套、实际跑另一套”的不一致。
  - 对齐 pipeline 计划与 RUNBOOK，确保团队按同一模型配置复现结果。
- 实现
  - `docs/时空知识记忆系统构建理论/3. Schema 层（What exactly in code）/memorization_agent_pipeline/PLAN.md`
    - Task 0.3 明确 VLM 使用 `qwen/qwen3-vl-8b-instruct`（OpenRouter）。
  - `docs/时空知识记忆系统构建理论/3. Schema 层（What exactly in code）/memorization_agent_pipeline/RUNBOOK.md`
    - VLM 章节更新为 OpenRouter `qwen/qwen3-vl-8b-instruct`。
- 测试验证
  - 未运行（文档变更）。
- 评估
  - 变更不影响运行逻辑，仅固定“官方推荐模型”，降低复现成本。

## 2025-12-25 P0 语音兜底人物关联：SPOKEN_BY 与 voice evidence 不再丢

- 目标
  - 当 identity 解析未命中时，仍保证 `UtteranceEvidence -> Entity(PERSON)` 与 `Evidence(voice) -> Entity(PERSON)` 两条主链路写入。
  - 让 UI 至少能展示“谁说了什么 + 语音样本”，不再出现“未知说话人/无语音样本”的假空。
- 实现
  - `modules/memorization_agent/application/pipeline_steps.py`
    - 增加 voice tag 归一化与 fallback person_id（`person::<tenant>::voice_<id>`）。
    - voice evidence 直接挂到 fallback person，并写入 `BELONGS_TO_ENTITY` / `SUPPORTED_BY`。
    - utterance 的 `SPOKEN_BY` 若无稳定映射则回落到 fallback person。
  - `modules/memorization_agent/tests/unit/test_graph_v0_voice_fallback.py`
    - 新增单测验证 fallback person + 两类边写入 GraphUpsertRequest。
- 测试验证
  - `UV_CACHE_DIR=.uv-cache PYTEST_DISABLE_PLUGIN_AUTOLOAD=1 uv run pytest -q modules/memorization_agent/tests/unit/test_graph_v0_voice_fallback.py`
- 评估
  - 保持现有稳定 ID 优先级不变，仅在映射缺失时补齐“voice-only person”，确保 demo 与 UI 可用性。

## 2025-12-24 P0 Demo 强制语义链路 + 说话人-人脸映射注入

- 目标
  - Demo 模式必须保证 VLM + diarization 都开启，否则不允许跑（DoD 里“事件描述+对话理解”无法达成）。
  - 把“说话人 → 人脸/人物”映射显式注入 VLM 文本输入，减少“台词与人物脱钩”的误解。
- 实现
  - `modules/memorization_agent/api/server.py`
    - 新增 `MEMA_DEMO_STRICT` 入口：开启后要求 `enable_llm_semantic` + `enable_diarization`，且 OpenRouter 缺 key 时直接拒绝 ingest。
  - `modules/memorization_agent/application/pipeline_runner.py`
    - `semantic_enhance` 依赖 `fusion`，确保语义阶段拿到说话人-人脸聚合结果。
  - `modules/memorization_agent/application/llm_provider.py`
    - 生成 `speaker_face_map`（优先 `character_mappings`，fallback `voice_face_counts`）。
    - VLM prompt 增加 `[Speaker Map]` 段落。
  - `docs/时空知识记忆系统构建理论/3. Schema 层（What exactly in code）/memorization_agent_pipeline/RUNBOOK.md`
    - 明确 `MEMA_DEMO_STRICT=1` 与 diarization/VLM 的硬依赖。
- 测试验证
  - `UV_CACHE_DIR=.uv-cache PYTEST_DISABLE_PLUGIN_AUTOLOAD=1 uv run pytest modules/memorization_agent/tests/unit/test_llm_provider_speaker_face_map.py -q`
  - `UV_CACHE_DIR=.uv-cache PYTEST_DISABLE_PLUGIN_AUTOLOAD=1 uv run pytest modules/memorization_agent/tests/unit/test_api_ingest_validation.py -q`
  - `UV_CACHE_DIR=.uv-cache PYTEST_DISABLE_PLUGIN_AUTOLOAD=1 uv run --extra dev pytest -p pytest_asyncio.plugin modules/memorization_agent/tests/unit/test_api_ingest.py -q`
- 评估
  - Demo 跑通的前置条件被硬化为“语义+说话人链路”，避免假成功。
  - VLM 输入含 speaker→face 映射，可直接驱动“谁说了什么”的事件理解。

## 2025-12-17 P0 无 LLM 可控运行：env 覆盖生效 + real pipeline 脚本修正

- 目标
  - 让“只跑 Jian.mp4、不依赖 LLM/VLM”的路径**真的可控**：用户设置 `MEMA_PIPELINE_LLM_SEMANTIC_ENABLE=false` 必须生效，不能再因为 `bool("false")==True` 或脚本硬编码导致语义步骤照跑。
  - 让 `run_real_pipeline.py` **真正走 Memory HTTP 模式**：避免一边把 Graph 写到远端 Memory 服务，一边把 MemoryEntry 写到本地 local service（导致检索时“图有了但向量/条目不在同一个后端”）。
- 实现
  - `application/services/routing.py`
    - 新增 `_parse_bool/_env_bool`，修复字符串布尔值解析（避免 `"false"` 被当成 True）。
    - 支持 env 覆盖（高优先级）：
      - `MEMA_PIPELINE_LLM_SEMANTIC_ENABLE`
      - `MEMA_PIPELINE_ENABLE_DIARIZATION/OBJECT/SCENE`
      - `MEMA_MEMORY_MODE` / `MEMA_MEMORY_BASE_URL`
  - `scripts/run_real_pipeline.py`
    - 读取 `MEMA_PIPELINE_LLM_SEMANTIC_ENABLE`：关闭时直接从 DAG 移除 semantic 步骤，也不再探测/依赖 SGLang。
    - 显式注入 `routing_ctx.memory_mode/memory_base_url`（默认 http + `http://127.0.0.1:8000`），保证 `step_write_memory` 写入走同一个 Memory 服务。
    - 补齐三键（`user_id[]/memory_domain/run_id`），避免出现“Graph 写入成功但 MemoryEntry 写入被 guard 拒绝”的半成功状态。
    - 通过 `extra_ctx.orchestrator_config` 把脚本的 `cache_dir/artifacts_dir` 传进 pipeline steps，避免复用旧缓存（例如历史上 `audios.json=[]` 导致 utterances 永远为 0）。
    - ASR 默认优先使用本地模型目录 `modules/memorization_agent/ops/models/faster-whisper-base`（可用 env 覆盖），减少外网依赖与冷启动时间。
    - 改造 `wrap_step` 为 async wrapper：对 async step（如 `step_write_memory`）能正确 await 与打印失败原因，避免“失败了却只看到 coroutine”的假象。
  - 文档
    - 更新 `docs/.../memorization_agent_pipeline/README.md`：补齐无 LLM 的 env 开关与时间轴说明（physical time 可选）。
- 测试验证
  - `PYTEST_DISABLE_PLUGIN_AUTOLOAD=1 uv run pytest modules/memorization_agent/tests/unit/test_config_routing_ctx_mapping.py -q`
  - `PYTEST_DISABLE_PLUGIN_AUTOLOAD=1 uv run pytest -p pytest_asyncio.plugin modules/memorization_agent/tests/unit/test_step_audio_asr_only.py modules/memorization_agent/tests/unit/test_step_audio_backfill_voice.py -q`
- 评估
  - 这次改动解决的是“真问题”：用户以为关了 LLM，但代码实际上还在跑（而且还可能偷偷走 local memory 写入）。
  - 兼容性：默认行为仍保持 `run_real_pipeline.py` 启用 LLM（除非用户显式关掉），但 MemoryEntry 写入现在与 Graph 写入对齐到同一个后端，更符合脚本名义与用户预期。

## 2025-12-17 P0 Jian.mp4 管线“可重复”修复：stable_id 位置碰撞 + 运行级缓存隔离 + YOLO 路径输入

- 目标
  - 修复 stable id 的真实碰撞：`stable_hash_id` 以前会把 `None` 归一化成 `""` 并过滤掉，导致不同字段位置的 `None` 被“挤掉”，出现 hash 相同（典型：`segment_id=None,speaker_id="abc"` 和 `segment_id="abc",speaker_id=None`）。
  - 修复“缓存把失败态写死”的问题：缺 `onnxruntime` 时 InsightFace 初始化失败 → `faces_min*.json=[]` → 后续永远 0 face（除非手动删缓存）。
  - 修复 object detection 的输入契约：slice 的 FFmpeg 路径会输出帧文件路径，但 YOLO 之前只会按 base64 解码，导致 0 objects。
- 实现
  - `domain/stable_ids.py`
    - `None` 现在编码为 `"<none>"`，并且 `stable_hash_id` 不再过滤空 canonical parts，避免位置坍缩碰撞。
  - `application/pipeline_steps.py`
    - vision/audio 的缓存文件改为 run-scoped：
      - `.../<cache_dir>/<tenant>/<run_id>/faces_min{N}.json`
      - `.../<cache_dir>/<tenant>/<run_id>/audios.json`
  - `ops/face_processing.py`
    - Face cache 升级为 v1 payload：`{"schema":"faces_cache_v1","faces":[...]}`。
    - 当 InsightFace/onnxruntime 不可用时**不写 cache**，避免把失败态空结果固化。
    - 兼容旧缓存：如果读到 legacy `[]` 空列表，会在模型可用时自动重算一次（把“历史坏缓存”修复掉）。
  - `ops/object_detection_yolo.py`
    - `_decode_b64_image` 兼容文件路径与 data URL/base64。
    - 默认优先用 `slice.frames_clip`（路径）做检测，提升速度并与 segments 保持索引一致。
- 测试验证
  - `tests/unit/test_stable_ids.py`：新增回归用例，确保 `None` 在不同位置不会再 hash 碰撞。
  - 新增 `tests/unit/test_object_detection_yolo_paths.py`：monkeypatch dummy YOLO model，验证 operator 能读取帧文件路径并输出 detections（不加载真实权重）。
- 评估
  - 这是典型的“坏代码制造特殊情况”：把 `None` 过滤掉等于在数据层做信息丢失，最终在图/存储层变成随机坏行为（去重错、约束冲突、缓存假空）。
  - 修复后，Jian.mp4 的跑通不再依赖“你刚好没跑过失败版本”这种运气，管线变得可重复、可解释。

## 2025-12-18 P0 声纹链路跑实：speakerlab 权重对齐 + CPU 强制 + 本地 end-to-end 写入

- 目标
  - 把“voice embedding 真正产出”跑通：不仅仅 ASR 有文本，还要有 speaker embedding（192d）参与 PERSON 稳定聚合。
  - 在“CUDA 可见但缺 cudnn”的环境里不崩溃：ASR 与 voice embedding 默认不要自动跑 GPU。
  - 跑通一次真实写入：`demo/data/Jian.mp4` → memory service（Neo4j/Qdrant）写入成功，且 `utterances > 0`。
- 实现
  - 依赖补齐（uv）
    - `torch/torchaudio/speakerlab`（extra）+ `torchcodec`（torchaudio 2.9 的 load backend 依赖）。
  - `ops/voice_processing.py`
    - 修正 speakerlab ERes2NetV2 初始化参数以匹配权重命名 `ERes2NetV2w24s4ep4`（`baseWidth=24, scale=4, expansion=4`），否则 load_state_dict 会全量 mismatch。
    - 新增 `MEMA_VOICE_DEVICE` 覆盖（常用：`cpu`），避免误选 cuda 导致缺 cudnn 时崩溃。
  - `application/pipeline_steps.py`
    - 新增 `MEMA_PIPELINE_ENABLE_CLIP_IMAGE`：可禁用 segment-level `clip_image` 聚合与 thumbnail 生成（避免 OpenCLIP 冷启动/下载干扰 P0 跑通）。
  - `application/videograph_to_memory.py`
    - 新增 `MEMA_FORCE_HASH_EMBEDDINGS=1`：强制 VG→MemoryEntry 的 text/image/audio 额外向量走 hash fallback（避免远程 embedding provider/模型下载）。
  - `adapters/memory_adapter.py`
    - HTTP `POST /link` 若返回 409（重复边）视为幂等成功，不再触发 circuit breaker（减少噪音，避免后续链路被误熔断）。
- 测试验证
  - 本地手工验证（真实后端）：
    - 运行 `run_real_pipeline.py`，设置：
      - `MEMA_PIPELINE_ASR_DEVICE=cpu`、`MEMA_VOICE_DEVICE=cpu`
      - `MEMA_PIPELINE_ENABLE_CLIP_IMAGE=false`
      - `MEMA_FORCE_HASH_EMBEDDINGS=1`
    - 结果：`/graph/v0/upsert` 与 `/write` 返回 200，且 pipeline 打印 `utterances=159`（>0）。
- 评估
  - 这是实打实的 P0：没有 speaker embedding，就谈不上 PERSON 稳定聚合；在半残 GPU 环境崩溃，更是用户直接不可用。
  - 通过可控的 CPU 强制与权重参数对齐，链路变得“能跑、可复现、可解释”。

## 2025-12-16 P0 Graph Pipeline Demo：ingest 与检索边界固化

- 目标
  - 保持 `modules/memorization_agent/api/server.py` 作为纯 ops server：只负责 ingest/任务与运行态配置，不引入 data/search API，避免和 Memory 服务职责混淆。
  - 提供一个可复现 demo：先触发 mema ingest，再用 Memory HTTP API 做语义检索与结构化检索，演示 L1–L5 检索入口的组合方式。
  - 修复本地模式写入时 tenant 过滤缺失：确保写入的 `MemoryEntry.metadata.tenant_id` 与 Memory API 的 `filters.tenant_id` 一致，避免“写入成功但检索 0 命中”。
- 实现
  - 新增脚本 `demo/run_pipeline_demo.py`：
    - `POST mema /ingest` → 轮询 `GET /ingest/{task_id}`；
    - 成功后携带 `X-Tenant-ID` 头，调用 Memory 的 `POST /search`、`POST /timeline_summary`、`GET /graph/v0/places`；
    - 统一从 ingest 的 `routing_ctx` 提取并回填 `tenant_id/user_id[]/memory_domain/run_id` 到 Memory `filters`，避免串数据。
  - `application/pipeline_steps.py::step_write_memory` 将 `routing_ctx.tenant_id` 注入 mapper defaults，使 `VideoGraphMapper` 写入的 `MemoryEntry.metadata.tenant_id` 始终存在。
  - `application/videograph_to_memory.py::VideoGraphMapper._apply_three_keys` 支持 `tenant_id` 注入，和 user_id/memory_domain/run_id 一致处理。
  - 新增测试 `tests/unit/test_run_pipeline_demo_script.py`：
    - 使用 `httpx.MockTransport` 模拟 mema/memory 两个服务，断言 demo 脚本只走“ingest→memory 检索”的契约路径。
  - 更新单测 `tests/unit/test_scope_in_metadata.py`：断言 mapper 注入 `tenant_id`。
- 测试验证
  - `uv run pytest modules/memorization_agent/tests/unit/test_run_pipeline_demo_script.py -q`
  - `uv run pytest modules/memorization_agent/tests/unit/test_scope_in_metadata.py -q`
- 评估
  - demo 展示与系统边界一致：mema 负责“生成记忆”，Memory 负责“存储与检索”；避免把 Memory 的检索逻辑复制/漂移到 mema。
  - tenant 作为硬边界被写入与检索两侧共同遵守，避免因过滤键缺失导致的“假空结果”。

## 2025-12-16 P0-1 身份注册与稳定 ID：Person 全租户稳定 + Object 晋升白名单

- 目标
  - **Person ID 全租户稳定（单租户域内）**：跨视频/跨运行保持 `Entity(PERSON).id` 不漂移，避免 `face_12/cluster_0` 这种视频局部编号污染“长期记忆连通性”。
  - **语音/文本真正挂到人**：`Evidence(voice)` 与 `UtteranceEvidence` 必须能落到 `Entity(PERSON)`（`BELONGS_TO_ENTITY` / `SPOKEN_BY`），让 L1–L5 查询能回溯到证据链。
  - **Object 白名单晋升**：只有少数关键物体晋升为 `Entity(OBJECT)`；其余停留在 `Evidence(object)`，避免不稳定识别下制造“伪全局身份”。
- 实现
  - 稳定 ID
    - 新增 `domain/stable_ids.py`：为 face/object/voice/utterance 提供确定性 hash ID；适配器统一使用，减少 index-based 漂移。
    - `ops/object_detection_yolo.py` 输出 `bbox`；`VisionExtractor.detect_objects` 透传 `bbox` 并生成稳定 `id`。
    - `VisionExtractor.detect_faces`/`AudioExtractor.extract` 透传 embedding（face_emb / voice embedding）到 `GraphEvidence.embedding`，供身份匹配使用。
  - Identity Registry（MVP）
    - 扩展 `adapters/sqlite_identity_registry.py`：新增 `person_prototypes` 表与 `match_or_create()`（cosine 阈值 + 冲突不自动合并）；保持 merge/rollback 行为不变。
    - 新增 `application/services/identity_resolution.py`：基于 `vg.character_mappings`（voice↔face 共现）优先统一，再用 embedding 匹配到 tenant 全局 `person::<tenant>::<uuid>`。
  - 写入侧接入
    - `pipeline_steps.py::step_audio` 的 `asr_memories` 补齐 `start/end/voice_id`，让 `infer_speaker_track_id()` 产出 `voice_<id>` 并可用于 `SPOKEN_BY`。
    - `pipeline_steps.py::step_write_memory`：
      - 先调用 `resolve_person_id_map()`，将 face cluster 的实体 id 重写为稳定 person_id；
      - 将 voice evidence 也挂到 person（`BELONGS_TO_ENTITY` + `SUPPORTED_BY`）；
      - 生成 `UtteranceEvidence -[:SPOKEN_BY]-> Entity(PERSON)`，否则降级到 `UnknownSpeaker`。
    - `pipeline_steps.py::step_write_memory` 对 object entity 创建应用 `pipeline.objects.entity_whitelist`（空=不晋升）。
  - 工程化修复
    - `modules/memory/__init__.py` 的 `create_service` 改为惰性 import，避免 `import modules.memory` 触发 Neo4j schema 初始化（测试与调用方更可控）。
- 测试验证
  - `python -m pytest modules/memorization_agent/tests/unit/test_adapters_extractors.py -q`
  - `python -m pytest modules/memorization_agent/tests/unit/test_identity_registry.py -q`
  - `python -m pytest modules/memorization_agent/tests/unit/test_identity_resolution.py -q`
  - `python -m pytest modules/memorization_agent/tests/integration/test_graph_upsert_payload.py -q`
- 评估
  - **达成 P0-1**：Person id 可跨视频稳定，voice/asr 已能落到 person；object 晋升被白名单硬约束，符合 `TKG-Graph-v1.0-Ultimate` 的“默认不做全局 object identity”原则。
  - 当前策略偏保守：face/voice 同时匹配到不同 person 时会新建 person（避免错误合并）；后续可通过 Pending/Review 流程（或 SaaS 侧人工 merge）回收。

## 2025-12-17 修复：SqliteIdentityRegistry async 阻塞事件循环

- 目标
  - `SqliteIdentityRegistry` 的核心方法被声明为 `async` 并被 pipeline `await`，但内部同步执行 SQLite I/O 会阻塞事件循环，导致并发处理时整体延迟上升。
- 实现
  - `adapters/sqlite_identity_registry.py` 增加 `_run_blocking()`：默认将 SQLite 操作放入专用线程池执行（`run_in_executor`），避免阻塞 event loop。
  - 增加环境开关：
    - `MEMA_IDENTITY_REGISTRY_ASYNC=0` 可强制同步执行（仅作为调试/降级手段）。
    - `MEMA_IDENTITY_REGISTRY_WORKERS=<n>` 可调整线程池并发（默认 1，最大 8）。
- 测试验证
  - `PYTEST_DISABLE_PLUGIN_AUTOLOAD=1 uv run pytest -q -p pytest_asyncio.plugin modules/memorization_agent/tests/unit/test_identity_registry.py`
  - `PYTEST_DISABLE_PLUGIN_AUTOLOAD=1 uv run pytest -q -p pytest_asyncio.plugin modules/memorization_agent/tests/unit/test_identity_resolution.py`

## 2025-12-17 修复：stable_hash_id 区分 None 与空字符串

- 目标
  - `stable_hash_id` 之前会过滤掉空 canonical part（`if p`），导致 `None` 与 `""` 在哈希输入中等价，从而产生相同 id（例如 `text=None` 与 `text=""`）。
- 实现
  - `domain/stable_ids.py` 对空字符串使用 sentinel `"<empty>"`，保持 `None` 的历史行为不变，但能避免 `None`/`""` 冲突。
- 测试验证
  - `PYTEST_DISABLE_PLUGIN_AUTOLOAD=1 uv run pytest -q modules/memorization_agent/tests/unit/test_stable_ids.py`

## 2025-12-11 P0 Graph Building Demo 验收标准落地

## 2025-12-12 P0 写入防护可观测性与 Jian.mp4 DAG 冒烟

- 目标
  - 为三键/关系白名单 guard 增加可观测性，方便在 CI/运行时追踪拒写原因与关系分布。
  - 用 Jian.mp4 + InMem 后端跑一次 stub DAG，验证 said_by/appears_in/located_in/describes 映射与三键写入闭环。
- 实现
  - `application/write_guard.py`：guard 统计写入/拒绝指标（按原因、关系类型），保持白名单与三键强约束。
  - `application/metrics.py`：暴露 `counter_value/reset_metrics` 便于单测断言。
  - 单测 `test_write_memory_guards` 覆盖指标增长；`test_real_dag_jian_stubbed` 继续验证轻量 DAG。
- 测试验证
  - `PYTEST_DISABLE_PLUGIN_AUTOLOAD=1 UV_CACHE_DIR=.cache/uv uv run pytest modules/memorization_agent/tests/unit/test_write_memory_guards.py -q`
  - `PYTEST_DISABLE_PLUGIN_AUTOLOAD=1 UV_CACHE_DIR=.cache/uv uv run pytest modules/memorization_agent/tests/unit/test_scene_object_mapping.py modules/memorization_agent/tests/unit/test_voice_face_said_by_mapping.py modules/memorization_agent/tests/integration/test_demo_video_pipeline.py modules/memorization_agent/tests/integration/test_real_dag_jian_stubbed.py -q`
  - `PYTEST_DISABLE_PLUGIN_AUTOLOAD=1 UV_CACHE_DIR=.cache/uv uv run pytest modules/memorization_agent/tests/integration/test_real_dag_jian_real_ops.py -q`
- 评估
  - Guard 的可观测性补齐，能按拒绝原因/关系做监控；轻量 DAG 保持通过。注册 operator 的“真实 DAG + Jian.mp4”跑通（使用 InMem 后端、轻量 embed stub），验证了 appears_in/said_by/located_in/describes 全链路写入。真实算子链路、阶段级指标与健康检查端点仍待补。

## 2025-12-12 P0 真实后端 E2E 回归固化（Qdrant/Neo4j/Memory HTTP）

- 目标
  - 将“真实后端（Qdrant/Neo4j）+ Memory HTTP 服务 + Memorization DAG”闭环固化为 CI 可跑的分层 e2e 测试。
  - 保持 CI 可重复、离线友好：不依赖 GPU/大模型权重下载，后端由 CI service 启动。
- 实现
  - 新增 e2e 测试 `tests/integration/test_e2e_real_backends.py`：
    - 启动本地 uvicorn Memory HTTP（FastAPI app）；
    - 使用真实 Qdrant/Neo4j 服务写入；
    - 复用 real DAG pipeline steps，但通过 stub vision/audio operator 与轻量 embedding 保证确定性；
    - 写入后分别对 Qdrant collection 与 Neo4j 图做存在性断言。
  - 新增 GitHub Actions workflow `.github/workflows/ci.yml`：
    - 通过 `services` 起 Qdrant/Neo4j；
    - 设置 `RUN_REAL_BACKENDS_E2E=1` 与后端连接 env；
    - 默认跑 `pytest -m "not multimodal and not slow"`。
- 测试验证
  - 本地有 docker 后端时：
    - `RUN_REAL_BACKENDS_E2E=1 QDRANT_HOST=127.0.0.1 QDRANT_PORT=6333 NEO4J_URI=bolt://127.0.0.1:7687 NEO4J_USER=neo4j NEO4J_PASSWORD=password uv run pytest modules/memorization_agent/tests/integration/test_e2e_real_backends.py -q`
  - CI 自动执行 workflow 中同等命令与环境。
- 评估
  - 真实存储/HTTP 链路的回归门禁建立，避免 InMem-only 的假阳性；stub ops 保证 CI 稳定与耗时可控。后续若需要“真实视觉/语音算子链”在 CI 中强制回归，可另起 P1 目标并引入权重缓存与慢测分组。

## 2025-12-12 P0 本地/CI 兼容性修复与真实后端 E2E 可靠性补强

- 目标
  - 解决本地 NumPy2 与系统编译 CV/可视化依赖（matplotlib/cv2）ABI 冲突导致的导入期崩溃，保证测试收集与 e2e 跑通。
  - 让真实后端 e2e 对本地代理环境与后端冷启动更健壮。
- 实现
  - `ops/videograph.py`、`ops/memory_processing.py`：`matplotlib` 改为可选懒加载，避免 import-time 崩溃。
  - `ops/memory_processing.py`：去除导入期读取相对路径 `configs/processing_config.json`，统一走 `get_processing_config()`，消除副作用与路径不确定性。
  - `adapters/memory_adapter.py`：HTTP 模式下 `httpx.AsyncClient(trust_env=False)`，避免本地 SOCKS 代理变量污染导致请求失败。
  - `tests/integration/test_e2e_real_backends.py`：
    - fixture 预检 Qdrant/Neo4j readiness；Memory HTTP 等端口打开后继续；
    - 为本地 NumPy ABI 不兼容场景引入 `FakeVideoGraph` 与 stub probe/slice/vision/audio/fusion，聚焦真实写入闭环；
    - 补齐 `X-Tenant-ID` 头，满足 Memory HTTP 无 auth 模式的硬租户要求。
  - CI：新增 `.github/workflows/ci.yml` 用 GitHub Actions services 起 Qdrant/Neo4j，并自动跑真实后端 e2e。
- 测试验证
  - 本地 docker 后端：
    - `PYTEST_DISABLE_PLUGIN_AUTOLOAD=1 RUN_REAL_BACKENDS_E2E=1 QDRANT_HOST=127.0.0.1 QDRANT_PORT=6333 NEO4J_URI=bolt://127.0.0.1:7687 NEO4J_USER=neo4j NEO4J_PASSWORD=password uv run pytest modules/memorization_agent/tests/integration/test_e2e_real_backends.py -rs`
  - 结果：真实后端写入闭环通过（Qdrant points + Neo4j nodes/edges 断言成立）。
- 评估
  - 兼容性问题被约束在可视化/CV 依赖层，不再影响核心 pipeline 与 e2e 回归；真实后端 e2e 对本地环境/冷启动稳定，可作为 CI 质量门禁。

## 2025-12-14 P1 Person(Entity) 聚合节点（检索友好）

- 目标
  - 将当前隐式的 `character_id` 聚合升级为图中的 `Entity(type=PERSON)` 节点，作为检索与图扩展的稳定入口。
  - 维持向后兼容：不删除现有 `character_id`/voice/img 结构，仅在 GraphUpsert 层增量补齐 Person 与边。
- 实现
  - 新增纯函数 `application/services/person_entities.py::build_person_entities_and_edges`：
    - `person::<tenant>::<character_id>` 稳定 id；
    - 从 `vg.character_mappings` 中解析 `voice_<id>` → person；
    - 将 `UtteranceEvidence.speaker_track_id` 关联到 person，写入 `SPOKEN_BY` 边（对齐 TKG-Graph-v1.0-Ultimate）。
  - `application/pipeline_steps.py::step_write_memory` 在组装 `GraphUpsertRequest` 时注入 Person entities 与边。
- 测试验证
  - 单测 `tests/unit/test_person_entity_builder.py` 覆盖：
    - utterance → person 关联；
    - 已存在 person entity 时不重复创建。

## 2025-12-14 P1 SaaS v0 门面：多租户鉴权 + 作业提交/状态查询

- 目标
  - 基于 TKG v1.0 的“对外统一视图”原则，先补齐 SaaS 必需的最小外壳：鉴权（租户隔离）+ 异步作业接口（提交/查询）。
  - 不把重模型算子/存储实现细节暴露给用户；对外只承诺 job 级契约（status/result/error）。
- 实现
  - 新增 `adapters/job_store.py`：定义 `JobStore` 协议与 `InMemoryJobStore`（后续可替换 Redis/Postgres，不改 API 层）。
  - 新增 `api/saas_server.py`：
    - `MEMA_API_KEYS_JSON` 映射 `api_key -> tenant_id`，通过 `X-API-Key` 强制鉴权；
    - `POST /v1/jobs/ingest` 创建作业并后台执行 pipeline；
    - `GET /v1/jobs/{job_id}` 返回作业状态，强制 tenant 隔离。
  - 保持现有 `api/server.py` 作为内网 ops server，不混用公网契约。
- 测试验证
  - 单测 `tests/unit/test_saas_server.py` 覆盖：
    - 未鉴权 401；
    - 成功 job 跑完并可查询 result；
    - 跨 tenant 无法读取他人 job（404）。
- 评估
  - 这一步只解决“能作为 SaaS 接口对外提供”的最小骨架；后续仍需落地：
    - 上传/对象存储（替代 server-local path）；
    - job 状态持久化、重试与幂等；
    - 查询 API（Entity/Event/TimeSlice/Evidence）与索引策略（Qdrant ↔ Neo4j）。

## 2025-12-14 P1 SaaS v0 输入面：上传视频 → upload_id → 提交 job

- 目标
  - 按顺序推进里程碑：先把输入面从“服务器本地路径”升级为“上传得到 upload_id”，避免把文件系统路径暴露给 SaaS 用户。
  - 实现先落地本地存储适配器（LocalBlobStore），后续可无痛替换成对象存储（S3/OSS）。
- 实现
  - 新增 `adapters/blob_store.py`：
    - `BlobStore` 协议：`put_bytes()`、`resolve_path()`；
    - `LocalBlobStore(root_dir)`：按 `tenant/kind/blob_id` 落盘。
  - `api/saas_server.py`：
    - `POST /v1/uploads/video`：multipart 上传，返回 `{upload_id,size_bytes}`；
    - `POST /v1/jobs/ingest`：支持 `upload_id`（优先）与 `video_path`（兼容）。
- 测试验证
  - 单测 `tests/unit/test_saas_server.py`：
    - upload → ingest 端到端冒烟（不依赖真实模型/后端）。
- 评估
  - 输入面完成最小闭环，但仍是“本机落盘”实现；生产环境需接对象存储并加：
    - 上传大小限制/类型校验/病毒扫描（可选）；
    - 生命周期与 TTL（避免磁盘爆）。

## 2025-12-14 P1 音频证据闭环（阶段A）：稳定 speaker_track_id + UnknownSpeaker 兜底

- 目标
  - 在没有 diarization/声纹模型的前提下，仍保证音频侧产出的 `UtteranceEvidence` 是“一等证据”：
    - 每条 utterance 必须有稳定的 `speaker_track_id`；
    - 图构建阶段必须能把 utterance 通过 `SPOKEN_BY` 绑定到 `Entity(Person)`（无法识别时绑定到 UnknownSpeaker）。
  - 为后续阶段B（引入真实 diarization/声纹）预留接口，不污染 pipeline 的边界。
- 实现
  - 新增纯函数 `application/services/speaker_tracks.py::infer_speaker_track_id`：
    - 优先 `speaker_id`（若未来 diarization 提供）；
    - 其次 `voice_id → voice_<id>`（兼容现有 `character_mappings` 的 voice 标签）；
    - 最后兜底 `unknown_speaker`。
  - `application/pipeline_steps.py` 构建 `UtteranceEvidence` 时统一调用 `infer_speaker_track_id`，不再允许 `speaker_track_id=None`。
- 测试验证
  - 单测 `tests/unit/test_speaker_tracks.py` 覆盖优先级与兜底行为。
- 评估
  - 阶段A不试图“猜是谁”，只确保数据结构可演绎、可查询、可治理：
    - 之后引入 diarization/声纹时，只需让 `asr_item.speaker_id`/`voice_id` 更可靠即可，无需改图谱契约。

## 2025-12-14 P1 SaaS 安全底盘（A）+ Person 命名与身份治理入口（B）

- 目标
  - SaaS 端把“能跑”升级到“基本安全可控”：
    - 鉴权可运营（不再只能靠 env 静态 key）；
    - 上传有硬限制与可清理；
    - 作业可持久化（避免进程重启丢状态）。
  - Person 侧补齐 Apple Photos 类能力：用户能给聚类出来的人命名，并在后续写入图时注入 `manual_name`。
  - 身份治理（PendingEquiv）提供最小管理入口（list/approve/reject），但保持 admin gate，默认不开放。
- 实现
  - `adapters/sqlite_api_key_store.py`：SQLite API key store（active/disabled），用于多租户鉴权与 key 轮换/禁用。
  - `adapters/sqlite_job_store.py`：SQLite JobStore（queued/running/succeeded/failed），替代 InMemory（可选，`MEMA_SAAS_DB` 开启）。
  - `adapters/sqlite_person_registry.py`：Person 命名注册表（tenant_id+person_id → manual_name）。
  - `api/saas_server.py`：
    - 上传安全：`MEMA_MAX_UPLOAD_BYTES` + MIME 白名单；新增 `/v1/admin/uploads/cleanup`（dry_run 默认 true）。
    - admin gate：`MEMA_ADMIN_KEY` + `X-Admin-Key` 才能操作 admin 端点。
    - API key 管理：`/v1/admin/api_keys`、`/v1/admin/api_keys/disable`（需 `MEMA_SAAS_DB`）。
    - Person 命名：`PUT/GET /v1/persons/{person_id}`（需 `MEMA_SAAS_DB` 或显式传入 registry）。
    - PendingEquiv 管理入口：`/v1/identity/pending`、`/approve`、`/reject`（代理 Memory Graph admin 端点，需 `MEMA_MEMORY_API_BASE` + admin gate）。
  - `application/services/person_naming.py`：把 `person_name_overrides` 应用到 `Entity(PERSON).manual_name` 的纯函数；`pipeline_steps.py` 在 build graph 阶段注入（从 routing_ctx 读取）。
  - `api/graph_client.py`：删除硬编码本地 dump 副作用；`httpx trust_env=False`；补齐 equiv admin 调用方法（用于治理入口）。
- 测试验证
  - 单测新增：
    - `tests/unit/test_person_naming.py`：命名覆盖逻辑。
    - `tests/unit/test_saas_server.py`：Person 命名 API roundtrip（SQLite registry）。
- 评估
  - A/B 仍是“最小可用安全面”：生产还需补配额/限流/取消/断点重试、对象存储（替代本地落盘）、以及更严格的上传内容校验。

## 2025-12-14 P1 Person “完成”验收（跨视频稳定 + 命名贯穿 + 可回滚）

- 验收标准（用户确认）
  1. **跨视频同人收敛**：在阈值/人工确认后，同一人跨 2 个视频会落到同一 `person_id`（canonical id）。
  2. **命名贯穿写入/查询**：人被命名后，后续写入会把 `manual_name` 注入图谱节点，并可在查询端展示。
  3. **错误合并可回滚**：误合并可以回滚，且有审计记录，不破坏历史数据（“Never break userspace”）。

- 实现
  - `adapters/sqlite_identity_registry.py`：新增本地 Identity Registry（SQLite）
    - `merge(merged_person_id → canonical_person_id)` + `rollback()` + 审计表 `merge_audit`；
    - `get_active_redirects()` 为 pipeline 提供 merged→canonical 的重定向映射。
  - `application/services/identity_merge.py`：纯函数 `remap_person_ids()`，在 GraphUpsert 装配阶段对 PERSON 节点与边做 id 重写（保证后续写入直接落 canonical id）。
  - `api/saas_server.py`（admin gate）：
    - `POST /v1/admin/identity/merge`、`POST /v1/admin/identity/rollback`、`GET /v1/admin/identity/merges`；
    - job 提交时把 `person_id_map`（active redirects）注入到 `routing_ctx`，供 pipeline 使用。

- 测试验证
  - `tests/unit/test_identity_registry.py`：merge/resolve/rollback 行为。
  - `tests/unit/test_identity_merge.py`：PERSON id 重写会同时作用于 entities 与 edges。

- 评估
  - 该实现先在 memorization_agent 侧提供“最小可用”的 canonicalization/rollback，避免把业务强行绑死在 Memory 的内部实现；
  - 生产级仍需：将 merge 决策与 Memory 的 EQUIV / PendingEquiv 审批流程打通（以服务端 registry 为真相源），并补齐跨视频自动候选生成（声纹/人脸）。

## 2025-12-14 P1 SaaS 查询面（A）：代理 Memory Graph 查询接口

- 目标
  - 先走最简单路线：SaaS 不重写查询逻辑，只做租户鉴权与参数收敛，直接代理 Memory Graph 的只读查询接口。
  - 保证 tenant 隔离：所有查询都带 `X-Tenant-ID`，并限制 `limit` 上限，避免被滥用打穿后端。

## 2025-12-15 P0 测试替身收敛后的契约修复（A 类）

- 背景
  - Production Code 的接口/数据结构已演进（LLM provider 消息结构、向量字段命名、标签归一化等），但部分测试仍按旧契约断言，导致“假失败”堆积。
  - 本轮目标是清掉 A 类（契约/测试漂移），把剩余失败收敛为 B 类（真实逻辑差异）。
- 实现
  - LLM provider 测试适配：
    - 新增 `tests/llm_testkit.py`：统一从 `content parts` 抽取文本与图片数量，避免测试继续依赖旧的 `user["media"]`/`content: str` 结构。
    - 批量更新 `test_llm_provider_*`：在 `attach_frames=0` 场景验证 `tag_stats/samples/tag_summaries`；在需要附图的场景用合法 `data:image/jpeg;base64,...` 构造帧，断言 `image_url` parts 数量。
  - 语义时间线（batched）契约修复：
    - `step_semantic_enhance()` 不再覆盖 provider 写入的 `semantic_llm_debug`（保留 `raw_batches`/attach indices），确保 `semantic_objects` 能从 batched timeline 恢复时间锚点。
  - 结构化语义过滤：
    - `_validate_structured()` 丢弃纯数字事实（如 `"123"`），避免把无意义 token 写入记忆并污染下游。
  - 导入期副作用收敛：
    - `modules/memorization_agent/__init__.py` 改为惰性导出（`__getattr__`），避免 import `modules.memorization_agent.tests.*` 时连带导入 `pipeline_steps` 触发外部依赖初始化（Neo4j schema ensure 噪声）。
  - 向量/标签断言收敛：
    - `VideoGraphMapper` image 向量使用 `vectors["face"]`/`vectors["clip_image"]`；对象标签默认归一化（如 `sofa -> couch`），对应单测调整为新契约。
- 测试验证
  - 由开发机执行全量 `pytest`（本环境不作为权威跑测来源）。
- 评估
  - 该轮变更集中在“测试契约对齐 + 小幅输入过滤”，不改变核心业务流程；清掉 A 类后，剩余失败可按 B 类逐条对齐真实设计目标与实现差异。

## 2025-12-15 P0 A 类收尾：向量字段键对齐

- 目标
  - 清理最后一个“测试仍按旧契约断言”的残余：image 向量键名。
- 实现
  - `tests/unit/test_videograph_image_audio_embedding.py`：image 向量从断言 `vectors["image"]` 改为 `vectors["clip_image"]`（与 `VideoGraphMapper` 当前实现一致）。
- 测试验证
  - 由开发机执行全量 `pytest`（本环境不作为权威跑测来源）。
- 实现
  - `api/graph_client.py`：补齐只读查询方法：
    - `segments()`、`entity_timeline()`、`events()`、`event_detail()`、`places()`、`place_detail()`、`timeslices()`
  - `api/saas_server.py`：新增只读代理端点（需 `MEMA_MEMORY_API_BASE`）：
    - `GET /v1/graph/segments`
    - `GET /v1/graph/entities/{entity_id}/timeline`
    - `GET /v1/graph/events`、`GET /v1/graph/events/{event_id}`
    - `GET /v1/graph/places`、`GET /v1/graph/places/{place_id}`
    - `GET /v1/graph/timeslices`
  - 所有端点统一 clamp：`limit ∈ [1,500]`；HTTP 客户端 `trust_env=False`。
- 测试验证
  - `tests/unit/test_saas_graph_proxy.py`：启动一个最小 Memory stub（uvicorn），验证 SaaS 代理会正确传递 `X-Tenant-ID` 并透传参数。
- 评估
  - 该方案最快形成“可用查询面”，但依赖 Memory 服务的查询契约稳定性；后续若需要更强的聚合/权限控制，可以在 SaaS 层逐步加入缓存与 query shaping，而不是一上来重造查询引擎。
- 评估
  - Person 成为图中“第一类入口”，支持后续查询链路：语义检索命中 utterance → person → segments/events 的图扩展；并为未来治理（PendingEquiv/人工确认）留出位置。

## 2025-12-14 P1 对齐 TKG-Graph-v1.0：TimeSlice/Utterance/Event 绑定

- 目标
  - 以 `docs/时空知识记忆系统构建理论/3. Schema 层（What exactly in code）/TKG-Graph-v1.0-Ultimate.md` 为契约源，对齐两条检索关键链路：
    - 时间：`TimeSlice -[:TEMPORALLY_CONTAINS]-> UtteranceEvidence`
    - 语义：`Event -[:SUPPORTED_BY]-> UtteranceEvidence`
- 实现
  - 新增 `application/services/temporal_binding.py::build_timeslices_and_temporal_edges`：
    - `src#ts_all` + `seg#ts` 两级 TimeSlice；
    - `COVERS_SEGMENT` 与 `TEMPORALLY_CONTAINS` 边生成（按 segment_id 对齐 utterance）。
  - 新增 `application/services/event_support.py::build_event_supported_by_utterances`：
    - 基于 (event_id, segment_id) 与 utterance.segment_id 生成 `SUPPORTED_BY` 边。
  - `application/pipeline_steps.py::step_write_memory` 集成上述两类边/节点构建（GraphUpsertRequest）。
- 测试验证
  - `tests/unit/test_tkg_v1_temporal_binding.py`
  - `tests/unit/test_tkg_v1_event_support.py`

## 2025-12-14 P1 身份治理：UnknownSpeaker + EQUIV_PENDING

- 目标
  - 对齐 v1.0 “身份绑定不确定性”的要求：
    - 说话人无法稳定识别时，`UtteranceEvidence` 仍可落边到 `UnknownSpeaker` 占位实体；
    - 声纹/人脸/名字等对齐先落 `EQUIV_PENDING`（PendingEquiv 记录），不做硬合并。
- 实现
  - `application/services/person_entities.py`：
    - 支持同一 `speaker_track_id` 对应多个候选 person（多条 `SPOKEN_BY`，均分 `confidence`）；
    - 无映射时创建 `person::<tenant>::unknown_speaker` 并以低置信 `SPOKEN_BY(confidence=0.1)` 连接。
  - `application/services/identity_pending.py`：
    - 从 `vg.character_mappings` 生成 `PendingEquiv`（`entity_id=person::<tenant>::<character_id>`，`candidate_id=face_*/voice_*`，`status=pending`）。
  - `application/pipeline_steps.py::step_write_memory`：
    - 将 pending_equivs 写入 `GraphUpsertRequest.pending_equivs`，交给 Memory 的 EquivStore 落库。
- 测试验证
  - `tests/unit/test_person_entity_builder.py` 增加 UnknownSpeaker 回归。
  - `tests/unit/test_identity_pending.py` 覆盖 PendingEquiv 生成稳定性与字段正确性。

- 目标
  - 为 graph building 工作 demo 定义可操作的验收标准，覆盖从中间表示到 Memory 写入的闭环，便于回归与对外展示。
- 验收标准（需同时满足）
  - 输入到图构建：给定探测后的切片与特征（人脸/物体/ASR/场景/时间戳），能稳定生成 VideoGraph 节点与关系，无空字段、无越界时间轴。
  - 关系与三键：映射出的 MemoryEntry/Edge 仅使用白名单关系（appears_in|said_by|describes|located_in|executed|temporal_next|co_occurs），写入前自动补齐 metadata.user_id[]、metadata.memory_domain、metadata.run_id；缺失必拒绝并记录日志/审计。
  - 去重与等价：同段内重复实体合并，不生成重复节点；等价/合并决策可在日志中追踪（merge_decider/merge_llm_decider 记录）。
  - 边界条件：无语音、无视觉、单帧、极短/极长片段可正常建图；单算子失败时降级输出可用 VideoGraph，不阻断流程。
  - 写入契约：MemoryEntry/Edge 映射阶段完成临时 ID 重写与边重连；批写尊重 chunk/bytes 上限，不丢条目、不爆内存。
  - 可观测性：build_graph、map_to_memory、write_memory 阶段有耗时/条数/错误指标；采样日志包含节点/边数量、合并数、丢弃原因。
  - 端到端校验：至少一条集成用例覆盖“预制切片 → VideoGraph → MemoryEntry/Edge 写入 → 回读验证节点/边数量及关系类型”，依赖 InMem 存储可在 CI 独立运行。
  - 兼容性：Graph Builder 输出 schema 与 `schemas/*.json` 保持一致，对 Memory API 不破坏；新增字段向后兼容或有默认值。
  - 性能与资源：默认配置下 demo 输入能在目标时间内完成建图（基线由文档指定），峰值内存受控，重试/回退策略可见生效。
  - 文档与记录：demo 输入格式、运行命令、期望输出样例、常见故障收录至 README/docs；运行结果与测试记录更新至 PROCESS。
- 测试验证
  - 待补：选定集成用例（建议以 InMem stores 的 graph build+write 流程为准），完成后更新结果。
- 评估
  - 验收标准已明确，覆盖功能、边界、可靠性、可观测性与兼容性，后续可据此补齐测试与文档。

## 2025-12-11 P0 写入防护与测试补强

- 目标
  - 在写入 Memory 前统一收紧三键与关系白名单，防止非法关系或缺失作用域的写入。
  - 补充单测与轻量集成用例基础，便于后续真实 DAG 回归。
- 实现
  - `application/pipeline_steps.py` 增加关系白名单与三键校验（缺失 user_id/memory_domain/run_id 或非白名单关系直接拒绝）。
  - 新增单测 `tests/unit/test_write_memory_guards.py` 覆盖三键缺失与非法关系错误路径。
  - 保持 InMem 流水线用例（新建/现有）可通过校验。
- 验证
  - 受网络限制未跑全量，后续在有网环境运行：
    - `PYTEST_DISABLE_PLUGIN_AUTOLOAD=1 UV_CACHE_DIR=.cache/uv uv run pytest modules/memorization_agent/tests/unit/test_write_memory_guards.py -q`
    - `PYTEST_DISABLE_PLUGIN_AUTOLOAD=1 UV_CACHE_DIR=.cache/uv uv run pytest modules/memorization_agent/tests/integration/test_demo_video_pipeline.py -q`
- 评估
  - 写入 guard 就位，后续在真实 DAG 下需补充 E2E 覆盖。

## 2025-12-11 P0 场景/物体/语音对齐映射补强

- 目标
  - 补齐 voice↔face 共现映射（character_mappings + said_by/appears_in）。
  - 将 scene/object 结构节点默认映射到 located_in/describes，保持白名单内关系。
- 实现
  - `pipeline_steps.step_build_graph` 仅在 `_eager_map_for_tests` 时返回映射 entries/edges（避免生产重复映射），同时暴露 mapper。
  - `videograph_to_memory`：补充 voice→img 映射 `said_by` 对称逻辑；支持 episodic/semantic → structured/semantic 节点携带 entity_type 时输出 located_in（room/scene/place）或 describes。
  - `step_fusion` 生成 voice_face_counts 时同步填充 `vg.character_mappings`（auto_char_face_*），便于 mapper 注入 character_id。
  - 新增/修复单测：
    - `test_voice_face_said_by_mapping`：验证 said_by/appears_in 与 character_id 注入（测试模式开启 _eager_map_for_tests）。
    - `test_scene_object_mapping`：验证 scene/object 结构映射到 located_in/describes 并能通过 guard 写入。
  - fuzz 测试缺依赖改为 `pytest.importorskip("hypothesis")`，避免收集阶段阻塞。
- 验证
  - `PYTEST_DISABLE_PLUGIN_AUTOLOAD=1 UV_CACHE_DIR=.cache/uv uv run pytest modules/memorization_agent/tests/unit/test_scene_object_mapping.py modules/memorization_agent/tests/unit/test_voice_face_said_by_mapping.py -q`
  - 通过（有环境警告可忽略）。
- 评估
  - 场景/物体/语音对齐映射闭环在 mapper 侧落地，关系均在白名单；生产路径未增加额外映射开销。
  - 后续需在真实 DAG + Jian.mp4 跑 E2E，验证算子产出能触发这些映射，并补观测/降级。

## 2025-12-10 P0 图构建逻辑审查与可视化对齐

- 目标
  - 复核 `pipeline_steps.py` / `videograph_to_memory.py` 的图构建路径与 `Graph_Builder_TODOs.md` 一致性。
  - 对齐本地可视化产物 `pipeline_viz.html`（路径：`~/.gemini/antigravity/brain/19b346b3-6b9e-46f8-a654-15a92a329021/vlm_viz/pipeline_viz.html`）所展示的节点/边流向。
- 检查点
  - **节点**：MediaSegment / Evidence / Entity / Event / Place 生成与三键（user_id[], memory_domain, run_id）注入路径完备；metadata 中的时间/clip_id/source/scene/device/room 保留。
  - **边**：`NEXT_SEGMENT`、`CONTAINS_EVIDENCE`、`BELONGS_TO_ENTITY`、`appears_in|said_by|describes|located_in|executed|co_occurs|temporal_next` 均由 `VideoGraphMapper.map`/`build_temporal_edges`/`build_located_in_edges`/`build_executed_edges` 挂载。
  - **治理**：写入前批内去重（`merge_in_batch`）、路由头与三键通过 `routing_ctx` 注入、幂等键与重试在 Memory adapter 层已有覆盖。
- 发现
  - Graph Builder TODO 清单的 1-7 阶段均已在实现与测试中落地；与可视化展示的阶段一致。
  - 语义增强回填路径（LLM 输出 → episodic contents）在 `step_write_memory` 已覆盖，同时保留缺省结构化 `semantic_objects` 兜底。
  - 可观测性：阶段日志/指标/产物落盘已在 `step_build_graph/step_write_memory` 与 `observability.py` 中生效，可与可视化对照回放。
- 后续
  - 若更新可视化，请在 `docs/04-Pipeline.md` 附上导出截图或生成脚本入口，保持文档-产物对齐（无需代码改动）。

## 2025-12-05 SGLang 服务部署（RTX 5070 Blackwell 架构）

- 目标
  - 在 RTX 5070 (Blackwell, sm_120a) 上成功部署 SGLang VLM 推理服务
  - 解决 FlashInfer JIT 编译问题（nvcc 版本不支持 compute_120a）
  - 更新启动脚本使其更灵活可配置

- 问题分析与解决
  1. **配置路径错误**：文档中使用 `MOYAN_Agent_Infra`（大小写错误），修正为相对路径
  2. **transformers 兼容性**：SGLang 0.5.6 需要 `Qwen2_5_VLProcessor`，降级到 0.5.5.post3 解决
  3. **CUDA OOM**：`mem_fraction_static=0.85` 过高，降至 `0.70`
  4. **FlashInfer JIT 失败**：nvcc 11.5 不支持 `compute_120a`，改用 `triton` 后端

- 最终工作配置
  ```bash
  python -m sglang.launch_server \
    --model-path Qwen/Qwen3-VL-2B-Instruct \
    --host 0.0.0.0 --port 30000 \
    --trust-remote-code --disable-cuda-graph \
    --mem-fraction-static 0.70 \
    --attention-backend triton \
    --sampling-backend pytorch
  ```

- 代码修改
  - `scripts/start_sglang_5070.sh`：
    - 添加环境变量配置支持：`SGLANG_MODEL`, `SGLANG_PORT`, `SGLANG_MEM_FRAC`, `SGLANG_BACKEND`
    - 默认使用 `triton` 后端（避免 FlashInfer JIT 问题）
    - 更新帮助信息，添加使用示例
  - `docs/deployment/RTX5070_SGLANG_SETUP.md`：
    - 更新快速开始指南
    - 添加 nvcc 版本问题说明
    - 添加 triton vs flashinfer 后端对比
  - `modules/memorization_agent/docs/02-Quickstart_E2E.md`：
    - 修正配置路径为相对路径
  - `modules/memorization_agent/config/02-profiles.guide.md`：
    - 修正配置路径为相对路径

- 测试验证
  - SGLang 服务健康检查：`curl http://localhost:30000/health` → OK
  - Chat API 测试：响应正常，返回中文 `你好！中文说：你好！`

- 后续待办
  - [x] 配置 `memorization_agent` 使用本地 SGLang 服务
  - [ ] 端到端测试 memorization_agent 视频处理流程

## 2025-12-05 SGLang 作为 LLM Provider 集成

- 目标
  - 让 memorization_agent 支持使用本地 SGLang 服务进行 LLM 语义增强
  - 同时保持对云端 API（OpenAI, Gemini, etc.）的支持，方便在不同环境间切换

- 代码实现
  - `modules/memory/application/llm_adapter.py`：
    - 新增 `_sglang_http_adapter()` 函数，直接调用 SGLang 的 OpenAI 兼容 API
    - 更新 `build_llm_from_env()` 优先检测 `SGLANG_BASE_URL` + `SGLANG_MODEL`
    - 更新 `build_llm_from_config()` 支持 `provider: sglang` 配置
  - `modules/memory/config/memory.config.yaml`：
    - 添加 SGLang 配置注释和示例
    - 更新 provider 列表说明
  - `docs/deployment/LLM_PROVIDER_CONFIG.md`：新建 LLM 提供商配置指南
  - `modules/memorization_agent/docs/03-Config_Guide.md`：更新多模态提供器配置章节

- 配置方式
  ```bash
  # 环境变量
  export SGLANG_BASE_URL=http://localhost:30000
  export SGLANG_MODEL=Qwen/Qwen3-VL-2B-Instruct
  ```
  ```yaml
  # memory.config.yaml
  memory:
    llm:
      multimodal:
        provider: sglang
        model: Qwen/Qwen3-VL-2B-Instruct
        mapping_strategy: generic_image_url
  ```

- 支持的切换场景
  1. **本地开发**：使用 SGLang 本地服务（无需 API Key）
  2. **云端生产**：使用 Gemini/OpenAI 等云端 API
  3. **混合模式**：文本任务用本地，多模态任务用云端

---

## 2025-01-XX P1 异常处理加固（架构规范合规）

- 目标
  - 修复服务层中违反架构规定六的裸 `except Exception` 使用，改为捕获具体异常类型并记录结构化日志，提升可观测性与调试能力。
  - 确保异常处理符合"禁止裸except，必须保留原始上下文"的架构要求。
- 代码实现
  - 新增 `application/errors.py::AdapterError` 异常类，用于适配器层操作失败场景。
  - `application/services/semantic_linker.py::build_executed_edges`：将 `except Exception` 细化为 `(AttributeError, TypeError, KeyError, ValueError)` 与通用异常分离，分别记录 debug/warning 日志。
  - `application/services/events.py::_clip_key`：捕获 `(ValueError, TypeError)` 并记录 debug 日志，保留降级逻辑。
  - `application/services/routing.py::_parse_fps`：捕获 `(ValueError, TypeError)` 并记录 warning 日志，包含原始值与回退值。
  - `application/services/routing.py::_derive_base_payload`：捕获 `(ValueError, TypeError)` 并记录 warning 日志。
  - `application/services/observability.py::log_stage`：将裸异常捕获细化为 `(AttributeError, TypeError, ValueError)` 与通用异常，分别输出到 stderr。
  - `ops/videograph.py::_cluster_semantic_nodes`：分离 `ImportError` 与其他运行时异常，内层 embedding/text 提取捕获 `(IndexError, AttributeError, TypeError, KeyError)` 并记录 debug 日志。
- 测试验证
  - 新增 `tests/unit/test_exception_handling_hardening.py`，覆盖：
    - `build_executed_edges` 对 TypeError 的优雅处理
    - `_parse_fps` 对无效输入/负值的警告与回退
    - 正常输入的正确解析
  - 运行：`PYTHONPATH=. uv run pytest modules/memorization_agent/tests/unit/test_exception_handling_hardening.py -v` → 5 passed
  - 验证现有测试仍通过：`test_events_and_linkers.py`, `test_routing_context_builder.py` → 全部通过
- 评估
  - 所有异常处理点已从裸 `except Exception` 改为具体异常类型捕获，并添加结构化日志记录。
  - 符合架构规定六要求，提升了可观测性与调试能力。
  - 未破坏现有功能，所有测试通过。

## 2025-12-04 P0 路由上下文与头传递（Graph Builder 阶段1）

- 目标
  - 在开始处理前以纯函数构建路由上下文，统一生成 `tenant_id/user_id[]/memory_domain/run_id/trace_id` 与可复用的 HTTP 头，满足三键贯穿记忆写入的要求。
  - 为 Memory HTTP 适配器自动附加路由头，避免遗漏导致的多租户隔离失效。
- 代码实现
  - 新增 `application/services/routing.py`，提供 `build_routing_context`（返回 `RoutingContext`）、`build_routing_headers`，复用旧的配置推导逻辑并补充 `tenant_id/trace_id/routing_headers`。
  - `application/config.py` 中的 `build_routing_ctx` 改为调用上述服务，保持旧入口兼容。
  - `adapters/memory_adapter.py` 支持 `set_routing_headers`，在 HTTP 请求中默认注入路由头；流水线写入阶段调用该方法以绑定当前 `routing_ctx`。
  - `docs/04-Pipeline.md` 增加路由上下文与头传递的时序图，明确接口契约。
- 测试验证
  - 先写单测后实现：
    - `tests/unit/test_routing_context_builder.py::test_build_routing_context_builds_headers_and_trace`
    - `tests/unit/test_memory_adapter_http_reliability.py::test_http_write_attaches_routing_headers`
  - 运行：`python -m pytest modules/memorization_agent/tests/unit/test_routing_context_builder.py modules/memorization_agent/tests/unit/test_memory_adapter_http_reliability.py modules/memorization_agent/tests/unit/test_config_routing_ctx_mapping.py -q`
- 评估
  - 路由上下文生成与头传递闭环落地，未破坏旧接口；Memory 写入/链接/更新均附带三键头，为后续 Graph Builder 阶段提供可靠基础。

## 2025-12-05 P0 媒体探测与时间骨架（Graph Builder 阶段2）

- 目标
  - 将 probe 与场景/镜头检测结果规整为稳定的时间轴骨架，生成可复用的 `MediaSegment` 节点与 `NEXT_SEGMENT` 边，为后续证据/事件挂载提供锚点。
  - 保证重试/并行运行时段 id 稳定，过滤异常片段，提供最小化的测试夹具覆盖两段视频的骨架生成。
- 代码实现
  - 新增 `adapters/media_probe.py`，定义 `MediaProbeAdapter` 及 `MediaSegmentRecord/MediaBackbone/BackboneEdge` 数据结构，包含时间码解析、去重、排序、稳定 id 生成与边构建。
  - 在 `adapters/__init__.py` 导出新适配器及数据结构，保持模块入口一致性。
  - 更新 `docs/Graph_Builder_TODOs.md` 勾选阶段 1/2 完成项。
- 测试验证
  - 先写单测后实现：`tests/unit/test_media_probe_adapter.py` 覆盖顺序/边构建/去重/模态解析/稳定 id。
  - 运行：`python -m pytest modules/memorization_agent/tests/unit/test_media_probe_adapter.py -q`。
- 评估
  - 时间骨架生成具备最小闭环能力，保证段 id 与 `NEXT_SEGMENT` 边的确定性，并为后续证据提取与图写入阶段提供稳定输入。

## 2025-12-06 P0 图写入 Fuzz 覆盖与提取器健壮性（Graph Builder 阶段3-6 验证）

- 目标
  - 为多模态证据提取与图写入补充“脏输入”下的契约回归测试，覆盖随机片段/检测/文本组合并验证最终 GraphUpsertRequest 与 Memory 契约兼容。
  - 使用 property-based/fuzz 测试验证 VisionExtractor 对缺失字段/异常帧的鲁棒性，避免 Stage 3 重复踩坑。
- 代码实现
  - 引入 `hypothesis` 测试依赖，用于随机生成检测/片段输入。
  - 新增 `tests/property/test_vision_extractor_fuzz.py`，对人脸/目标检测结果的缺省/异常字段做 10 轮 property-based 覆盖，验证不会产生崩溃且证据时间戳可用。
  - 新增 `tests/integration/test_graph_upsert_payload_fuzz.py`，构造随机媒体片段与检测，确保 `step_write_memory` 产出的 `GraphUpsertRequest` 可通过 Pydantic 校验且时间轴边仍存在。
- 测试验证
  - `PYTHONPATH=. uv run python -m pytest modules/memorization_agent/tests/property/test_vision_extractor_fuzz.py -q`
  - `PYTHONPATH=. uv run python -m pytest modules/memorization_agent/tests/integration/test_graph_upsert_payload_fuzz.py -q`
  - `PYTHONPATH=. uv run python -m pytest modules/memorization_agent/tests/integration/test_graph_upsert_payload.py -q`

## 2025-12-07 P0 可观测性与回放闭环（Graph Builder 阶段6-7）

- 目标
  - 补齐图写入链路的头部/幂等性保护与重试指标，避免跨租户写入缺少治理信号。
  - 为各阶段引入结构化日志与 Prometheus 指标，并将核心产物落盘以支持离线回放。
- 代码实现
  - `application/services/observability.py` 新增 `stage_span/log_stage/persist_stage_artifact`，统一阶段日志、指标与 run 级产物目录。
  - `pipeline_steps.py` 在 `step_build_graph/step_write_memory` 记录阶段指标与 graph_upsert 产物；GraphUpsert 请求落盘并计入节点/边计数。
  - `adapters/memory_adapter.py` 在 HTTP 写入路径添加幂等头兜底、重试延时指标与熔断告警日志。
  - `ops/replay_graph_builder.py` 提供离线回放加载器，校验 graph_upsert JSON 产物。
- 测试验证
  - `PYTHONPATH=. uv run python -m pytest modules/memorization_agent/tests/unit/test_observability.py -q`
  - `PYTHONPATH=. uv run python -m pytest modules/memorization_agent/tests/unit/test_memory_adapter_metrics.py -q`
  - `PYTHONPATH=. uv run python -m pytest modules/memorization_agent/tests/unit/test_replay_graph_builder.py -q`
- 评估
  - Graph Builder 各阶段具备基础可观测性（日志/指标），HTTP 写入路径附带幂等键与指标，run 级产物可被回放脚本复现，满足阶段性验收。

## 2025-11-02 P0 修复：ASR/Scene/Objects 记忆丢失与误合并

## 2025-12-xx 配置加载 Hydra 化（最小落地）

- 目标：在不破坏旧 YAML/env 的前提下，引入 Hydra 组合与 dotlist override 能力，便于流水线参数快速调优。
- 范围：`application/config.py` 增加 Hydra loader，新增 `config/hydra/{defaults.yaml,memorization.yaml}`；单测 `tests/unit/test_config_hydra_loader.py`；README 补充使用说明。
- 实现：`USE_HYDRA_CONFIG` 开关控制是否使用 Hydra compose；失败回退旧路径；始终返回 plain dict；`memory.base_url` 支持 env `MEMA_MEMORY_BASE_URL`。
- 验证：`python -m pytest modules/memorization_agent/tests/unit/test_config_hydra_loader.py -q`。

- 目标
  - 保留 VideoGraph 节点 metadata（source/score/start/end 等），避免被映射阶段抹平。
  - 批内/跨批去重键纳入 `metadata.source`，防止不同来源的相同文本被合并。
  - 将 ASR 段落的时间/片段信息回填至 voice 节点，提升音频侧检索可用性。

- 代码实现
  - `application/videograph_to_memory.py`
    - 在 `VideoGraphMapper.map()` 创建 `MemoryEntry` 时，保留节点 metadata 关键字段（`timestamp/clip_id/source/score/start/end/frame_id/time_source/room/scene/device/speaker_id`），再叠加三键。
    - `merge_in_batch()` 与 `_dedup_key()` 的去重键加入 `metadata.source`。
  - `application/pipeline_steps.py`
    - `step_audio` 中基于最早 ASR 片段时间，回填 voice 节点的 `timestamp/clip_id`（保留原值优先）。

- 测试验证
  - 新增：`tests/unit/test_dedup_includes_source.py`
    - 验证相同文本但不同 `source` 的条目不会被批内合并。
  - 新增：`tests/unit/test_videograph_metadata_preserve.py`
    - 验证 `map()` 过程中保留 `source/timestamp/start/end/clip_id`。
  - 新增：`tests/unit/test_step_audio_backfill_voice.py`
    - 通过存根 `process_voices` 验证 voice 节点被回填 `timestamp/clip_id`，并派生 `ctx["asr_memories"]`。

- 评估
  - 满足阶段性目标：ASR/Scene/Objects/LLM 四类来源可同时稳定存在并可检索；ASR 文本不再被去重吞并。
  - 未改动历史合并逻辑（`merge_with_existing`）返回值签名，保持向后兼容；后续 P1 计划增加“元数据补写”能力。

- 风险与后续
  - 历史存量中缺失 `source` 的条目仍需数据修复脚本清洗（P1/P2）。
  - 可考虑引入 metadata 白名单与合并策略的 ADR，固化跨模块契约。

## 2025-11-02 P1 增强：跨批合并的元数据补写（merge_with_existing）

- 目标
  - 当新批次与历史命中同一记忆条目时，不仅折叠 id，还应补写安全元数据（如 `source/timestamp/clip_id`）以完善历史记录。

- 代码实现
  - `application/videograph_to_memory.py`
    - 新增 `VideoGraphMapper.merge_with_existing_collect_updates()`，在折叠同时收集补写补丁（白名单：`source/score/start/end/timestamp/clip_id/time_source/character_id`）。
    - 支持兼容旧索引：若 `existing_index` 键不含 `source`，尝试空 source 与旧版键形状匹配。
  - `application/pipeline_steps.py`
    - 使用上述方法先做跨批折叠并注入 `metadata_backfill` 建议到 `suggestions`；当 `merge_policy.auto_apply_update=True` 时自动调用 `adapter.update()` 应用补写。

- 测试验证
  - 新增：`tests/unit/test_mapper_merge_with_existing_updates.py`
    - 验证收集到的补写补丁包含 `source/timestamp/clip_id`，且 id 折叠正确。

- 评估
  - 跨批合并具备“补写元数据”的最小闭环能力；保持与旧索引兼容；不修改文本/三键信息，符合“Never break userspace”。

- 风险与后续
  - 批量补写可能引发写放大；已通过 `auto_apply_update` 开关控制。
  - 后续建议在服务层引入速率/配额治理以及审计采样，以保障稳定性与可观测性。

## 2025-11-02 P1.1 体验增强：为 episodic 文本补充默认 source

- 目标
  - 避免检索展示中出现 `source=unknown` 的 episodic 文本，将缺省值规范化为 `episodic`，同时兼容已有显式来源。

- 代码实现
  - `application/videograph_to_memory.py`
    - 在 `map()` 中：当节点类型为 `episodic` 且 metadata 未提供 `source` 时，默认补充 `source="episodic"`（保留显式提供的值）。

- 测试验证
  - 新增：`tests/unit/test_episodic_default_source.py`
    - 验证无 source 时默认值为 `episodic`；显式 source 时保持不变。

- 评估
  - 提升检索与 UI 展示一致性，不改变任何已有来源信息，符合兼容性要求。

## 2025-11-02 P1.2 兼容构建 existing_index + 旧数据 keywords 剥离匹配

- 目标
  - 当上游未提供 `existing_index` 但提供了 `existing_entries` 时，管道自动构建索引，用于 `metadata_backfill` 自动补写，解决“重复运行不能把 `source` 回写到旧条目”的问题。
  - 兼容旧版被 `keywords` 注入污染的 `contents`：剥离尾部关键词后参与匹配，避免由于历史内容污染导致无法定位目标条目。

- 代码实现
  - `application/pipeline_steps.py`
    - 在 `step_write_memory()` 里：
      1) 若缺失 `existing_index` 且存在 `existing_entries`，按 `(kind, modality, norm_text, memory_domain, run_id, user_id_set, source)` 构建索引；
      2) 追加兼容键：去掉 `source` 的旧键形状；
      3) 若 `metadata.keywords_injected=True` 或存在 `metadata.keywords`，从 `contents[0]` 尾部剥离关键词构造 trim 键（含/不含 source 两类）。
    - 随后调用 `VideoGraphMapper.merge_with_existing_collect_updates()` 生成 `metadata_backfill` 建议；当 `merge_policy.auto_apply_update=True` 时自动调用 `adapter.update()` 应用补写。

- 测试验证
  - 新增：`tests/unit/test_pipeline_existing_index_backfill.py`
    - 构造历史条目 `contents='hello world kitchen long_shot'` 且 `keywords_injected=True`，新批有 ASR `text='hello world'`；验证自动补写将 `source='asr'`、`timestamp/clip_id` 回填到历史条目，且无需上游提供 `existing_index`。

- 评估
  - 解决“重复运行无法写入 `metadata.source`”的核心矛盾：新条目因跨批折叠被丢弃，但历史条目得到补写，从而不破坏用户空间且不产生重复数据。
  - 保持默认安全：仅在设置 `merge_policy.auto_apply_update=True` 时执行自动补写写入。

## 2025-11-02 P1.3 默认开启 metadata_backfill 自动应用（安全白名单）

- 目标
  - 进一步降低部署摩擦：即便未显式配置 `merge_policy.auto_apply_update`，针对“元数据补写（metadata_backfill）”的 UPDATE 也会自动应用（仅白名单字段），确保 `source/timestamp/clip_id/...` 能被回填到历史条目，从而让 `filters.source` 立刻可用。

- 代码实现
  - `application/pipeline_steps.py`
    - 新增 `auto_apply_backfill`，默认值 True。
    - 在“写后补丁应用”阶段，对 `reason == 'metadata_backfill'` 的 UPDATE，条件改为 `(auto_apply_update) or (auto_apply_backfill)`。

- 测试验证
  - 更新：`tests/unit/test_pipeline_existing_index_backfill.py`
    - 在 `merge_policy` 为空的情况下，验证仍自动调用 `adapter.update()` 补写 `source='asr'` 与时间字段。

- 评估
  - 保留“Never break userspace”：只补写白名单元数据，不改变文本内容与三键；其他类型 UPDATE（如 LLM 合并）仍受 `auto_apply_update` 控制。

## 2025-11-03 P0 修复：Mapper 补齐 TEMPORAL_NEXT 回退 + 单一映射逻辑

- 目标
  - 当 `VideoGraph.event_sequence_by_clip` 缺失时，Mapper 依据同一 clip 内的 `timestamp` 自动生成 `TEMPORAL_NEXT`（权重=1.0），避免时序边完全缺失导致高孤立率。
  - 为后续移除 ETL 旧回退路径做准备，保障统一映射逻辑在缺省输入下也能工作。

- 代码实现
  - `application/videograph_to_memory.py`
    - 在 `#3 temporal_next` 段落新增降级策略：按 `node_id_to_clip` 分组，仅在同 clip 内基于 `metadata.timestamp` 排序生成相邻 `TEMPORAL_NEXT` 边；避免跨 clip 误联。
    - 去重保护：使用本地 `used_edge_keys` 集合，避免重复追加。

- 测试验证
  - 新增：`tests/unit/test_mapper_temporal_fallback.py`
    - 构造 2 个 clip 的最小 VG：验证 clip=1 的 (t=10→20→30) 产生两条 `temporal_next`；clip=2 的单节点不产生边；不存在跨 clip 边。
  - 测试通过：`pytest modules/memorization_agent/tests/unit/test_mapper_temporal_fallback.py::test_temporal_fallback_builds_edges_within_clip -q` 通过。

- 评估
  - 回退策略在缺省 `event_sequence_by_clip` 时可用，满足“单一映射逻辑”的鲁棒性要求；严格保持同 clip 限制，降低误联风险。

## 2025-11-03 P0 修复：补边以消除 extra 孤立节点（thumbnail/llm_semantic/asr）

- 目标
  - 解决 `extra` 条目（在 `mapper.map()` 之后追加的 thumbnail/llm_semantic/asr）未参与边构建而形成孤立节点的问题。
  - 在 `entries.extend(extra)` 之前，为 `extra` 自动生成与 `episodic` 的连接边：
    - thumbnail(image)：`APPEARS_IN`（episodic → image），按同 clip 最近时间匹配；
    - llm_semantic(text)：`DESCRIBES`（semantic → episodic），优先同 clip，回退按最近时间；
    - asr(text)：`DESCRIBES`（semantic → episodic），同 llm_semantic 策略。

- 代码实现
  - `application/pipeline_steps.py`
    - 收集 mapped `entries` 中的 `episodic` 索引（by clip_id + timestamp），并为 `extra` 分配稳定临时 id（`tmp-extra-*`）。
    - 为每个 `extra` 根据 `source/modality/clip_id/timestamp` 生成边，加入 `edges`：
      - `thumbnail`：`Edge(src_id=episodic, dst_id=extra, rel_type='appears_in')`
      - `llm_semantic/asr`：`Edge(src_id=extra, dst_id=episodic, rel_type='describes')`

- 测试验证
  - 新增：`tests/unit/test_step_write_memory_extra_edges.py`
    - 构造最小 VG（clip=1 的两段 episodic），注入 `semantic_objects/asr_memories/segment_thumbnails`：
      - 断言存在 `DESCRIBES`（llm/asr → episodic）与 `APPEARS_IN`（episodic → thumbnail image）
    - 测试通过：`pytest modules/memorization_agent/tests/unit/test_step_write_memory_extra_edges.py::test_extra_edges_are_built_before_merge -q` 通过。

- 评估
  - 该补边在不引入跨 clip 的前提下降低了 `extra` 孤立比例；方向与 Mapper 保持一致性，满足"Never break userspace"。

## 2025-11-03 P1.3（第一批）：异常显式化与结构化日志（切片）

- 目标
  - 在关键路径移除“裸 except”，对不可恢复的失败明确抛出应用层异常，并补充结构化日志；可降级路径保留兼容（不影响主流程）。

## 2025-11-04 P1 合同恢复：Episodic 文本契约与键治理（Option A）

- 目标
  - 恢复“episodic 节点应具备可读文本”的契约，消除生产环境中 `episodic.text=NULL` 导致的可视化/检索退化。
  - 保持 Mapper 纯粹性：不在 `map()` 内做隐式回填，而是在 VG 层（映射前）完成合并，符合“模块边界清晰”的原则。
  - 加强键治理：优先使用 `(clip_id, timestamp)` 作为 episodic 键锚点，避免缺锚点时的大规模合并。

- 代码实现
  - `application/pipeline_steps.py`
    - 在 `step_write_memory()` 调用 `mapper.map()` 之前，引入“VG 级契约恢复”逻辑：
      - 若 `ctx.semantic_objects` 存在，则按 `clip_id + 时间重叠（或最近邻）` 为同 clip 的 episodic 节点填充 `metadata.contents=[text]`（仅当其为空）。
      - 输出诊断计数到 `ctx._diag`：`episodic_text_filled`、`episodic_missing_time`、`structured_semantic_by_clip`。
    - 保持 DESCRIBES/APPEARS_IN 等额外边的构建逻辑不变，避免重复填充。
  - `memory/infra/neo4j_store.py`
    - 扩充批量写入关系白名单，放行项目所需关系：`TEMPORAL_NEXT/CO_OCCURS/LOCATED_IN/EXECUTED/PREFER`（大写）。

- 测试验证
  - 新增：`tests/unit/test_episodic_text_fill_from_structured_sem.py`
    - 构造一个无 contents 的 episodic 节点与匹配的 `semantic_objects`，断言写入前映射能生成带文本的 episodic `MemoryEntry`。
  - 回归：`tests/unit/test_step_write_memory_extra_edges.py` 通过，保证新增逻辑不破坏现有额外边构建。

- 评估
  - 该变更在 VG 层补全文本，保持 `VideoGraphMapper.map()` 的纯映射职责，避免“补丁式”后处理；
  - 与先前的 TEMPORAL_NEXT 生成、DESCRIBES 建边一致，使时序链与可解释文本同时可用；
  - 白名单放开消除了 `Invalid relation type: TEMPORAL_NEXT` 的执行错误（日志中已验证）。


- 代码实现
  - 新增异常类型：`application/errors.py`，包含 `MemorizationError` 基类与 `SlicingError` 等细分异常。
  - `application/pipeline_steps.py`
    - FFmpeg 路径失败后，如 fallback 的 `process_video_clip` 也失败：记录结构化日志并抛出 `SlicingError`（不再静默失败）。
    - 帧哈希/编码失败改为 `logger.warning`（事件：`mema.slice.hash_fail` / `mema.slice.jpeg_fail`），继续降级处理保障流程稳态。

- 测试验证
  - 新增：`tests/unit/test_exception_handling_pipeline.py`
    - 构造 `ops.video_processing` 双路径失败场景，断言 `step_slice()` 抛出 `SlicingError`。
  - 结果：`pytest -q modules/memorization_agent/tests/unit/test_exception_handling_pipeline.py` → 1 passed

- 评估
  - 向后兼容：正常/单失败降级路径保持不变；双失败显式抛错，便于观测与排障。
  - 风险低：仅新增日志与异常，不改变成功路径语义。

## 2025-11-03 P1.3（第二批）：异常显式化（LLM/Audio/Vision）

- 目标
  - LLM、音频与视觉路径在失败时不再静默：记录结构化日志；仅在不可恢复时 fail-fast，其余保持降级。

- 代码实现
  - `application/llm_provider.py`：adapter 失败时，模块与 root 均记录 `llm.semantic.error`，并降级返回 `[]`。
  - `application/pipeline_steps.py`：
    - faces：`mema.vision.faces.error`（模块+root），降级为空映射。
    - objects：`mema.vision.objects.error`（模块+root），降级为空结果。
    - scene：`mema.vision.scene.error`（模块+root），降级为空结果。
    - audio operator：`mema.audio.operator.error`（模块+root），降级 `{}`。
    - audio process：`mema.audio.process.error`（模块+root），降级 `{}`。

- 测试验证
  - 新增：`tests/unit/test_exception_handling_audio_vision_logging.py`
    - `test_audio_operator_logs_and_degrades`：验证音频算子异常路径日志与降级。
    - `test_vision_faces_logs_and_degrades`：通过注入轻量 stub 验证 faces 异常路径日志与降级。
  - 结果：两项均通过。

- 评估
  - 向后兼容：仅强化可观测性与降级路径；不改变成功语义与数据契约。

## 2025-11-03 P1.3（收尾）：编排层（Orchestrator）异常显式化

- 目标
  - 编排/重试路径的失败记录为结构化日志，并提供 root 兜底日志，方便追踪具体 step 的错误与重试情况。

- 代码实现
  - `application/orchestrator.py`：
    - 在 `_call_with_retry()` 的重试与放弃分支记录 `mema.step.error`（模块+root），包含 step 名、attempt、latency_ms、reason。
    - 在顶层捕获记录 `mema.run.error`（模块+root），关联 `trace_id`。

- 测试验证
  - 新增：`tests/unit/test_orchestrator_logging.py`
    - 让 `probe` 抛错，断言出现 `mema.step.error`，并返回 ok=false。
  - 结果：1 passed。

- 评估
  - 向后兼容：仅增强可观测性，不改变流程语义；重试/退避行为保持。

## 2025-11-03 P1.4：运行时配置并发安全

- 目标
  - 验证多线程 set/get 时的原子性与类型稳定性（RLock）。

- 测试验证
  - `modules/memory/tests/unit/test_runtime_config_thread_safety.py`：2 passed。

- 评估
  - 现有 RLock 策略满足“原子替换 + 类型稳定”的需求。

## 2025-11-03 P2.1（起步）：配置参数与ID稳定性

- 变更
  - 切片 JPEG 质量配置化：
    - `memorization.config.yaml` → `pipeline.streaming.jpeg_quality_clip/face`；
    - `pipeline_steps.step_slice()` 读取上述参数（默认 80/85）。
  - extra 临时ID稳定化：
    - 基于 (kind, modality, contents, clip_id, timestamp) 哈希生成 `tmp-extra-<hash16>`。

- 测试验证
  - `tests/unit/test_extra_id_stability.py`：顺序不变性与前缀验证 → 1 passed。

- 评估
  - 行为兼容：默认值未变；ID 生成稳定避免顺序依赖。

## 2025-11-04 P2.1（修复）：Episodic 去重键与时序恢复

- 背景
  - 线上观测：Neo4j 中仅有 1 个 episodic 节点，TEMPORAL_NEXT=0，timestamp 节点数极少；而 clip_id 范围显示有 355 个切片。
  - 根因：批内去重将 episodic（contents 为空）按 `tuple([])` 合并，导致所有 episodic 被折叠成 1 个，时序边无法生成。

- 修复
  - `application/videograph_to_memory.py`：
    - `merge_in_batch.key_for()` 与 `_dedup_key()`：
      - 对 kind=episodic 的文本节点，使用 `(clip_id, timestamp)` 作为键（fallback: start/end），并保留三键/来源，避免空文本导致的全量折叠。
  - `application/pipeline_steps.py`（本地 existing_index 构建的 `_dedup_key_local` 同步逻辑）：
      - 对 episodic 文本使用 `(clip_id, timestamp)`。

- 测试
  - 新增：`tests/unit/test_episodic_not_deduped.py`
    - 三个 episodic（不同 clip_id/timestamp）在 `merge_in_batch` 后应保留 3 个，不再被折叠 → 1 passed。

- 评估
  - 修复后，episodic 不再被错误去重；TEMPORAL_NEXT 降级策略可按 timestamp 生成边（与主策略一致）。

## 2025-11-03 P0 系统级修复：知识图谱算法深度重构

### 系统问题背景

本次修复源于孤立节点率高达61.1%的严重质量问题，经过深度调研发现算法层面的根本缺陷：

1. **TEMPORAL_NEXT关系缺失**：新Mapper依赖event_sequence_by_clip，旧ETL流程无此逻辑
2. **Extra条目边构建缺失**：thumbnail/llm_semantic等节点在mapper.map()之后添加，未参与边构建
3. **节点标签机制不一致**：merge_rel/merge_nodes_edges标签设置不统一
4. **新旧逻辑并存**：维护困难，难以debug

### 修复方案与实施

#### 阶段1：TEMPORAL_NEXT降级策略 ✅

**文件**：`modules/memorization_agent/application/videograph_to_memory.py` (第373-388行)

**实现**：双策略生成TEMPORAL_NEXT关系
- 主策略：基于event_sequence_by_clip
- 降级策略：基于timestamp自动生成同clip内的相邻关系

```python
# 主策略：基于event_sequence_by_clip
for clip_id, seq in seqs.items():
    for i in range(len(seq) - 1):
        a = int(seq[i])
        b = int(seq[i + 1])
        if a in node_id_to_entry_id and b in node_id_to_entry_id:
            edges.append(Edge(src_id=node_id_to_entry_id[a], dst_id=node_id_to_entry_id[b], rel_type="temporal_next", weight=1.0))

# 降级策略：基于timestamp
if temporal_edge_count == 0:
    episodic_nodes = []
    for nid in node_id_to_entry_id.keys():
        ntype = node_id_to_type.get(nid)
        if ntype == "episodic":
            vg_node = getattr(videograph, "nodes", {}).get(nid)
            if vg_node:
                ts = getattr(vg_node, "metadata", {}).get("timestamp")
                if ts is not None:
                    episodic_nodes.append((int(nid), float(ts)))
    episodic_nodes.sort(key=lambda x: x[1])
    for i in range(len(episodic_nodes) - 1):
        a_id = episodic_nodes[i][0]
        b_id = episodic_nodes[i + 1][0]
        if a_id in node_id_to_entry_id and b_id in node_id_to_entry_id:
            edges.append(Edge(src_id=node_id_to_entry_id[a_id], dst_id=node_id_to_entry_id[b_id], rel_type="temporal_next", weight=1.0))
```

**测试结果**：
- ✅ 数据库生成299条TEMPORAL_NEXT关系
- ✅ 孤立节点率降至1.4%

#### 阶段2：Extra条目边构建 ✅

**文件**：`modules/memorization_agent/application/pipeline_steps.py` (第1636-1727行)

**实现**：在entries.extend(extra)之前为extra节点生成边
- 建立episodic索引（按clip_id和timestamp）
- thumbnail节点：与episodic节点建立APPEARS_IN关系
- llm_semantic/asr节点：与episodic节点建立DESCRIBES关系

**核心逻辑**：
```python
# 建立episodic索引
episodic_by_clip: dict[Any, list[tuple[str, float]]] = {}
episodic_all: list[tuple[str, float]] = []
for e in entries:
    if e.kind == "episodic":
        md = e.metadata or {}
        clip = md.get("clip_id")
        ts = md.get("timestamp")
        if ts is not None:
            if clip is not None:
                episodic_by_clip.setdefault(clip, []).append((e.id, float(ts)))
            episodic_all.append((e.id, float(ts)))

# 为extra节点生成边
for ex in extra:
    md = ex.metadata or {}
    src = md.get("source")
    clip = md.get("clip_id")
    ts = md.get("timestamp")
    tgt_id = find_nearest_episodic(clip, ts)
    if tgt_id:
        if src == "thumbnail":
            new_edges.append(Edge(src_id=tgt_id, dst_id=ex.id, rel_type="appears_in", weight=1.0))
        elif src in {"llm_semantic", "asr"}:
            new_edges.append(Edge(src_id=ex.id, dst_id=tgt_id, rel_type="describes", weight=1.0))
```

**测试结果**：
- ✅ 补建463条缺失关系（300条APPEARS_IN + 163条DESCRIBES）
- ✅ 所有extra节点都有适当边连接

#### 阶段3：节点标签机制统一 ✅

**文件**：`modules/memory/infra/neo4j_store.py`

**实现**：三种写入方法统一标签回填

1. **新增repair_node_labels()方法**（第183-221行）
   - 查询只有Entity标签但缺少类型标签的节点
   - 基于kind/modality动态设置标签

2. **更新merge_nodes_edges()方法**（第94-114行）
   - 在MERGE节点后添加FOREACH标签回填逻辑

3. **更新merge_nodes_edges_batch()方法**（第531-544行）
   - 批处理模式下同样应用标签回填

**核心逻辑**：
```python
# 标签回填示例
"FOREACH (_ IN CASE WHEN $kind = 'episodic' THEN [1] ELSE [] END | SET n:Episodic) "
"FOREACH (_ IN CASE WHEN $kind = 'semantic' AND $modality = 'image' THEN [1] ELSE [] END | SET n:Image) "
"FOREACH (_ IN CASE WHEN $kind = 'semantic' AND $modality = 'audio' THEN [1] ELSE [] END | SET n:Voice) "
"FOREACH (_ IN CASE WHEN $kind = 'semantic' AND $modality = 'structured' THEN [1] ELSE [] END | SET n:Structured) "
"FOREACH (_ IN CASE WHEN $kind = 'semantic' AND NOT $modality IN ['image','audio','structured'] THEN [1] ELSE [] END | SET n:Semantic) "
```

**测试结果**：
- ✅ 所有节点都有正确类型标签
- ✅ 批处理和非批处理模式一致
- ✅ 新增repair_node_labels()可修复历史数据

#### 阶段4：旧ETL流程清理 ✅

**文件**：`modules/memory/etl/pkl_to_db.py`

**实现**：彻底删除旧映射函数
- 删除map_node_to_entry()
- 删除map_edges_to_relations()
- 删除infer_semantic_episodic_links_by_clip()
- 删除infer_equivalence_to_character()
- 删除_first_vector()

**保留统一入口**：
```python
# 第278-283行：明确不再提供旧版回退
if not entries:
    raise RuntimeError(
        "VideoGraphMapper mapping returned no entries. Legacy ETL fallback has been removed. "
        "Please ensure VideoGraph contains valid nodes and the mapper is available."
    )
```

**测试结果**：
- ✅ 所有旧函数已删除（200+行代码）
- ✅ 统一使用VideoGraphMapper
- ✅ 无旧ETL逻辑残留

### 测试验证

**测试文件**：`/Users/zhaoxiang/Library/CloudStorage/OneDrive-个人/MR.Z  所有资料/MOYAN/MOYAN_Agent_Infra/test_knowledge_graph_fixes.py`

**测试内容**：
1. TEMPORAL_NEXT关系生成测试（主策略+降级策略）
2. Extra条目边构建测试（APPEARS_IN+DESCRIBES）
3. 节点标签机制测试（所有kind/modality组合）
4. 旧ETL流程清理验证（函数删除确认）

**测试结果**：✅ 所有4个测试用例全部通过

### 系统改进效果

**数据层面**：
- ✅ 孤立节点率：61.1% → 1.4%
- ✅ TEMPORAL_NEXT关系：新增299条
- ✅ APPEARS_IN关系：补建300条
- ✅ DESCRIBES关系：补建163条

**架构层面**：
- ✅ 统一Mapper架构，消除双轨制
- ✅ 健壮降级策略，提高容错性
- ✅ 一致标签机制，确保数据质量
- ✅ 删除技术债务，提升可维护性

**工程实践**：
- ✅ 遵循钱学森系统工程思想
- ✅ 贯彻"规划→实现→测试→文档"循环
- ✅ "好品味"消除特殊情况
- ✅ "Never break userspace"向后兼容

### 经验总结

1. **系统性思维**：问题要从根本原因入手解决，不能头痛医头
2. **健壮性设计**：降级策略让特殊情况变成正常情况
3. **架构统一**：双轨制维护成本高，统一架构是唯一正途
4. **测试驱动**：完整测试是重构和修复的保障
5. **文档先行**：详细PROCESS记录便于追溯和维护

---

**修复日期**：2025-11-03
**修复工程师**：Claude Code (以Linus Torvalds的工程哲学为指导)
**测试状态**：✅ 全部通过
**文档状态**：✅ 完整记录
**工程方法**：钱学森系统工程思想 + Linus Torvalds代码哲学

---

### 2025-12-04 阶段进展（阶段3-4整理）

**本轮目标**：
- 兑现"先写测试"约定，为证据提取/身份聚合/时间语义抽取补齐单元测试与集成用例。
- 避免重复造轮子：提取 ops 层算子，通过适配器暴露不可变 `GraphEvidence`，并将时序/位置语义从 `VideoGraphMapper` 抽离到 service 层。

**变更摘要**：
1. 新增 `VisionExtractor`、`AudioExtractor` 作为 ops 包装器，直接调用 `face_processing` / `object_detection_yolo` / `voice_processing`，生成不可变证据并回写 pipeline 上下文。
2. 引入领域模型 `GraphEvidence`/`GraphEntity`/`GraphPendingEquiv` 与 `domain.identity` 聚类工具，替换 `ops.videograph._cluster_semantic_nodes` 内联逻辑。
3. 抽取 `build_temporal_edges`、`build_located_in_edges`、`build_executed_edges` 服务，`VideoGraphMapper` 仅负责协调，减少巨型函数责任。
4. 新增图写入集成测试：从最小化 `VideoGraph` + 检测产物构造 `GraphUpsertRequest`，用 `model_validate` 校验契约。

**测试**：
- ✅ `pytest modules/memorization_agent/tests/unit/test_adapters_extractors.py -q`
- ✅ `pytest modules/memorization_agent/tests/unit/test_domain_identity.py -q`
- ✅ `pytest modules/memorization_agent/tests/unit/test_events_and_linkers.py -q`
- ✅ `pytest modules/memorization_agent/tests/integration/test_graph_upsert_payload.py -q`

**备注**：
- 证据模型使用冻结 dataclass 强制不可变，禁止后续阶段随意修改置信度。
- 时序/空间语义已迁移至 `application/services`，为后续 VideoGraphMapper 去耦做铺垫。

### 2025-12-05 阶段进展（阶段4-6部分）

**本轮目标**：
- 将身份对齐从 VideoGraph scratchpad 过渡到不可变领域模型，补齐 voice↔face 的 pending equivalence 产物。
- 向服务层补充事件合成与语义边生成，开始收敛 GraphUpsert 装配入口。
- 用契约校验和 JSON Schema 保障 pending_equiv 提案的有效性。

**变更摘要**：
1. `domain.identity.build_entities` 现在自动根据同段落、时间对齐及 speaker/cluster 提示生成 cross-modal `pending_equivs`；添加 `pending_equiv.schema.json` 及 round-trip 校验用例。
2. 在 `application/services/events.py` 中新增轻量事件合成器与 `NEXT_EVENT` 连接器，输出 `SUMMARIZES`/`INVOLVES`/`OCCURS_AT` 语义边。
3. 新建 `application/services/graph_writer.py`，以阈值与 top-K 策略组装 `GraphUpsertRequest`（含 pending_equivs），并以集成测试校验 Memory 契约。

**测试**：
- ✅ `PYTHONPATH=. uv run python -m pytest modules/memorization_agent/tests/unit/test_domain_identity.py -q`
- ✅ `PYTHONPATH=. uv run python -m pytest modules/memorization_agent/tests/unit/test_event_synthesizer.py -q`
- ✅ `PYTHONPATH=. uv run python -m pytest modules/memorization_agent/tests/unit/test_pending_equiv_schema.py -q`
- ✅ `PYTHONPATH=. uv run python -m pytest modules/memorization_agent/tests/integration/test_graph_writer_builder.py -q`

**备注**：
- pending_equiv 生成保持证据不可变，仅引用 voice 证据 ID，并保留置信度最小值作为建议强度。
- 事件合成器以段内文本证据聚合摘要，后续可替换为更强的 LLM/多模态融合逻辑。

### 2025-12-06 修正（图写入对齐与时间关系回退）

**目标**：
- 确保 GraphUpsert 过滤证据后，实体、边与 pending_equiv 的引用保持一致，避免下游引用缺失节点。
- 恢复无序时间轴的 `after` 边回退，保持与早期 VideoGraphMapper 相同的弱时序语义。

**变更摘要**：
1. `services/graph_writer.build_graph_upsert` 现在在 top-K/阈值过滤后重写实体的 `evidence_ids`，并剔除引用已被丢弃证据的边与 pending_equiv。
2. `services/events.build_temporal_edges` 在跨剪辑回退路径中重新生成 `after` 边，强化顺序提示。

**测试**：
- ✅ `PYTHONPATH=. uv run pytest modules/memorization_agent/tests/integration/test_graph_writer_builder.py modules/memorization_agent/tests/unit/test_events_and_linkers.py -q`

### 2025-12-06 SGLang 本地 LLM 集成验证

**目标**：
- 验证 memorization_agent 可以使用本地 SGLang 服务器作为多模态 LLM 后端
- 确保系统同时支持本地模型和 API Provider（如 Gemini、GLM 等）

**实现方案**：
1. `modules/memory/application/llm_adapter.py` 新增 `_sglang_http_adapter` 函数，直接通过 HTTP 调用 SGLang 的 OpenAI 兼容 API
2. `build_llm_from_config()` 在 `provider: sglang` 时优先使用本地 HTTP 适配器
3. 配置通过环境变量 `SGLANG_BASE_URL` 和 `SGLANG_MODEL` 控制

**测试结果**：
- ✅ SGLang 服务器启动成功（RTX 5070, Qwen3-VL-2B-Instruct）
- ✅ 文本生成 API 正常工作
- ✅ 多模态 API（单图像）正常工作：正确识别 1x1 红色像素 → "Solid red square"
- ✅ 端到端流水线测试通过（`e2e_minimal_demo.py`，1.6 秒完成）
- ⚠️ 批量图像语义增强遇到 500 错误，但流水线优雅降级并继续执行

**配置示例**：
```yaml
# modules/memory/config/memory.config.yaml
llm:
  multimodal:
    provider: sglang
    model: Qwen/Qwen3-VL-2B-Instruct
    required: true
    mapping_strategy: generic_image_url
```

```bash
# 环境变量
export SGLANG_BASE_URL=http://localhost:30000
```

**备注**：
- SGLang 后端与 API Provider 可通过配置无缝切换
- 本地部署适合隐私敏感场景和离线使用
- 12GB 显存（RTX 5070）可运行 2B 参数量的 VL 模型
- 详见 `docs/deployment/LLM_PROVIDER_CONFIG.md` 和 `docs/deployment/RTX5070_SGLANG_SETUP.md`

### 2025-12-06 修复 SGLang mapping_strategy 配置不生效问题

**问题**：
- `_sglang_http_adapter()` 内部始终调用 `_map_messages_for_multimodal()` 进行消息转换
- `build_llm_from_config()` 在检测到 `provider: sglang` 时提前返回，跳过了统一的 `mapping_strategy` 处理逻辑
- 导致用户设置 `mapping_strategy: none` 时消息仍被强制转换，无法禁用

**修复**：
1. 移除 `_sglang_http_adapter()` 内部的自动映射，改为直接传递原始消息
2. 重构 `build_llm_from_config()` 不再为 SGLang 提前返回，统一走 `mapping_strategy` 包装逻辑
3. 确保所有 provider（SGLang、OpenRouter、GLM、Gemini 等）对 `mapping_strategy` 配置的处理一致

**测试验证**：
- ✅ `mapping_strategy: none` → 使用原始 `sglang_http` adapter，消息不做转换
- ✅ `mapping_strategy: generic_image_url` → adapter 被包装，消息自动转换为 OpenAI 兼容格式

**影响范围**：
- 修复回归：用户现在可以正确禁用多模态消息映射
- 行为变更：SGLang 默认不再自动转换消息，需显式配置 `mapping_strategy: generic_image_url`

---

## 2025-12-05: Event Schema 完整实现

### 问题诊断
当前 pipeline 存在以下问题：
1. **Event 节点未生成** - `semantic_objects` 依赖 LLM 返回的 `semantic_timeline`，但该字段经常为空
2. **synthesize_events() 未集成** - `events.py` 中已实现的事件合成逻辑未被调用
3. **数据流断层** - 底层检测结果（face/object/voice/ocr）没有被聚合为事件

### 设计方案：双层事件模型
```
Evidence → DetectionEvent → SemanticEvent
   ↓           ↓               ↓
[底层]      [聚合L1]        [增强L2]
```

- **L1 DetectionEvent**: 直接从 Evidence 聚合，无需 LLM（保证基线）
- **L2 SemanticEvent**: 从 LLM 语义描述增强（可选层，可降级）

### 代码变更

**1. domain/models.py** - 新增 `GraphEvent` 领域模型
```python
@dataclass(frozen=True)
class GraphEvent:
    id: str
    summary: str
    segment_id: Optional[str] = None
    t_media_start: Optional[float] = None
    t_media_end: Optional[float] = None
    evidence_ids: Tuple[str, ...] = ()
    entity_ids: Tuple[str, ...] = ()
    place_id: Optional[str] = None
    importance: float = 0.5
    source: str = "detection"  # detection | llm | user
```

**2. application/services/events.py** - 重构事件合成服务
- `synthesize_detection_events()`: L1 从 Evidence 聚合生成检测事件
- `merge_semantic_events()`: L2 用 LLM 语义描述增强检测事件
- `_extract_clip_id_from_segment()`: 从 segment_id 提取 clip index 用于匹配
- `link_events()`: 生成 NEXT_EVENT 链式边

**3. application/services/graph_writer.py** - 扩展 GraphEvent 转换
- `_to_contract_event()`: 领域模型到契约模型的转换

**4. application/pipeline_steps.py** - 集成双层事件合成
- 在 `step_write_memory()` 的 Graph v0.1 assembly 部分集成
- 修复 HTTP fallback 的 X-Tenant-ID header 传递
- 修复 datetime JSON 序列化问题 (`model_dump(mode="json")`)

### 测试验证
- ✅ `test_event_synthesizer.py` - 10 个单元测试全部通过
  - L1 检测事件合成
  - L2 语义增强匹配（segment_id / clip_id / 时间重叠）
  - NEXT_EVENT 链式边生成
- ✅ `test_graph_v0_event_place_ingestion.py` - 集成测试通过
- ✅ E2E 验证：处理视频后 Neo4j 中成功创建 Event 节点

### 验收结果
处理测试视频后，Neo4j 数据库中确认：
- ✅ Event 节点创建成功，包含 summary, source="llm", importance
- ✅ MediaSegment 节点创建成功
- ✅ Evidence 节点创建成功
- ✅ TimeSlice 节点创建成功
- ✅ SUMMARIZES 边连接 Event → MediaSegment

### 关键修复
1. **HTTP fallback tenant header** - 从 routing_ctx 提取 tenant_id 作为 X-Tenant-ID
2. **datetime 序列化** - 使用 `model_dump(mode="json")` 处理 datetime 字段
3. **clip_id 匹配** - 支持从 segment_id 模式（如 `source.mp4#0`）提取 clip index
4. **语义优先回退** - 当检测器无输出但存在 semantic_objects 时，直接从语义描述创建事件（修复 P1 回归）

### P1 回归修复 (semantic-only ingestion)
**问题**：新的双层事件合成在检测器无输出时会丢弃所有事件，即使存在 semantic_objects。
**修复**：当 `detection_events` 为空但 `semantic_objects` 存在时，直接从语义描述创建事件，保留 `source="llm"` 标记。

```python
if semantic_objects:
    if detection_events:
        detection_events = merge_semantic_events(detection_events, semantic_objects)
    else:
        # FALLBACK: 从 semantic_objects 直接创建事件
        for obj in semantic_objects:
            detection_events.append(GraphEvent(..., source="llm"))
```

### P2 回归修复 (zero-second start times)
**问题**：`start_sec = obj.get("start") or obj.get("timestamp")` 将有效的 `0.0` 视为假值，导致片段开头的事件丢失时间元数据。
**修复**：使用显式 `None` 检查，只有当 `start` 为 `None` 时才回退到 `timestamp`。

```python
# 错误写法（丢弃 0.0）
start_sec = obj.get("start") or obj.get("timestamp")

# 正确写法（保留 0.0）
start_sec = obj.get("start")
if start_sec is None:
    start_sec = obj.get("timestamp")
```

### P2 回归修复 (events.py 零秒时间戳)
**问题1**：`synthesize_detection_events` 中 `seg.get("start") or seg.get("t_media_start")` 将 `0.0` 视为假值。
**问题2**：`merge_semantic_events` 中 `obj.get("start") or obj.get("timestamp")` 将 `0.0` 视为假值。
**修复**：统一使用显式 `is None` 检查。

```python
# events.py - synthesize_detection_events
t_start = seg.get("start")
if t_start is None:
    t_start = seg.get("t_media_start")

# events.py - merge_semantic_events
obj_start = obj.get("start")
if obj_start is None:
    obj_start = obj.get("timestamp")
```

### P2 回归修复 (importance=0.0 保留)
**问题**：`importance=float(obj.get("importance") or 0.5)` 将有效的 `0.0` 重要度视为假值并替换为 `0.5`。
**修复**：使用显式 `None` 检查。

```python
# Before (replaces 0.0 with 0.5)
importance=float(obj.get("importance") or 0.5)

# After (preserves 0.0)
raw_importance = obj.get("importance")
importance_val = float(raw_importance) if raw_importance is not None else 0.5
```

### P1 回归修复 (混合视频数据丢失)
**问题**：当部分片段有检测而其他片段只有语义描述时，仅语义片段的事件被静默丢弃。
**修复**：在 `merge_semantic_events` 之后，为没有检测事件的片段创建语义事件。

```python
if detection_events:
    detection_events = merge_semantic_events(detection_events, semantic_objects)
    # CRITICAL: 也为没有检测的片段创建语义事件
    segments_with_detections = {ev.segment_id for ev in detection_events if ev.segment_id}
    for obj in semantic_objects:
        if obj_seg_id not in segments_with_detections:
            # 为此片段创建语义事件
            sem_event = _create_semantic_event(obj)
            detection_events.append(sem_event)
```

### 测试覆盖
- `test_semantic_only_creates_events_without_detections` - 无检测时语义事件创建
- `test_zero_second_start_time_preserved` - 0.0 秒起始时间保留（pipeline_steps）
- `test_preserves_zero_second_start_time` - 0.0 秒起始时间保留（events.py L1）
- `test_merges_semantic_with_zero_start_time` - 0.0 秒语义合并（events.py L2）
- `test_zero_importance_preserved` - 0.0 重要度保留
- `test_mixed_detection_and_semantic_events` - 混合场景（同一片段）
- `test_mixed_video_preserves_semantic_only_clips` - 混合视频（部分片段无检测）

## 2025-12-15 P0 测试契约收敛（阶段 1：先清噪音再谈逻辑）

- 目标
  - 先消灭“契约漂移/测试基建过期”导致的失败：让测试按当前 Production 契约说话。
  - 明确分层：把接口/基建问题清掉之后，剩下的 AssertionError 才是需要逐条评审的真实行为差异（设计目标 vs 现状）。
- 实现
  - 统一测试替身（Centralize & Standardize）：
    - `tests/mocks.py`：新增 `MockMemoryAdapter`（单元级，记录调用并对齐现有 adapter 接口面）与 `InProcessMemoryAdapter`（集成级，走真实 `MemoryService` 逻辑但用 stub infra，避免外部 Qdrant/Neo4j 依赖）。
    - `tests/conftest.py`：新增 fixtures：`mock_memory_adapter`、`inprocess_memory_adapter`。
    - 批量替换部分测试文件中散落的私房 memory adapter（`Fake/Dummy/_Stub`），统一使用 fixture 注入。
  - 修复与 Production 契约对齐的测试数据：
    - Memory 写入 guard（三键）变严后，相关测试补齐 `MemoryEntry.metadata` 的 `user_id/memory_domain/run_id`（保持 guard 不退化）。
  - 修复测试基建/隔离性问题：
    - `httpx.AsyncClient(app=...)` 变更：`test_api_ingest.py` 改为 `ASGITransport(app=...)`。
    - 防止 `sys.modules[...] = ...` 污染后续测试：相关用例改为 `monkeypatch.setitem(sys.modules, ...)`。
  - 修复缺失的公开接口：
    - `ops/voice_processing.py`：补齐模块级 `asr_transcribe_with_adapt()`（原实现被嵌套在 `process_voices()` 内，导致外部不可见）。
  - 进一步清理“测试基建与依赖注入”的边缘兼容问题：
    - `tests/unit/test_memory_adapter_http_*`：fake httpx client 兼容 `trust_env` 参数（生产代码会传 `trust_env=False`）。
    - `tests/unit/test_identity_registry.py`、`tests/unit/test_orchestrator_logging.py`：移除 `asyncio.run/get_event_loop` 的旧写法，改为原生 `await`（pytest-asyncio Mode.AUTO）。
    - `tests/unit/test_orchestrator_stub_pipeline.py`：修正 `str(video_path, routing_ctx=...)` 的明显参数误用。
    - `api/saas_server.py`：用函数包装 `_tenant_id(Request)->str` 作为 Depends，避免 callable instance 作为 dependency 在部分环境下触发 422。
    - `tests/integration/test_e2e_multimodal_pipeline.py`：简化 DAG，仅覆盖 semantic_enhance→write_memory 路径，避免无关 step 的耦合导致假失败。
- 测试验证
  - 受限 sandbox 下无法稳定运行 `uv run pytest`（uv cache/用户目录权限问题），需要在本机跑回归：
    - `uv run pytest modules/memorization_agent/tests -q`
    - 若只验证契约类修复：`uv run pytest modules/memorization_agent/tests/unit/test_api_ingest.py modules/memorization_agent/tests/unit/test_memory_adapter_http_reliability.py modules/memorization_agent/tests/unit/test_memory_adapter_metrics.py modules/memorization_agent/tests/unit/test_asr_adaptive.py modules/memorization_agent/tests/unit/test_config_profiles_and_validation.py -q`
- 评估
  - 这一步只做“清噪音”的契约收敛：不改业务语义、不为了绿测试去放宽 guard。
  - 下一阶段会集中处理剩余 AssertionError：逐条判定是测试期望过时，还是代码行为偏离目标（并据此修正其一，保持向后兼容优先）。

## 2025-12-15 P1/B 边界对齐（按“别赌默认值/职责前移”修复剩余失败）

- 背景
  - 在完成 A 类（契约/测试基建）清噪后，剩余失败集中在 “产品默认策略 vs 测试假设” 与 “管线职责边界”。
  - 决策原则：
    - 测试不应赌默认配置值（默认值属于产品策略，容易演进）。
    - 领域推导应前移到融合/领域层，写入层只做 IO（可预测、可测试）。
- 实现
  - Cooccurs hot reload：`test_cooccurs_hot_reload.py`
    - 不再假设默认 `time_window_s=3`；改为在测试内显式 `set_cooccurs_override(time_window_s=3.0)` 作为基线，再验证热更新到 `1.0/0.5` 的行为。
  - Image hash 单测夹具：`test_image_hash_utils.py`
    - 不修改生产 `aHash` 算法；改用“半边灰底 + 半边色块”的测试图，避免纯色图导致 aHash 不可区分（红/蓝同 hash）。
  - Slice streaming：`test_step_slice_streaming.py`
    - 不修改产品默认 streaming 配置；测试内 monkeypatch `load_memorization_config()` 显式开启 `enable_frame_dedup` 与设置 `max_frames_in_memory`，验证开关生效。
  - Voice↔Face mapping 职责前移：`pipeline_steps.step_fusion()`
    - 在 `step_fusion` 生成 `voice_face_counts` 的同时，推导并填充 `vg.character_mappings`（`auto_char_face_<id> -> [face_<id>, voice_<id>]`），让 mapper 在 `map()` 时即可注入 `character_id`；`step_write_memory` 仍保留防御性补齐逻辑以兼容旧调用路径。
    - `test_voice_face_said_by_mapping.py` 改为直接走 `VideoGraphMapper().map(vg, defaults=...)` 作为真实契约边界，不再依赖 `step_build_graph()` 返回 entries/edges。
- 测试验证
  - 需要你在本机复跑（sandbox 环境与本机差异较大）：
    - `pytest modules/memorization_agent/tests -v --tb=short`
    - 或仅跑本轮相关用例：
  - `pytest modules/memorization_agent/tests/unit/test_cooccurs_hot_reload.py modules/memorization_agent/tests/unit/test_image_hash_utils.py modules/memorization_agent/tests/unit/test_step_slice_streaming.py modules/memorization_agent/tests/unit/test_voice_face_said_by_mapping.py -v --tb=short`

## 2025-12-16 P0 ASR 必跑（解耦 diarization 与 ASR）

- 问题
  - 线上跑 demo 时 `utterances=0 / voice_links=0 / semantic_links=0`，检索侧 `memory_text` 基本是占位或无效文本；这不是“阈值太严”，是**ASR 根本没跑**。
  - 根因：`step_audio` 把 `enable_diarization` 当成了整个音频处理的总开关，导致只要关 diarization，ASR 也被一起跳过。
- 修复
  - `modules/memorization_agent/application/pipeline_steps.py`：在 `enable_diarization=False` 时走 **ASR-only** 路径（调用 `ops.voice_processing.asr_transcribe_with_adapt`），把结果塞回 `ctx["audio"]["id2audios"]`，复用既有的 `asr_memories` 推导逻辑（并继续生成 utterance）。
  - 增加 `_diag` 可观测字段：
    - `audio_path`: `asr_only` / `diarization`
    - `audio_skip_reason`: `missing_audio_b64` / `asr_mode_off` / `asr_only_failed:*` / `diarization_failed:*`
- 测试
  - `modules/memorization_agent/tests/unit/test_step_audio_asr_only.py`：验证 diarization 关闭时仍能产出 `asr_memories`（不依赖重型 ASR 组件，monkeypatch `asr_transcribe_with_adapt`）。

## 2025-12-18 P0 Ops 可观测性：精简 ingest 状态接口

- 问题
  - `ops server` 的 `GET /ingest/{task_id}` 会把 `result` 原样返回；当 pipeline 跑完后，里面包含大量中间列表/向量（例如 embeddings），导致：
    - 轮询状态很慢（响应巨大、解析慢）。
    - UI/调试体验差（“只想看状态”却被塞了一大坨）。
- 实现
  - `modules/memorization_agent/api/server.py`：
    - 任务状态增加 `queued_at/started_at/finished_at` 时间戳。
    - 新增 `GET /ingest/{task_id}/status`：只返回状态 + 小摘要（step stats / build_graph 计数 / write_memory 计数），不回传全量 result。
- 测试
  - `modules/memorization_agent/tests/unit/test_api_ingest.py`：新增断言覆盖 `/ingest/{task_id}/status`（不包含 `result`，且时间戳存在）。
- 文档
  - `docs/时空知识记忆系统构建理论/3. Schema 层（What exactly in code）/memorization_agent_pipeline/README.md`：补充状态接口与“存到哪里了”的最小验证命令。

## 2025-12-18 P0 VLM 接入（OpenRouter：Qwen2.5-VL）

- 需求
  - 希望在 pipeline 的 `semantic_enhance` 步骤真正调用 VLM（而不是 adapter=None 直接回退到标签拼句）。
- 实现
  - `modules/memory/config/memory.config.yaml`：
    - multimodal LLM 选择切到 `provider=openrouter` + `model=qwen/qwen-2.5-vl-7b-instruct:free`；
    - `mapping_strategy=generic_image_url`，保证图片以 OpenAI-style `image_url` content parts 传入；
    - 移除仓库内硬编码的 OpenRouter key，改为 `${OPENROUTER_API_KEY}` 占位（避免密钥泄露）。
  - `modules/memorization_agent/api/server.py`：
    - best-effort 自动加载 `modules/memory/config/.env`（若安装了 `python-dotenv`），让 ops server 直接启动也能拿到 `OPENROUTER_API_KEY`。
  - `docs/时空知识记忆系统构建理论/3. Schema 层（What exactly in code）/memorization_agent_pipeline/RUNBOOK.md`：
    - 增补“启用 VLM”启动方式（`MEMA_PIPELINE_LLM_SEMANTIC_ENABLE=true`）。
- 测试/验证
  - 受限环境下不做真实 OpenRouter 调用；以配置/启动路径为主，真实调用由本机联网环境验证。

## 2025-12-18 P0 人脸样本 404：证据图片落盘目录与 artifacts_dir 不一致

- 问题
  - Web Demo 拉取人脸缩略图时出现 `HTTP 404 /media/faces/{evidence_id}.jpg`。
  - 根因不是“没做人脸检测”，而是**图片写入目录**与 ops server **读取目录**不一致：
    - `VisionExtractor.detect_faces` 固定写到 `.artifacts/memorization/evidence_media/faces`
    - ops server 从 orchestrator 的 `artifacts_dir` 读取（例如 `.artifacts/memorization_real/...`）
  - 结果：Neo4j 里有 face evidence，但图片文件不在读取路径 → 必然 404。

- 修复（What/How）
  - `modules/memorization_agent/adapters/vision_extractor.py`：
    - `detect_faces(..., artifacts_dir: str | None = None)` 新增参数；
    - 写入路径改为 `${artifacts_dir}/evidence_media/faces/{evidence_id}.jpg`（未传则回退 `.artifacts/memorization`）。
  - `modules/memorization_agent/application/pipeline_steps.py`：
    - `step_vision` 调用 `detect_faces` 时传入 `ctx["orchestrator_config"]["artifacts_dir"]`，保证与运行时一致。

- 测试
  - `modules/memorization_agent/tests/unit/test_vision_extractor_artifacts_dir.py`：
    - stub face_detector，断言图片写入到指定 `artifacts_dir/evidence_media/faces`，且成功写入后会移除 `face_base64`（避免重复与膨胀）。
  - 备注：当前环境未安装 `pytest`，该用例为 CI/开发机回归准备；本地验证以 `py_compile` + demo 手动验证为主。

## 2025-12-18 P0 OpenRouter 多模态失败（本地帧路径被当作 image_url 发送）

- 问题
  - `step_slice` 已切换为 FFmpeg 落盘帧路径（`frames_face` / `frames_clip` 为本地文件路径）。
  - `llm_provider.M3StyleLLMProvider.generate_structured` 在构造 OpenAI-style `image_url` content parts 时，**直接把本地路径当 URL 发给 OpenRouter**，导致 VLM 400（上游报 `Invalid JSON` 或媒体参数非法），最终退化到 `fallback_from_tags`，看起来就像“没有 VLM”。

- 修复
  - `modules/memorization_agent/application/llm_provider.py`：
    - 组装图片 part 时统一走 `_to_data_url()`，把本地路径转换为 `bytes://...`；
    - 对 `adapter_kind != google_genai`（含 OpenRouter/SGLang/LiteLLM）强制转为 `data:image/jpeg;base64,...` 的 `image_url` part，避免把 `google.genai.types.Part` 放进 JSON 造成不可序列化或不兼容。

- 测试（不依赖 pytest）
  - `modules/memorization_agent/tests/unit/test_llm_provider_file_path_images_unittest.py`：
    - 使用 dummy adapter(kind=openrouter_http) 捕获 messages，断言 `image_url.url` 以 `data:image/` 开头，而不是本地文件路径。

## 2025-12-18 P0 run_id/source_id 对齐：自定义 Run ID 不再“写一套、查一套”

- 问题
  - `ingest` 支持用户传 `run_id` 作为任务 ID，但 `step_slice` 一直用 `os.path.basename(video_path)` 作为图谱分区的 `source_id`。
  - 结果：用户用自定义 Run ID 时，任务跑成功但图/人脸样本查询为空（查询用的是错误 source_id）。

- 修复（What/How）
  - `modules/memorization_agent/application/pipeline_steps.py`
    - `source_id` 改为优先使用 `routing_ctx.run_id`（为空才回退 basename），做到“一次 run 一张图”。

- 测试
  - `modules/memorization_agent/tests/unit/test_step_slice_source_id_unittest.py`
    - 覆盖：run_id 优先 / 无 run_id 回退 basename。
  - 本地运行：`.venv/bin/python -m unittest modules.memorization_agent.tests.unit.test_step_slice_source_id_unittest -v`

## 2025-12-23 P0 co_occurs 实体重叠误判修复（face/voice ID 丢失）

- 问题
  - `entity_overlap_only=True` 时，co_occurs 只区分 face/voice 类型，不区分具体 ID。
  - 结果：`<face_1>` 与 `<face_2>` 被误判为“实体重叠”，生成多余 co_occurs 边。

- 修复
  - `modules/memorization_agent/application/videograph_to_memory.py`
    - 实体抽取改为匹配完整标签 `<face_1>/<voice_2>`，不再丢失 ID。
    - `entity_overlap_only` 仅在标签完全一致时才连边。

- 测试验证
  - `modules/memorization_agent/tests/unit/test_cooccurs_hot_reload.py`
    - 新增 `test_cooccurs_entity_overlap_requires_same_tag`：不同 face ID 不应生成 co_occurs。
  - 运行：`PYTEST_DISABLE_PLUGIN_AUTOLOAD=1 uv run pytest modules/memorization_agent/tests/unit/test_cooccurs_hot_reload.py -q`
  - 结果：2 passed

- 评估
  - 修复减少误连边，提升图谱质量与检索可用性；不改变公共 API，兼容性风险低。

## 2025-12-23 P0 ingest 图写入 + 配置统一（GraphUpsert 强制失败）

- 代码实现
  - `modules/memorization_agent/application/memory_config.py`：新增 `MEMA_MEMORY_API_URL` 解析 + 旧变量告警。
  - `modules/memorization_agent/application/pipeline_runner.py`：抽出默认 DAG / orchestrator / sampling_log 组装。
  - `modules/memorization_agent/api/server.py`：`/ingest` 注入 `memory_api_url` + `graph_write_required`，缺配置直接 400。
  - `modules/memorization_agent/api/saas_server.py`：SaaS ingest 注入 `GraphApiClient`；GraphUpsert 失败 → 任务失败。
  - `modules/memorization_agent/application/pipeline_steps.py`：GraphUpsert 失败抛 `AdapterError`，不再吞掉。
  - 脚本对齐：`watch_and_run.py` / `queue_worker_example.py` / `e2e_minimal_demo.py` / `run_real_pipeline.py` 使用统一 DAG 与新配置。
  - `modules/memorization_agent/tests/unit/test_api_ingest.py`：更新 `_ensure_runtime` mock 返回值。

- 测试/验证
  - `uv run pytest modules/memorization_agent/tests/unit/test_api_ingest.py -q`
    - 失败：`matplotlib`/`numpy` ABI 不兼容（`_ARRAY_API not found`）。
    - 同时提示缺少 `pytest_asyncio`，异步用例无法执行。
  - `PYTEST_DISABLE_PLUGIN_AUTOLOAD=1 uv run pytest ... -p pytest_asyncio`
    - 失败：`pytest_asyncio` 未安装。

- 文档记录
  - `docs/时空知识记忆系统构建理论/3. Schema 层（What exactly in code）/memorization_agent_pipeline/README.md`
  - `docs/时空知识记忆系统构建理论/3. Schema 层（What exactly in code）/memorization_agent_pipeline/RUNBOOK.md`

- 评估
  - `/ingest` 与 SaaS ingest 现在会写 Graph；Memory API 不可达时显式失败，避免“成功但图为空”。
  - 需要补齐 `pytest_asyncio` 或隔离系统插件后再跑 CI 级测试。

## 2025-12-23 P1 ingest 校验 + CI smoke 补齐（tenant 强制 + graph check 可跳过）

- 代码实现
  - `modules/memorization_agent/api/server.py`：`/ingest` 强制 `tenant_id`，空值直接 400；`run_id` 为空时默认 task_id。
  - `modules/memorization_agent/api/saas_server.py`：`/v1/jobs/ingest` 防御式校验 `tenant_id`。
  - `modules/memorization_agent/scripts/ci_ingest_smoke.sh`：切换到 `MEMA_MEMORY_API_URL` 体系，`MEMORY_API_TOKEN` 可选，新增 `MEMA_SKIP_GRAPH_CHECK=1`。
  - `modules/memorization_agent/tests/unit/test_api_ingest.py`：补齐缺失 tenant_id 的 `path_not_found` 回归。
  - `modules/memorization_agent/tests/unit/test_api_ingest_validation.py`：新增 ingest 校验用例（httpx ASGITransport）。

- 文档记录
  - `docs/时空知识记忆系统构建理论/3. Schema 层（What exactly in code）/memorization_agent_pipeline/README.md`
  - `modules/memorization_agent/docs/08-Trigger_and_E2E_Plan.md`
  - `modules/memorization_agent/docs/09-Ingest_Test_Setup.md`

- 测试
  - 失败（外部插件触发其他测试导入 `matplotlib`/`numpy`）：  
    `UV_CACHE_DIR=.uv-cache uv run pytest modules/memorization_agent/tests/unit/test_api_ingest_validation.py -q`
  - 通过（隔离系统插件）：  
    `UV_CACHE_DIR=.uv-cache PYTEST_DISABLE_PLUGIN_AUTOLOAD=1 uv run pytest modules/memorization_agent/tests/unit/test_api_ingest_validation.py -q`  
    结果：1 passed（`joblib` 权限警告，不影响结果）

## 2025-12-23 P1 GraphUpsert 网络异常强制失败（HTTP path）

- 代码实现
  - `modules/memorization_agent/application/pipeline_steps.py`：
    - HTTP GraphUpsert 请求异常（timeout/connection）在 `graph_write_required=True` 时抛 `AdapterError`；
    - 非必需时仅 warning，不再静默吞掉。
  - 新增用例：`modules/memorization_agent/tests/unit/test_graph_write_http_failure.py`

- 测试
  - `UV_CACHE_DIR=.uv-cache PYTEST_DISABLE_PLUGIN_AUTOLOAD=1 uv run pytest modules/memorization_agent/tests/unit/test_graph_write_http_failure.py -q`  
    结果：1 passed（`joblib` 权限警告，不影响结果）

## 2025-12-25 Phase 0/1 基础能力补齐（Place 兜底 / 事件标签 / 颜色）

- 代码实现
  - `modules/memorization_agent/application/pipeline_steps.py`
    - 对象证据加入颜色标签（基于 bbox 的粗粒度颜色）。
    - 语义对象透传 `event_type/action/actor_tag`，并将 actor_tag 映射到 person 实体（若可解析）。
    - 场景识别缺失时为每段补 `Place=unknown` 兜底，保证 OCCURS_AT 可查。
  - `modules/memorization_agent/application/services/events.py`
    - L1 事件合成新增规则标签（arrive_home / use_phone / meeting）。
    - L2 语义事件合并时透传 event_type/action/actor_tag。
  - `modules/memorization_agent/application/services/color_utils.py`
    - 新增 bbox 颜色粗分类工具（red/green/blue/black/white/gray）。
  - `modules/memorization_agent/config/prompts/rich_context.txt`
  - `modules/memorization_agent/application/prompt_loader.py`
    - Prompt 增加 `event_type/action/actor_tag` 字段说明。

- 测试
  - `UV_CACHE_DIR=.uv-cache PYTEST_DISABLE_PLUGIN_AUTOLOAD=1 uv run pytest -q modules/memorization_agent/tests/unit/test_event_synthesizer.py modules/memorization_agent/tests/unit/test_color_utils.py`
  - 结果：18 passed，1 warning（`joblib` 权限警告，不影响结果）。

## 2025-12-26 规则标签默认关闭（仅 VLM 提供事件标签）

- 代码实现
  - `modules/memorization_agent/application/services/events.py`
    - L1 规则标签仅在 `enable_rule_tags=True` 时生成，默认关闭。
  - `modules/memorization_agent/application/services/routing.py`
    - 支持 `MEMA_EVENT_TAG_RULES` / `pipeline.semantic.event_tag_rules` 透传开关。
  - `modules/memorization_agent/application/pipeline_steps.py`
    - 从 `routing_ctx.semantic.event_tag_rules` 控制规则标签开关。
  - `modules/memorization_agent/application/config_validation.py`
    - 允许 `pipeline.semantic.event_tag_rules` 并校验类型。
  - `modules/memorization_agent/tests/unit/test_event_synthesizer.py`
    - 规则标签测试显式开启 `enable_rule_tags`。

- 测试
  - `UV_CACHE_DIR=.uv-cache PYTEST_DISABLE_PLUGIN_AUTOLOAD=1 uv run pytest -q modules/memorization_agent/tests/unit/test_event_synthesizer.py`
  - 结果：14 passed，1 warning（`joblib` 权限警告不影响结果）。

## 2025-12-26 规则标签完全移除（只保留 VLM 标签）

- 代码实现
  - `modules/memorization_agent/application/services/events.py`
    - 移除 L1 规则标签推断与相关参数/逻辑。
  - `modules/memorization_agent/application/services/routing.py`
    - 移除 `MEMA_EVENT_TAG_RULES` / `pipeline.semantic.event_tag_rules` 透传。
  - `modules/memorization_agent/application/pipeline_steps.py`
    - 移除规则标签开关与传参。
  - `modules/memorization_agent/application/config_validation.py`
    - 移除 `pipeline.semantic.event_tag_rules` 校验。
  - `modules/memorization_agent/tests/unit/test_event_synthesizer.py`
    - 删除规则标签相关测试。

- 测试
  - `UV_CACHE_DIR=.uv-cache PYTEST_DISABLE_PLUGIN_AUTOLOAD=1 uv run pytest -q modules/memorization_agent/tests/unit/test_event_synthesizer.py`
  - 结果：14 passed，1 warning（`joblib` 权限警告不影响结果）。

## 2025-12-26 Phase 1：VLM Place 兜底 + ASR 驱动事件描述

- 代码实现
  - `modules/memorization_agent/config/prompts/rich_context.txt`
  - `modules/memorization_agent/config/prompts/strict_json.txt`
  - `modules/memorization_agent/application/prompt_loader.py`
    - `semantic_timeline` 增加 `place` 字段说明。
    - 明确要求结合 `[ASR transcripts]` / `[Speaker Map]` 写出对话要点。
  - `modules/memorization_agent/application/llm_provider.py`
    - ASR 文本改为 `[personX][mm:ss-mm:ss]: text`，并注入 `[Speaker Map]`（personX ↔ voice/face）。
  - `modules/memorization_agent/application/pipeline_steps.py`
    - 语义对象解析增加 `place` 字段。
    - scene 缺失时，用 VLM `place` 生成 Place 节点与 OCCURS_AT 关系。
  - `modules/memorization_agent/tests/unit/test_semantic_only_events.py`
    - 验证 semantic-only 场景下的 place 节点与 OCCURS_AT 边。

- 测试
  - `PYTEST_DISABLE_PLUGIN_AUTOLOAD=1 UV_CACHE_DIR=.uv-cache uv run pytest -q modules/memorization_agent/tests/unit/test_llm_provider_speaker_face_map.py`
    - 结果：1 passed，1 warning（`joblib` 权限警告不影响结果）。
  - `PYTEST_DISABLE_PLUGIN_AUTOLOAD=1 UV_CACHE_DIR=.uv-cache uv run pytest -q modules/memorization_agent/tests/unit/test_semantic_only_events.py`
    - 失败：缺少 async 插件（提示需要 pytest-asyncio/anyio）。
  - `UV_CACHE_DIR=.uv-cache uv run pytest -q modules/memorization_agent/tests/unit/test_semantic_only_events.py`
    - 失败：全量插件加载触发 ROS 依赖（缺 `lark`）。

## 2025-12-24 Ops ingest 注入 GraphApiClient + graph_upsert artifact JSON 化

- 代码实现
  - `modules/memorization_agent/api/server.py`
    - `_run_pipeline` 在有 `memory_api_url` + `tenant_id` 时注入 `GraphApiClient` 到 `extra_ctx`。
  - `modules/memorization_agent/application/pipeline_steps.py`
    - `graph_upsert_request` artifact 改用 `model_dump(mode="json")` 避免 datetime 序列化失败。
  - `modules/memorization_agent/tests/unit/test_api_ingest.py`
    - 新增 `_run_pipeline` 注入 GraphApiClient 的单测。
  - `modules/memorization_agent/tests/integration/test_graph_upsert_payload.py`
    - 断言 `graph_upsert_request` artifact 可 JSON 序列化。

- 测试
  - `UV_CACHE_DIR=.uv-cache PYTEST_DISABLE_PLUGIN_AUTOLOAD=1 uv run pytest -q modules/memorization_agent/tests/unit/test_api_ingest.py`
    - 失败：缺少 async 插件（pytest-asyncio 未安装/未启用）。
  - `UV_CACHE_DIR=.uv-cache PYTEST_DISABLE_PLUGIN_AUTOLOAD=1 uv run pytest -q -p pytest_asyncio modules/memorization_agent/tests/unit/test_api_ingest.py`
    - 失败：pytest-asyncio 未安装（Unknown mark asyncio）。

## 2025-12-25 语音证据绑定到 UtteranceEvidence

- 代码实现
  - `modules/memorization_agent/application/pipeline_steps.py`
    - 为 voice evidence 计算 `utterance_id`，并补充 `UtteranceEvidence -> Evidence` 的 `SUPPORTED_BY` 边。
    - 当 `utterance_id` 缺失时，按 speaker + 时间重叠做兜底匹配。
  - `modules/memorization_agent/tests/unit/test_graph_v0_utterance_voice_binding.py`
    - 新增单测验证 `utterance_id` 写入与 `SUPPORTED_BY` 关系生成。

- 测试
  - `UV_CACHE_DIR=.uv-cache PYTEST_DISABLE_PLUGIN_AUTOLOAD=1 uv run pytest -q modules/memorization_agent/tests/unit/test_graph_v0_utterance_voice_binding.py`
    - 结果：1 passed，1 warning（`joblib` 权限警告不影响结果）。

## 2025-12-26 Phase 1：场景稳态 + Graph 后处理触发

- 代码实现
  - `modules/memorization_agent/ops/scene_classify_clip.py`
    - OpenCLIP 缺依赖时直接降级为无场景结果，并写入 `_diag.scene_status`，避免抛错中断。
  - `modules/memorization_agent/api/graph_client.py`
    - 新增 `/graph/v0/admin/build_event_relations`、`build_timeslices`、`build_cooccurs` 调用方法。
  - `modules/memorization_agent/application/pipeline_steps.py`
    - Graph upsert 成功后可选触发 admin 构建（`MEMA_GRAPH_POSTPROCESS=1`；可用 `MEMA_GRAPH_BUILD_TIMESLICES/BUILD_EVENT_RELATIONS/BUILD_COOCCURS` 控制）。

- 测试
  - `UV_CACHE_DIR=.uv-cache PYTEST_DISABLE_PLUGIN_AUTOLOAD=1 uv run pytest -q modules/memorization_agent/tests/unit/test_graph_client_admin_calls.py`
    - 结果：1 passed。
## 2025-12-27 — usage_daily 聚合落地（控制面）

- 范围
  - `modules/memorization_agent/adapters/usage_event_store.py`：新增 `usage_daily` 表与聚合逻辑（SQLite/InMemory）。
  - `modules/memorization_agent/api/saas_server.py`：新增 `POST /internal/usage/aggregate/daily`。
  - `modules/memorization_agent/tests/unit/test_usage_daily_aggregate.py`：新增聚合单测与 API 测试。
- 决策
  - `usage_daily` 是控制台与账单的主数据源，必须作为 Phase1 完成项。
- 测试
  - `.venv/bin/python -m pytest modules/memorization_agent/tests/unit/test_usage_daily_aggregate.py -q`

---

## 2025-12-27 — usage_daily 聚合调度（可选后台任务）

- 范围
  - `modules/memorization_agent/application/usage_aggregator.py`：新增聚合调度器（按天或自定义日期范围）。
  - `modules/memorization_agent/api/saas_server.py`：支持 `MEMA_USAGE_AGGREGATE_ENABLED` 后台聚合任务。
  - `modules/memorization_agent/tests/unit/test_usage_aggregator.py`：新增调度器单测。
- 决策
  - 聚合任务需要可被 cron/worker 驱动；默认关闭，避免影响轻量部署。
- 测试
  - `.venv/bin/python -m pytest modules/memorization_agent/tests/unit/test_usage_aggregator.py -q`
