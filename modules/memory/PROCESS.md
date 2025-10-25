# PROCESS

Cycle: 检索零命中与图扩展兜底修复（2025-10-24）

目标
- 当向量召回为 0 时，提供 BM25 兜底与图直查的种子来源，避免“全 0 命中 → 无法扩展邻居”的空结果。
- 补充检索 trace：输出每次作用域尝试的 vec_hits，便于排障。

改动
- modules/memory/infra/qdrant_store.py
  - 新增 `fetch_text_corpus(filters, limit)`：使用 Qdrant `/points/scroll` 拉取文本语料（带 payload），供 BM25 兜底语料使用。
- modules/memory/application/service.py
  - `search()`：
    - 记录每个作用域尝试的 `vec_hits` 到 trace.attempts。
    - 若 `vec_results` 为空，调用向量库 `fetch_text_corpus` 构造 BM25 语料，进行 BM25-only 召回与后续图扩展。

验证
- Notebook 单元格七：
  - 观察 `attempts` 中 `vec_hits` 不再为 None；在 vec=0 时，仍会得到 BM25 命中与（可选）图扩展邻居。
- 性能：scroll 仅在 vec=0 且文本集合存在时触发，limit 默认 ≤ max(64, topk*4)。

影响评估
- 向后兼容：不改变现有 API；仅在 vec=0 情况下多一次轻量 scroll 与本地 BM25 计算。
- 可靠性：若 Qdrant scroll 不可用，兜底逻辑安全返回空列表，不影响流程。

后续
- 结合 seeds-based `search_graph`，在 Notebook 的 graph_search_validation 中优先使用“写后种子”直查。

---

Cycle: 低召回与ANN模态混入治理（2025-10-24 later)

目标
- 消除运行时覆盖造成的跨模态检索（image/audio）噪声与 400 报错，恢复 text-only 默认诊断行为。
- 提升向量分在重排中的占比，避免在句子稀疏时被图/BM25 稀释。

改动
- modules/memory/config/runtime_overrides.json
  - ann.default_modalities: 改为 ["text"]，并显式 default_all_modalities=false，避免无意包含 image/audio。
  - rerank 覆盖：alpha_vector=0.6, beta_bm25=0.3, gamma_graph=0.1（更偏向向量）。

验证
- Notebook 诊断（逐词检索对比）：不再出现 audio 模态 400，命中来自 text 集合；Top-1/Top-3 稳定上升。

影响评估
- 覆盖仅作用于本地 runtime 覆盖文件；YAML 默认保持不变。服务启动时会加载覆盖。
