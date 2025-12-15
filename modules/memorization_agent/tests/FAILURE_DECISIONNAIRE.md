# 测试失败/跳过：决策选择题（请你选 A/B/C）

本文件用于把“测试期望 vs 当前实现”的差异点说清楚，并把下一步变更变成可选择的决策题。

说明：
- 你本机当前失败：4 个（均为 B/AB：真实行为或配置/分层设计选择）。
- 你本机当前跳过：7 个（由 `pytest.skip/importorskip` 或环境变量开关触发，和“后端是否在跑”不必然等价）。

你只需要回复我每题选项，例如：

```text
Q1=B
Q2=C
Q3=B
Q4=A
```

---

## 失败用例（4）

### Q1：`test_cooccurs_hot_reload` —— co_occurs 默认窗口到底是 3s 还是 12s？

**测试文件**：`modules/memorization_agent/tests/unit/test_cooccurs_hot_reload.py`  

**测试构造的数据**
- 同一个 clip（`clip_id="c1"`）内 3 个 episodic 节点，时间戳分别为 `0.0s / 1.0s / 8.0s`。

**测试期望（当前断言）**
- “默认 time_window=3s” ⇒ 只应产生 1 条 `co_occurs`（(0s,1s) 这一对）。

**当前实现（实际行为）**
- `VideoGraphMapper.map()` 的 `co_occurs` 参数来自 `runtime_config.get_cooccurs()`，而 `runtime_config` 会从 `modules/memorization_agent/config/memorization.config.yaml` 的 `pipeline.co_occurs` 初始化。
- 目前配置里是：
  - `time_window_s: 12.0`（注释写了“<=0 表示不按时间限制”）
- 所以 `0s/1s/8s` 三者两两差都 ≤ 12，最终会得到 3 条 `co_occurs`（全连接）。

**差异点（本质问题）**
- 这是“默认配置选择”的问题：你希望默认窗口更紧（减少关系爆炸），还是更松（尽可能捕获共现）？
- 同时也存在文档/测试与现配置不一致：配置文件把默认改成了 12，但测试仍按 3。

**选择题（你选一个）**
- A. 把 `pipeline.co_occurs.time_window_s` 调回 `3.0`（使默认行为与测试/指南一致，关系更稀疏）。
- B. 保持配置 `12.0` 不变，更新测试断言为“默认 3 条 co_occurs”（承认默认策略更宽松）。
- C. 单测不应受 YAML 默认影响：改造 `runtime_config` 让“测试默认=硬编码 3.0”，只有显式 `set_cooccurs_override()` 才改变（然后更新测试开头显式设定默认）。

---

### Q2：`test_image_hash_utils` —— 平均哈希对纯色图必然失效，要不要升级算法？

**测试文件**：`modules/memorization_agent/tests/unit/test_image_hash_utils.py`

**测试期望**
- `red` 和 `red2(254,0,0)` 相似（OK）。
- `red` 和 `blue(0,0,255)` 的哈希距离应该足够大（`>5`）。

**当前实现（实际行为）**
- `modules/shared/lib/image_hash.py::average_hash()`：
  - 先转灰度再做“像素与平均值比较”的 aHash。
  - 对“纯色图”来说：所有像素都等于平均值 ⇒ bit 全为 1（因为用了 `>= avg`），导致不同纯色也得到同一 hash。

**差异点（本质问题）**
- 这不是测试写错，是算法本身对纯色/低纹理图没有判别力。
- 这会影响 `step_slice` 的近似去重质量（尤其在启用 dedup 时）。

**选择题（你选一个）**
- A. 保留现实现，修改测试用例（不用纯色图，换“有纹理/渐变”的图片来测距离）。
- B. 升级 hash：在 aHash 基础上增加“平均亮度编码”（例如把 `avg_gray` 量化成 8bit 附加到 hash），让纯色图也可区分（改动小、可控）。
- C. 直接换算法：实现 dHash/pHash 风格（或 RGB 分通道 hash），提升判别力，但需要重新评估 `similarity_threshold` 与去重效果。

---

### Q3：`test_step_slice_streaming` —— 默认是否应开启帧去重/上限？

**测试文件**：`modules/memorization_agent/tests/unit/test_step_slice_streaming.py`

**测试期望**
- 构造 150 帧（3 种颜色各 50）后，`step_slice()` 应做 dedup/cap，使 `len(out["frames"]) < 150`。

**当前实现（实际行为）**
- `step_slice()` 读取 `modules/memorization_agent/config/memorization.config.yaml`：
  - `pipeline.streaming.enable_frame_dedup: false`
  - `pipeline.streaming.max_frames_in_memory: 3000`
- 所以在默认配置下，150 帧不会被 dedup，也不会被 cap，测试就会失败。

**差异点（本质问题）**
- 这是“默认策略选择”：
  - dedup/cap 开：降低内存峰值/IO，但可能丢信息；
  - dedup/cap 关：保真但资源成本高。

**选择题（你选一个）**
- A. 修改默认配置：`enable_frame_dedup: true`（并可能下调 `max_frames_in_memory`），让默认行为符合测试期望。
- B. 保持默认 dedup 关闭，修改测试：测试中显式打开 dedup（通过 monkeypatch 配置加载或新增 routing_ctx 覆盖机制）。
- C. 引入 routing_ctx 的 streaming 覆盖键（如 `routing_ctx.streaming.enable_frame_dedup`），生产默认仍按 YAML，但测试可显式开启（更可控，改动面稍大）。

---

### Q4：`test_voice_face_said_by_mapping` —— character_mappings 应该在哪一层生成？

**测试文件**：`modules/memorization_agent/tests/unit/test_voice_face_said_by_mapping.py`

**测试期望**
- 调用 `step_fusion(ctx)` 后：
  - `ctx["voice_face_counts"]` 存在；
  - `vg.character_mappings` 也应存在（用于后续把 voice/face 映射到同一个 character_id，并影响 said_by/appears_in 推断）。

**当前实现（实际行为）**
- `step_fusion()` 只负责统计 `voice_face_counts`，**不会**写入 `vg.character_mappings`。
- 当前写入 `vg.character_mappings` 的逻辑在 `step_write_memory()`（更靠后），它会根据 `voice_face_counts` 生成 `auto_char_face_<id>` 形式的映射。

**差异点（本质问题）**
- 这是“分层职责”的设计选择（AB 边界）：
  - 你希望 identity 的候选映射在 fusion 阶段就成为 VG 的一部分（方便后续每一步都可用）；
  - 还是希望它只在写入前才生成（避免 VG 过早承载推断结果）。

**选择题（你选一个）**
- A. 把 `voice_face_counts -> vg.character_mappings` 的生成移动到 `step_fusion()`（更直观，测试也更符合直觉）。
- B. 保持当前分层：mapping 只在 `step_write_memory()` 前生成；修改测试，把 mapping 断言放到 `step_write_memory()` 之后。
- C. 新增显式步骤（例如 `step_identity_align()`）：fusion 只产 counts，identity_align 负责写 mapping；测试/生产 DAG 都按该分层走（边界最清晰，但要改 DAG 定义/调用点）。

---

## 跳过用例（7）

以下 7 个是 pytest 明确 skip 的（原因见 `-rs` 输出），与你后台是否启动 Qdrant/Neo4j 不必然等价：

1. `modules/memorization_agent/tests/integration/test_graph_upsert_payload_fuzz.py`
   - 原因：`pytest.importorskip("hypothesis")`（缺 `hypothesis`）
   - 解决：`uv add hypothesis --group dev && uv sync`

2. `modules/memorization_agent/tests/property/test_vision_extractor_fuzz.py`
   - 原因：`pytest.importorskip("hypothesis")`（缺 `hypothesis`）
   - 解决：同上

3. `modules/memorization_agent/tests/integration/test_demo_video_pipeline.py`
   - 原因：`demo/data/Jian.mp4 not present`
   - 解决：补齐文件 `demo/data/Jian.mp4`（或改测试数据路径）

4. `modules/memorization_agent/tests/integration/test_e2e_real_backends.py`
   - 原因：`RUN_REAL_BACKENDS_E2E!=1`（即使后端在跑也默认 skip）
   - 解决：设置环境变量并提供连接信息：
     - `RUN_REAL_BACKENDS_E2E=1`
     - `QDRANT_HOST/QDRANT_PORT`
     - `NEO4J_URI/NEO4J_USER/NEO4J_PASSWORD`
     - 另：该测试还会做 readiness，不 ready 仍会 skip

5. `modules/memorization_agent/tests/integration/test_real_dag_jian_real_ops.py`
   - 原因：`demo/data/Jian.mp4 not present`
   - 解决：同 #3

6. `modules/memorization_agent/tests/integration/test_real_dag_jian_stubbed.py`
   - 原因：`demo/data/Jian.mp4 not present`
   - 解决：同 #3

7. `modules/memorization_agent/tests/unit/test_ops_imports_and_config.py`
   - 原因：`torchaudio not usable in this environment`（二进制 ABI 不匹配，dlopen 报错）
   - 解决：需要你本机把 `torch/torchaudio` 版本对齐（同一 CUDA/CPU/MPS 发行线），否则该测试永远 skip。

