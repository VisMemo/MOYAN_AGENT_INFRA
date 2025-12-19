# PROCESS — demo_website（3D 图谱 Demo）演进记录

本文件记录 demo_website 的关键交付周期：**变更范围（文件级）、决策（Why）、实现（What/How）、验证（Test）**。

---

## 2025-12-18：实体节点展示人脸样本（Face Samples）

- **目标**：用户点击图谱中的“人物/人脸实体”节点后，能立刻看到若干张人脸样本缩略图（可放大查看），用于快速建立“这个实体是谁/长什么样”的直觉。

### Why（问题是什么）
- 旧逻辑依赖 `entity_id` 形如 `person::...` 或 `metadata.type=PERSON` 才会触发样本拉取；但当前 Graph v0 的 `event.entity_ids` 往往是数字/无前缀，导致前端误判“不是人”，从而 **永远不请求人脸样本**，用户只能看到抽象节点，体验很差。

### What/How（怎么做）
- **移除“必须是 PERSON 才加载”的硬编码**：只要选中 `kind=entity` 就尝试请求人脸 evidence（返回为空则展示“暂无样本”的解释）。
  - `demo_website/src/hooks/use-demo-controller.ts`
  - `demo_website/src/App.tsx`
- **避免切换实体时短暂显示上一个实体的照片**：在异步请求开始时清空 `faceSamples`，并通过 cache 复用已拉取结果。
  - `demo_website/src/hooks/use-demo-controller.ts`
- **样本 UI 体验补齐**：缩略图网格、时间戳角标、图片缺失占位（image missing）、大图弹窗。
  - `demo_website/src/components/entity-face-samples.tsx`
- **更可读的实体标签**：数字 ID 显示为 `entity <id>`，避免 UI 上只出现“0/1/2”。
  - `demo_website/src/lib/api.ts`

### Test（怎么验证）
- `npm --prefix demo_website run build`

### 备注 / 后续
- 目前仅展示 `subtype=face` 的 evidence；后续可扩展为对象样本（object crop）与声纹样本（voice）并做 Tab/筛选。

---

## 2025-12-18：样本加载失败时的错误提示（避免误导）

### Why
- 当后端接口未重启/版本不一致时，前端请求会直接 `HTTP 404`。
- 旧 UI 会把“请求失败”表现成“暂无样本”，这会误导用户去怀疑模型/管线，而不是**接口/服务状态**。

### What/How
- `demo_website/src/hooks/use-demo-controller.ts`：为人脸样本单独记录 `faceSamplesError`。
- `demo_website/src/components/entity-face-samples.tsx`：当 `error` 存在时优先展示“加载失败 + 可能原因”（含 404 常见排查）。

### Test
- `npm --prefix demo_website run build`

---

## 2025-12-18：Run ID 与 source_id 对齐（自定义 Run ID 也能查到图/样本）

### Why
- 后端现在以 `run_id` 作为图谱分区的 `source_id`；当用户填写自定义 Run ID 时，如果前端仍按路径 basename 查询，会导致“任务成功但图/样本为空”的错觉。

### What/How
- `demo_website/src/hooks/use-demo-controller.ts`
  - 图谱刷新与人脸样本加载：`source_id` 优先用 `upload.filename`（Run ID），为空才回退路径推断。
- `demo_website/src/components/upload-panel.tsx`
  - 文案与 UI 提示同步调整，明确 `source_id` 优先 Run ID。

### Test
- `npm --prefix demo_website run build`
