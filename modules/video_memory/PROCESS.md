# PROCESS

阶段：设计迭代（无实现代码）

## 本周期目标
- 明确“时间链表 + 稀疏事件图”的契约与不变量，修正不一致案例；
- 建立文档体系（API/Schema/Observability/Security/GOP策略），支撑后续实现。

## 本周期产出
- 修订：主文档分段策略为规范性定义，修复 W/S 与示例时长不一致；
- 新增：
  - `docs/Timeline_Invariants.md`（不变量、修复策略、ID稳定与版本治理）
  - `docs/Sparse_KG_Schema.md`（最小可用Schema与JSON Schema片段）
  - `docs/Observability.md`（Tracing/Metrics/Logging规范）
  - `docs/Security_and_Governance.md`（命名/加密/生命周期/隐私）
  - `docs/GOP_and_Cutting_Strategy.md`（IDR/GOP对齐与降级）
  - `docs/API_Contracts.md`（v1外部接口与错误语义）
  - `README.md`（文档导航与职责对齐）

## 验收要点（文档阶段）
- 分段不变量在主文档与 `Timeline_Invariants.md` 一致；
- Manifest 示例包含 `algo_version` 与 `repair` 字段；
- Prometheus 指标口径在主文档 6.4 与 Observability 定义一致；
- Sparse‑KG 具备可用Schema与版本策略；
- 安全、生命周期与审计具备落地指导。

## 下一周期计划（开始实现最小闭环）
- 定义 Pydantic 模型：Segment Manifest / Sparse‑KG；
- 编写时间轴一致性校验器（无IO）；
- 属性测试（Hypothesis）覆盖序列化/反序列化与不变量校验；
- 接口桩（FastAPI）返回静态样例用于联调。

