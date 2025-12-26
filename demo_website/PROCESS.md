# PROCESS — demo_website（3D 图谱 Demo）演进记录

本文件记录 demo_website 的关键交付周期：**变更范围（文件级）、决策（Why）、实现（What/How）、验证（Test）**。

---

## 2025-12-26：VLM 数据流修复（VLM Data Flow Fix）

### Why
- 事件节点的 `summary` 显示 ASR 文本而非 VLM 语义描述
- `event_type` 和 `action` 字段在 Neo4j 中大多为 null
- VLM semantic_objects 未正确标记来源
- 多处代码路径未传播 VLM 字段

### What/How

**1. 诊断日志增强**
- `modules/memorization_agent/application/pipeline_steps.py`
  - 在 VLM 解析后添加 `[VLM TRACE]` 日志：统计 VLM vs ASR 对象数量
  - 在 `merge_semantic_events()` 前后添加 `[MERGE TRACE]` 日志
  - 在 GEvent 构建后添加 `[CONTRACT TRACE]` 日志

**2. VLM 来源标记**
- VLM semantic_objects 现显式设置 `source: "llm"`（之前只有 `time_source: "llm_inferred"`）
- ASR 对象设置 `source: "asr"`
- `merge_semantic_events()` 使用 `_is_llm_source()` 函数优先匹配 VLM 对象

**3. VLM 字段传播修复**
- 修复 fallback GEvent 创建路径（异常处理分支）：
  - 提取并传播 `event_type`, `action`, `actor_id` 字段
  - 正确设置 `source` 字段（优先使用 `source` 而非 `time_source`）

**4. 根因分析**
- Neo4j 查询显示：大多数事件 `event_type=null`，但有 VLM 来源的事件（如中文描述）确实有 `event_type`
- 问题确认：VLM 输出正确时字段能传播；问题出在：
  1. VLM 可能未启用或未产生输出
  2. ASR 对象在匹配时可能覆盖 VLM
  3. 部分代码路径未传播 VLM 字段

### Test
- 单元测试验证：`merge_semantic_events()` 正确优先 VLM 并传播 event_type/action
- 需重新运行 ingest pipeline 验证端到端数据流

### 文件变更
| 文件 | 变更 |
|------|------|
| `pipeline_steps.py:2027-2050` | 添加 VLM TRACE 日志 |
| `pipeline_steps.py:3301-3330` | 添加 MERGE TRACE 日志 |
| `pipeline_steps.py:3470-3480` | 添加 CONTRACT TRACE 日志 |
| `pipeline_steps.py:1946` | VLM 对象添加 `source: "llm"` |
| `pipeline_steps.py:1995` | VLM 对象添加 `source: "llm"` |
| `pipeline_steps.py:3519-3530` | 修复 fallback 路径 VLM 字段传播 |

---

## 2025-12-26：全新 UI/UX 重新设计（Graph-Centric Layout Redesign）

### Why
- 原有三栏布局（320px | 1fr | 360px）限制了 3D 图谱画布空间
- 7+ 个面板垂直堆叠造成视觉混乱和信息过载
- VLM 语义输出未能突出展示
- 用户体验缺乏现代感和沉浸感

### What/How

**1. 全新布局架构**
- 采用图谱为中心的全屏布局：
  - 紧凑头部栏（52px）：状态显示 + 抽屉开关
  - 全屏 3D 图谱画布（主体区域）
  - 左侧滑动抽屉：输入与控制
  - 右侧滑动抽屉：语义输出展示
  - 底部时间轴栏（64px）：时间线 + 快速操作

**2. 新增组件**
- `demo_website/src/components/compact-header.tsx`
  - 紧凑头部，包含 Logo、状态指示器、抽屉开关按钮
  - 支持键盘快捷键（⌘1 左抽屉、⌘2 右抽屉、Esc 关闭全部）

- `demo_website/src/components/left-drawer.tsx`
  - 整合原 UploadPanel、JobStatus、LatencyPanel
  - 滑动式抽屉，可折叠延迟详情
  - 毛玻璃（glassmorphism）视觉效果

- `demo_website/src/components/right-drawer.tsx`
  - 四标签式语义输出展示：
    - 节点（Node Inspector）：选中节点详情 + VLM 标签
    - 时间线（Timeline）：事件语义时间线 + eventType/action 标签
    - 实体（Entities）：身份等价映射（face → character）
    - 事实（Facts）：情节/语义事实摘要

- `demo_website/src/components/timeline-bar.tsx`
  - 底部时间轴条，包含：
    - 节点类型过滤开关（事件/实体/片段/地点）
    - 时间轴滑块（事件标记可点击）
    - 快速问题按钮（L1/L2 查询）
    - 搜索入口

**3. 主布局重写**
- `demo_website/src/App.tsx`
  - 全新全屏布局结构
  - 抽屉状态管理（leftDrawerOpen, rightDrawerOpen）
  - 节点类型过滤（visibleKinds）
  - 键盘快捷键支持
  - 空状态/加载状态/错误状态覆盖层

**4. 图谱画布增强**
- `demo_website/src/components/graph/graph-canvas.tsx`
  - 深空主题背景 + 雾效
  - 节点悬停状态（放大 + 发光环）
  - 活跃节点显示时间戳
  - VLM 语义标签（eventType/action）增强显示
  - 右下角迷你地图（点击可选中节点）
  - 更好的相机控制

**5. 全新设计系统**
- `demo_website/src/index.css`
  - 自定义 CSS 变量（颜色、间距、字体）
  - Outfit 字体（标题）+ JetBrains Mono（代码/数据）
  - 毛玻璃面板样式（.glass-panel, .glass-panel-glow）
  - 抽屉滑动动画（.drawer-left, .drawer-right）
  - 时间轴渐变条（.timeline-scrubber）
  - 节点类型徽章（.badge-event, .badge-entity 等）
  - 淡入动画（.animate-fade-in-up）
  - 按钮样式（.btn-glass, .btn-accent）

### Test
- TypeScript 类型检查：`npx tsc --noEmit` ✅ 通过
- 生产构建：`npm run build` ✅ 成功
- 注意：需要 Node.js >= 16（使用 `nvm use --lts` 切换）

### 架构图

```
┌──────────────────────────────────────────────────────────┐
│ [Logo] Memorization Agent    [Status] [Left] [Right] [?] │ <- CompactHeader
├──────────────────────────────────────────────────────────┤
│                                                          │
│  ┌────────┐                              ┌──────────┐    │
│  │        │                              │          │    │
│  │  LEFT  │       3D GRAPH CANVAS        │  RIGHT   │    │
│  │ DRAWER │       (Full Viewport)        │  DRAWER  │    │
│  │        │                              │          │    │
│  └────────┘                              └──────────┘    │
│                                                          │
├──────────────────────────────────────────────────────────┤
│ [Filters] [Timeline Scrubber] [Q1][Q2][Q3][Q4] [Search]  │ <- TimelineBar
└──────────────────────────────────────────────────────────┘
```

---

## 2025-12-26：VLM 语义输出可视化（Semantic Output Visualization）

### Why
- Demo 网站缺少 VLM 语义推理输出的可视化：
  - 缺少 VLM 生成的语义描述（semantic_timeline）
  - 缺少实体等价映射展示（face_1 → "John"）
  - 缺少情节/语义事实摘要
  - 事件节点未显示 action/event_type 标签

### What/How

**1. 类型系统扩展**
- `demo_website/src/lib/types.ts`
  - `GraphNode` 新增 VLM 字段：`eventType`, `action`, `actorId`
  - 新增类型：`SemanticTimelineItem`, `EntityEquivalence`, `SemanticSummary`

**2. API 层增强**
- `demo_website/src/lib/api.ts`
  - 新增 `fetchPendingEquivalences()`: 获取待审核/已通过的身份等价映射
  - 新增 `fetchSemanticSummary()`: 获取 VLM 语义摘要（episodic/semantic facts）
  - 新增 `buildSemanticTimeline()`: 从图谱事件构建语义时间线
  - `normalizeGraph()` 增强：提取事件的 `event_type`, `action`, `actor_id` 字段

**3. SemanticPanel 组件**
- `demo_website/src/components/semantic-panel.tsx`（新增）
  - 展示身份映射（face/voice → character）
  - 展示语义时间线（带 eventType/action/actorTag 标签）
  - 展示情节记忆（episodic facts）
  - 展示语义知识（semantic facts）
  - 点击项可定位到图谱节点

**4. InfoPanel 增强**
- `demo_website/src/App.tsx`
  - 事件节点显示 VLM 语义标签（eventType/action/actor）
  - 实体节点显示已识别身份名称
  - 使用 `resolveEntityName()` 解析 face_x → 人物名

**5. GraphCanvas 增强**
- `demo_website/src/components/graph/graph-canvas.tsx`
  - 事件节点标签下方显示 eventType/action 标签
  - 选中时显示完整语义信息

**6. Controller Hook 扩展**
- `demo_website/src/hooks/use-demo-controller.ts`
  - 新增状态：`equivalences`, `semanticSummary`, `isLoadingSemantic`
  - 新增 `loadSemanticData()`: 图谱刷新后自动加载语义数据
  - 清理/切换 source 时重置语义数据

### Test
- Lint 检查通过（无 TypeScript 错误）
- 构建需 Node.js >= 16（当前环境为 v12，需升级后验证）

### 后续
- 后端需实现 `/graph/v0/semantic_summary` 端点（当前 fallback 返回空数组）
- 可考虑在 3D 图谱中用颜色/大小编码事件重要性

---

## 2025-12-25：事件详情对齐语音证据 + Demo 清理入口

### Why
- 点击事件时“对话转写”音频错位，UI 只用 speaker 样本导致错配。
- Demo 多次 /ingest 会累积图数据，需要一键清理。

### What/How
- 事件详情优先使用 `UtteranceEvidence -> Evidence(voice)` 语音片段，避免错配到 speaker 样本。
  - `demo_website/src/App.tsx`
- 新增 source_id 清理入口，调用 `/graph/v0/admin/purge_source` 并清空前端缓存。
  - `demo_website/src/components/upload-panel.tsx`
  - `demo_website/src/hooks/use-demo-controller.ts`
  - `demo_website/src/lib/api.ts`

### Test
- 未运行（前端交互变更）。

---

## 2025-12-26：事件关系边入图 + L1/L2 烟测脚本

### Why
- `/graph/v0/events` 现在返回 `relations`，但前端未转成 `NEXT_EVENT` 边，导致 L2 “回家后第一件事”无法推断。
- Phase 1 需要有可执行的 L1/L2 烟测脚本，快速验证查询链路是否可用。

### What/How
- 事件列表解析 `relations` 并生成图边（NEXT_EVENT/CAUSES），补齐 L2 推理链路。
  - `demo_website/src/lib/api.ts`
- 新增 L1/L2 Graph API 烟测脚本（events/voice/object 三条路径）。
  - `demo_website/scripts/l1_l2_smoke.py`

### Test
- 未运行（需 Memory API 可达后再执行）：
  - `UV_CACHE_DIR=.uv-cache uv run demo_website/scripts/l1_l2_smoke.py`

---

## 2025-12-25：L1/L2 快速问题面板（可执行检索路径）

### Why
- Phase 0/1 需要“可执行问题 → 可视结果”，不能只靠自由搜索。
- 终端用户需要一键触发 L1/L2 的固定查询模板，验证图谱能力。

### What/How
- 新增“快速问题”面板，内置 4 个 L1/L2 问题并调用对应 API/图谱推理：
  - `/speech_search`：定位“人工智能”语音片段。
  - `/object_search`：查询“红色杯子”视觉结果。
  - 图谱内推理：`arrive_home` → `NEXT_EVENT`。
  - 图谱内统计：`use_phone` 事件时长汇总。
  - `demo_website/src/components/quick-question-panel.tsx`
  - `demo_website/src/hooks/use-demo-controller.ts`
  - `demo_website/src/lib/api.ts`
  - `demo_website/src/lib/types.ts`
- 右侧栏布局调整，为快速问题面板留出固定区域。
  - `demo_website/src/App.tsx`

### Test
- 未运行（本次为前端逻辑与 UI 调整）。

---

## 2025-12-24：检索面板 + 事件对话转写可见

### Why
- `/search` 已可用但前端没有入口，用户无法验证“检索可用”。
- 事件节点只展示摘要，缺少 ASR 转写，终端用户看不出“谁说了什么”。

### What/How
- 新增检索面板：输入查询 → 调用 `/search` → 展示命中内容/分数/时间，并提供节点定位（若能匹配）。
  - `demo_website/src/components/search-panel.tsx`
  - `demo_website/src/lib/api.ts`
  - `demo_website/src/hooks/use-demo-controller.ts`
  - `demo_website/src/App.tsx`
- 事件详情补充“对话转写”列表：展示 utterance 文本 + speaker/time，满足 DoD 中“事件描述 + 音频转写可见”。
  - `demo_website/src/App.tsx`

### Test
- `npm --prefix demo_website run build`

---

## 2025-12-25：人物音频 + 事件“谁说了什么” + 分段视频片段

### Why
- 终端用户无法从“文字列表”理解事件，需要“人脸 + 声音 + 对话”直觉化展示。
- 需要在 UI 中看到“具体说话人”与“对话音频片段”，并能预览视频分段。

### What/How
- **人物详情**新增语音样本卡片：播放 voice evidence、显示文本与时间范围。
  - `demo_website/src/components/entity-voice-samples.tsx`
  - `demo_website/src/App.tsx`
- **事件详情**升级为“谁说了什么”列表：每条 utterance 显示说话人脸 + 音频。
  - `demo_website/src/hooks/use-demo-controller.ts`（`utterance_speakers` → `SPOKEN_BY`）
  - `demo_website/src/App.tsx`
- **分段节点**增加视频片段预览：使用 `/media/segments/:segment_id.mp4?start&end`。
  - `demo_website/src/App.tsx`
- **图谱节点直觉化**：不同类型节点使用不同几何形状 + 选中时显示标签。
  - `demo_website/src/components/graph/graph-canvas.tsx`
- **媒体预取**：选中 event 时自动预取说话人 face/voice 样本（带缓存）。
  - `demo_website/src/hooks/use-demo-controller.ts`

### Test
- `npm --prefix demo_website run build`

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
