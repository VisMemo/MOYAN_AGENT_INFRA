
# MOYAN TKG-GAT 自监督训练实战指南

> **目标**：基于 MOYAN Memory 模块的时空知识图谱 (TKG) 架构，设计并实现一套 GAT 驱动的自监督学习系统，支撑三大核心能力：
> 1. **The Reaper** (死神)：动态 TTL 与图治理
> 2. **The Oracle** (先知)：下一事件预测
> 3. **状态机聚类**：用户注意力与状态演化追踪

---

## ⚠️ 工程警告：落地前必读

在开始之前，请务必理解以下**关键陷阱**，它们决定了这个系统是"能跑的 Demo"还是"可用的产品"：

### 🚨 硬伤级问题（不修复 = 代码跑不通）

| 问题 | 症状 | 修复方案 |
|------|------|---------|
| **异构图 Schema 不对齐** | PyG 报 `KeyError` 或边类型找不到 | 边类型必须与 `modules/memory/domain/dialog_tkg_graph_v1.py` 的 `rel_type` 精确一致 |
| **节点特征维度不统一** | `RuntimeError: shape mismatch` | 每种节点类型先过 `Linear` 投影到统一 `hidden_dim` |
| **边权重未进入 Attention** | `confidence` 字段被忽略 | 使用支持 `edge_attr` 的算子，或手动注入 attention logits |

### ⚡ 效能级问题（不修复 = 模型学不到东西）

| 问题 | 后果 | 修复方案 |
|------|------|---------|
| **负采样太简单** | Oracle 只学会判断"是否同话题"，而非"时序逻辑" | 使用同 session、相邻时间窗内的硬负样本 |
| **StateMachine 信号弱** | 状态向量退化为"时间平滑器"，无法识别真正阶段 | 加入阶段边界检测信号（Action 类型突变、topic 跳变） |

### 🔄 系统级风险（不处理 = 上线后慢性死亡）

| 问题 | 后果 | 修复方案 |
|------|------|---------|
| **Reaper 反馈回路** | 马太效应：热门越热，冷门越冷，最终失去长尾价值 | 冷启动保护 + 探索性保留 + 离线评估隔离 |
| **训练/评估时间泄漏** | 离线指标虚高，上线后暴跌 | 严格按时间切分 train/val/test，禁止未来信息进入特征 |

---

## 0. 架构总览

```
┌─────────────────────────────────────────────────────────────────────────┐
│                        MOYAN Memory TKG                                 │
│  ┌──────────┐   ┌──────────┐   ┌──────────┐   ┌──────────┐              │
│  │  Event   │──▶│ Evidence │──▶│  Entity  │──▶│ Knowledge│              │
│  │ (事件)   │   │ (证据)   │   │ (实体)   │   │ (知识)   │              │
│  └────┬─────┘   └──────────┘   └──────────┘   └──────────┘              │
│       │ NEXT_EVENT                                                       │
│       ▼                                                                  │
│  ┌──────────┐                                                            │
│  │  Event   │  ─────▶  时序链                                            │
│  └──────────┘                                                            │
└─────────────────────────────────────────────────────────────────────────┘
                              │
                              ▼
┌─────────────────────────────────────────────────────────────────────────┐
│                        GAT 自监督学习层                                  │
│  ┌───────────────┐  ┌───────────────┐  ┌───────────────┐                │
│  │   Reaper      │  │   Oracle      │  │  StateMachine │                │
│  │  (TTL 预测)   │  │ (事件预测)    │  │   (状态聚类)   │                │
│  └───────────────┘  └───────────────┘  └───────────────┘                │
└─────────────────────────────────────────────────────────────────────────┘
```

---

## 1. 数据准备与特征工程

### 1.1 节点类型与初始特征（与当前代码库一致）

根据当前代码库的合同模型 `modules/memory/contracts/graph_models.py`，TKG 中存在以下核心节点类型：

| 节点类型 | 来源字段 | 初始特征构造策略 |
|---------|---------|-----------------|
| **Event** | `summary`, `event_type`, `action` | 文本 Embedding (维度=EMBED_DIM，当前默认 1536) + 时间编码 (32d) |
| **UtteranceEvidence** | `raw_text`, `lang`, `speaker_track_id` | 文本 Embedding (维度=EMBED_DIM) |
| **Entity** | `name`, `type`, `cluster_label` | 文本 Embedding (维度=EMBED_DIM) + 类型 One-Hot (16d) |
| **Knowledge** | `summary`, `data.fact_type`, `data.scope` | 文本 Embedding (维度=EMBED_DIM) + 类型 One-Hot (8d) |
| **TimeSlice** | `kind`, `t_abs_start`, `t_abs_end` | 时间编码 (64d) + 类型 One-Hot (4d) |
| **MediaSegment** | `modality`, `duration_seconds` | 模态 One-Hot (8d) + 时长归一化 (1d) |

> ✅ **EMBED_DIM 的来源**：优先复用 Memory 模块的默认文本嵌入维度（`modules/memory/config/memory.config.yaml:18` 目前为 1536），而不是把 768 写死在代码/模型结构里。

**时间编码 (Temporal Encoding)** 采用正弦位置编码，将时间戳映射为周期性向量：

```python
import torch
import math

def temporal_encoding(timestamp: float, dim: int = 32) -> torch.Tensor:
    """将 Unix 时间戳编码为周期性向量，捕捉日/周/月/年周期"""
    pe = torch.zeros(dim)
    # 多尺度周期: 1小时, 1天, 1周, 1月, 1年
    periods = [3600, 86400, 604800, 2592000, 31536000]
    for i, period in enumerate(periods):
        base = i * (dim // len(periods))
        for j in range(dim // len(periods) // 2):
            pe[base + 2*j] = math.sin(timestamp / period * (2 ** j))
            pe[base + 2*j + 1] = math.cos(timestamp / period * (2 ** j))
    return pe
```

### 1.2 边类型与权重（与 `modules/memory/domain/dialog_tkg_graph_v1.py` 精确对齐）

> ⚠️ **关键**：PyG 的 `HeteroData` 对边类型三元组 `(src_type, rel_type, dst_type)` 的匹配是**精确匹配**。以下表格直接对应代码中的 `GraphEdge.rel_type` 定义：

| 边类型 (rel_type) | 源节点 → 目标节点 | layer/kind（当前实现） | 权重来源 | 用于任务 |
|-------------------|------------------|------------------------|---------|---------|
| `NEXT_EVENT` | Event → Event | fact / observed | `confidence` 或 `weight`（默认 1.0） | Oracle, StateMachine |
| `SUPPORTED_BY` | Event → UtteranceEvidence | fact / observed | `confidence` 或 `weight`（默认 1.0） | Reaper（证据强度） |
| `INVOLVES` | Event → Entity | fact / observed | `confidence` 或 `weight`（默认 1.0） | Oracle, StateMachine |
| `SPOKEN_BY` | UtteranceEvidence → Entity | fact / observed | `confidence` 或 `weight`（默认 1.0） | StateMachine |
| `COVERS_EVENT` | TimeSlice → Event | fact / observed | `confidence` 或 `weight`（默认 1.0） | Oracle（session/窗口锚点） |
| `COVERS_SEGMENT` | TimeSlice → MediaSegment | fact / observed | `confidence` 或 `weight`（默认 1.0） | - |
| `CONTAINS_EVIDENCE` | MediaSegment → UtteranceEvidence | fact / observed | `confidence` 或 `weight`（默认 1.0） | Reaper（来源一致性） |
| `SUMMARIZES` | Event → MediaSegment | fact / observed | `confidence` 或 `weight`（默认 1.0） | - |
| `CONTAINS` | TimeSlice → Knowledge | semantic / derived | `confidence` 或 `weight`（默认 1.0） | Reaper（语义资产） |
| `DERIVED_FROM` | Knowledge → Event | semantic / derived | `confidence` 或 `weight`（默认 1.0） | Reaper/StateMachine（语义↔情节绑定） |
| `SUPPORTED_BY` | Knowledge → UtteranceEvidence | semantic / derived | `confidence` 或 `weight`（默认 1.0） | Reaper（可追溯证据） |
| `STATED_BY` | Knowledge → Entity | semantic / derived | `confidence` 或 `weight`（默认 1.0） | StateMachine（谁在推动主题） |

> 🔥 **重要澄清（修正 V1/V2 文档漂移）**：当前代码库里没有 `GROUNDED_BY` 这个 `rel_type`；知识的证据边仍然使用 `SUPPORTED_BY`（但三元组不同：`(Knowledge, SUPPORTED_BY, UtteranceEvidence)`），见 `modules/memory/domain/dialog_tkg_graph_v1.py:496`。

**边权重的工程处理**：
```python
# 边权重必须作为 edge_attr 传入，否则 GAT 会忽略置信度差异
# 统一规则：优先 confidence，其次 weight，否则 1.0
edge_attr = torch.tensor(
    [e.confidence if e.confidence is not None else (e.weight or 1.0) for e in edges],
    dtype=torch.float32,
).unsqueeze(-1)  # [E, 1]
```

### 1.2.1 训练视图必须补齐“反向边”（否则模型学不到你想要的东西）

当前 TKG 的存储边方向（Neo4j / `GraphUpsertRequest.edges`）主要服务于 **可解释性与写入一致性**：例如对话图里是 `Event → UtteranceEvidence`、`Event → Entity`。

但 GNN 的消息传递是 **沿边方向聚合** 的：如果你的任务头在 `Event` 上做预测，而 `Event` 没有“入边”把证据/实体信息送进来，那么模型最终只会依赖：
- `NEXT_EVENT`（Event↔Event 时间链）
- `COVERS_EVENT`（TimeSlice→Event 的锚点）
- `DERIVED_FROM`（Knowledge→Event，若存在）

结果就是：**看起来在跑 GNN，实际退化成时间序列平滑器**；你想让证据强弱、实体参与、事实绑定影响 Reaper/Oracle/StateMachine——做不到。

**工业级做法**：在训练数据（PyG `HeteroData`）里生成训练专用的反向边（不写回 Neo4j），统一用 `RELTYPE_REV` 命名，并复用同一份 `edge_attr`。

最小必要反向边（让 `Event` 真正“吃到”证据与实体）：
- `(UtteranceEvidence, SUPPORTED_BY_REV, Event)`  ← 反转 `(Event, SUPPORTED_BY, UtteranceEvidence)`
- `(Entity, INVOLVES_REV, Event)`                 ← 反转 `(Event, INVOLVES, Entity)`

可选反向边（提升上下文，但会增加计算/噪声）：
- `(MediaSegment, SUMMARIZES_REV, Event)`
- `(Event, NEXT_EVENT_REV, Event)`（把时间链做成双向，减少方向性特殊情况）
- `(Event, DERIVED_FROM_REV, Knowledge)`、`(UtteranceEvidence, SUPPORTED_BY_REV, Knowledge)` 等（当你开始治理 Knowledge/证据节点时再开）

反向边生成示例：
```python
def add_reverse_edge(data: HeteroData, edge_key: tuple[str, str, str]) -> None:
    src_type, rel_type, dst_type = edge_key
    rev_key = (dst_type, f"{rel_type}_REV", src_type)
    if edge_key not in data.edge_types:
        return
    data[rev_key].edge_index = data[edge_key].edge_index[[1, 0]]
    if hasattr(data[edge_key], "edge_attr"):
        data[rev_key].edge_attr = data[edge_key].edge_attr
```

### 1.3 构建 PyG 异构图数据（工业级实现）

> ⚠️ **关键修正**：不同节点类型的原始特征维度不同，必须先投影到统一的 `hidden_dim`。

```python
from torch_geometric.data import HeteroData
from typing import Dict, List, Optional
import torch
import torch.nn as nn

# ═══════════════════════════════════════════════════════════════════════════
# 节点类型的原始特征维度（注意：EMBED_DIM 由嵌入提供商决定）
# ═══════════════════════════════════════════════════════════════════════════
EMBED_DIM = 1536  # 默认与 modules/memory/config/memory.config.yaml:18 对齐（可配置）
NODE_RAW_DIMS = {
    'Event': EMBED_DIM + 32,              # Text Embedding + 时间编码
    'UtteranceEvidence': EMBED_DIM,       # Text Embedding
    'Entity': EMBED_DIM + 16,             # Text Embedding + 类型 One-Hot
    'Knowledge': EMBED_DIM + 8,           # Text Embedding + 类型 One-Hot
    'TimeSlice': 68,           # 64 (时间编码) + 4 (类型 One-Hot)
    'MediaSegment': 9,         # 8 (模态 One-Hot) + 1 (时长归一化)
}

# 存储视图边类型（与 modules/memory/domain/dialog_tkg_graph_v1.py 1:1 对应）
STORAGE_EDGE_TYPES = [
    ('Event', 'NEXT_EVENT', 'Event'),
    ('Event', 'SUPPORTED_BY', 'UtteranceEvidence'),
    ('Event', 'INVOLVES', 'Entity'),
    ('UtteranceEvidence', 'SPOKEN_BY', 'Entity'),
    ('TimeSlice', 'COVERS_EVENT', 'Event'),
    ('TimeSlice', 'COVERS_SEGMENT', 'MediaSegment'),
    ('MediaSegment', 'CONTAINS_EVIDENCE', 'UtteranceEvidence'),
    ('Event', 'SUMMARIZES', 'MediaSegment'),
    ('TimeSlice', 'CONTAINS', 'Knowledge'),
    ('Knowledge', 'DERIVED_FROM', 'Event'),
    ('Knowledge', 'SUPPORTED_BY', 'UtteranceEvidence'),
    ('Knowledge', 'STATED_BY', 'Entity'),
]


def build_hetero_graph(
    graph_upsert_request,       # GraphUpsertRequest 对象
    embedder,                   # LLM Embedding 函数
) -> HeteroData:
    """
    将 MOYAN TKG 数据转换为 PyG HeteroData
    
    关键点：
    1. 每种节点类型有独立的特征矩阵
    2. 边类型三元组必须精确匹配
    3. 边权重作为 edge_attr 存储
    """
    data = HeteroData()
    
    # ═══════════════════════════════════════════════════════════════════════
    # 1. 节点特征（每种类型单独处理）
    # ═══════════════════════════════════════════════════════════════════════
    
    # Event 节点
    events = graph_upsert_request.events
    if events:
        event_texts = [e.summary for e in events]
        event_times = [e.t_abs_start.timestamp() if e.t_abs_start else 0 for e in events]
        event_ref_times = [
            (e.last_accessed_at or e.t_abs_start).timestamp() if (e.last_accessed_at or e.t_abs_start) else 0
            for e in events
        ]
        event_embeds = torch.tensor(embedder.encode(event_texts))  # [N, EMBED_DIM]
        time_encodes = torch.stack([temporal_encoding(t) for t in event_times])  # [N, 32]
        data['Event'].x = torch.cat([event_embeds, time_encodes], dim=-1)  # [N, EMBED_DIM + 32]
        data['Event'].node_ids = [e.id for e in events]
        data['Event'].summaries = list(event_texts)
        data['Event'].actions = [e.action or "unknown" for e in events]
        data['Event'].timestamps = torch.tensor(event_times, dtype=torch.float32)
        data['Event'].t_ref_s = torch.tensor(event_ref_times, dtype=torch.float32)
        data['Event'].importance = torch.tensor([e.importance or 0.5 for e in events])
        data['Event'].created_at = torch.tensor([
            e.created_at.timestamp() if e.created_at else 0 for e in events
        ])
    
    # UtteranceEvidence 节点
    utterances = graph_upsert_request.utterances
    if utterances:
        utt_texts = [u.raw_text for u in utterances]
        data['UtteranceEvidence'].x = torch.tensor(embedder.encode(utt_texts))  # [N, EMBED_DIM]
        data['UtteranceEvidence'].node_ids = [u.id for u in utterances]
    
    # Entity 节点
    entities = graph_upsert_request.entities
    if entities:
        ent_texts = [e.name or e.cluster_label or '' for e in entities]
        ent_embeds = torch.tensor(embedder.encode(ent_texts))  # [N, EMBED_DIM]
        # 类型 One-Hot (简化示例)
        ent_types = torch.zeros(len(entities), 16)
        data['Entity'].x = torch.cat([ent_embeds, ent_types], dim=-1)  # [N, EMBED_DIM + 16]
        data['Entity'].node_ids = [e.id for e in entities]

    # Knowledge 节点（可选：facts_raw 为空时可能没有）
    knowledge = graph_upsert_request.knowledge
    if knowledge:
        kn_texts = [k.summary or "" for k in knowledge]
        kn_embeds = torch.tensor(embedder.encode(kn_texts))  # [N, EMBED_DIM]
        kn_types = torch.zeros(len(knowledge), 8)
        data["Knowledge"].x = torch.cat([kn_embeds, kn_types], dim=-1)  # [N, EMBED_DIM + 8]
        data["Knowledge"].node_ids = [k.id for k in knowledge]

    # TimeSlice 节点（dialog_session 至少 1 个）
    time_slices = graph_upsert_request.time_slices
    if time_slices:
        ts_times = [t.t_abs_start.timestamp() if t.t_abs_start else 0 for t in time_slices]
        ts_enc = torch.stack([temporal_encoding(t, dim=64) for t in ts_times])  # [N, 64]
        ts_kind = torch.zeros(len(time_slices), 4)
        data["TimeSlice"].x = torch.cat([ts_enc, ts_kind], dim=-1)  # [N, 68]
        data["TimeSlice"].node_ids = [t.id for t in time_slices]

    # MediaSegment 节点（dialog 图里至少 1 个 segment）
    segments = graph_upsert_request.segments
    if segments:
        seg_feats = torch.zeros(len(segments), 9)
        data["MediaSegment"].x = seg_feats  # [N, 9]
        data["MediaSegment"].node_ids = [s.id for s in segments]

    # 🔑 工程兜底：确保所有 node_type 都有 x/node_ids（即使为空），避免后续 KeyError
    for node_type, dim in NODE_RAW_DIMS.items():
        if "x" not in data[node_type]:
            data[node_type].x = torch.empty((0, dim), dtype=torch.float32)
        if "node_ids" not in data[node_type]:
            data[node_type].node_ids = []

    # 由节点列表生成 ID→索引映射（避免外部传参漂移）
    id_to_idx_maps = {
        node_type: {node_id: idx for idx, node_id in enumerate(data[node_type].node_ids)}
        for node_type in NODE_RAW_DIMS.keys()
    }
    
    # ═══════════════════════════════════════════════════════════════════════
    # 2. 边索引与边权重
    # ═══════════════════════════════════════════════════════════════════════
    
    edges = graph_upsert_request.edges
    for src_type, rel_type, dst_type in STORAGE_EDGE_TYPES:
        # 筛选该类型的边（优先使用 GraphEdge.src_type/dst_type；否则用 ID 映射兜底）
        typed_edges = [
            e for e in edges
            if e.rel_type == rel_type and (
                (getattr(e, "src_type", None) == src_type and getattr(e, "dst_type", None) == dst_type)
                or (getattr(e, "src_type", None) is None and getattr(e, "dst_type", None) is None)
            )
        ]
        
        # ID → 索引映射
        src_map = id_to_idx_maps.get(src_type, {})
        dst_map = id_to_idx_maps.get(dst_type, {})
        
        src_indices, dst_indices, weights = [], [], []
        for e in typed_edges:
            if e.src_id in src_map and e.dst_id in dst_map:
                src_indices.append(src_map[e.src_id])
                dst_indices.append(dst_map[e.dst_id])
                # 边权重（confidence 或 weight）
                w = e.confidence if e.confidence is not None else (e.weight or 1.0)
                weights.append(w)

        # 🔑 工程要点：即使没有边，也要为该 edge_type 填一个空的 edge_index，
        # 否则 HeteroConv 很容易在 forward 时 KeyError（缺少某个 edge_key）。
        edge_key = (src_type, rel_type, dst_type)
        if src_indices:
            data[edge_key].edge_index = torch.tensor([src_indices, dst_indices], dtype=torch.long)
            data[edge_key].edge_attr = torch.tensor(weights, dtype=torch.float32).unsqueeze(-1)
        else:
            data[edge_key].edge_index = torch.empty((2, 0), dtype=torch.long)
            data[edge_key].edge_attr = torch.empty((0, 1), dtype=torch.float32)

    # ═══════════════════════════════════════════════════════════════════════
    # 3. 训练视图：补齐反向边（参见 1.2.1）
    # ═══════════════════════════════════════════════════════════════════════
    for edge_key in [
        ('Event', 'SUPPORTED_BY', 'UtteranceEvidence'),
        ('Event', 'INVOLVES', 'Entity'),
        ('Event', 'NEXT_EVENT', 'Event'),
    ]:
        add_reverse_edge(data, edge_key)
    
    return data
```

### 1.4 动态图快照策略

由于 TKG 是动态演化的，我们采用 **滑动窗口快照** 策略：

```
时间轴: ──────────────────────────────────────────▶
        │         │         │         │
        t-3h      t-2h      t-1h      t (now)
        ├─────────┼─────────┼─────────┤
        │ Snapshot│ Snapshot│ Snapshot│
        │   G_1   │   G_2   │   G_3   │
        └─────────┴─────────┴─────────┘
```

- **Reaper 任务**：使用 $G_{t-1}$ 预测 $G_t$ 中哪些节点会被访问
- **Oracle 任务**：使用 $G_t$ 中的事件序列预测下一个事件
- **StateMachine 任务**：跨多个快照追踪状态演化

---
好的，以下是 **第二部分（第2-3节）**，我会加入更多通俗解释：

---

## 2. GAT 模型架构：让图学会"看人下菜碟"

### 2.1 为什么选择 GAT？一个通俗的解释

在前面的教程中，我们学习了消息传递机制：节点会"听取"邻居的信息，然后做汇总。但有一个问题——**所有邻居的话都同等重要吗？**

想象一个场景：你在开会，周围有 5 个人在说话：
- 老板说："这个项目很重要"
- 同事A说："今天天气不错"
- 同事B说："我觉得方案可行"
- 实习生说："我去倒杯水"
- 客户说："预算有限"

如果你用 `mean`（平均值）聚合，这5句话的权重相同。但显然，**老板和客户的话更值得关注**。

**GAT (Graph Attention Network)** 就是让模型自己学会：**谁的话更重要，就给谁更高的权重**。这个"权重"就是 **Attention（注意力）**。

```
传统 GNN (mean/sum):        GAT (attention):
                            
  邻居1 ──0.25──┐             邻居1 ──0.05──┐   (不重要)
  邻居2 ──0.25──┤             邻居2 ──0.40──┤   (很重要!)
  邻居3 ──0.25──┼──▶ 中心节点   邻居3 ──0.10──┼──▶ 中心节点
  邻居4 ──0.25──┘             邻居4 ──0.45──┘   (最重要!)
        固定权重                    学习到的权重
```

### 2.2 GAT 的数学原理（简化版）

GAT 的注意力计算分三步，我用"办公室八卦网络"来类比：

**Step 1: 特征变换（统一语言）**
```
每个人先把自己的信息"翻译"成统一格式：
h'_i = W · h_i

类比：大家都用中文汇报，不能有人说英文、有人说日语
```

**Step 2: 计算注意力得分（谁值得听）**
```
e_ij = LeakyReLU(a · [h'_i || h'_j])

类比：
- 如果我是产品经理(h'_i)，对方是工程师(h'_j)，我们的"相关性"较高
- 如果对方是财务，可能相关性较低
- 这个"相关性"就是 e_ij
```

**Step 3: 归一化权重（分配注意力）**
```
α_ij = softmax_j(e_ij) = exp(e_ij) / Σ exp(e_ik)

类比：
- 我有100%的注意力要分配给所有邻居
- 工程师分40%，设计师分30%，财务分20%，行政分10%
- 这些比例加起来必须等于100%
```

### 2.3 MOYAN-GAT 模型定义（工业级版本）

> ⚠️ **关键修正**：
> 1. 加入**投影层**：不同节点类型的原始维度不同，必须先投影到统一的 `hidden_dim`
> 2. 加入**边权重**：`confidence` 必须进入 Attention 计算，否则"弱证据"和"强证据"一视同仁
> 3. 修正**边类型**：与 `modules/memory/domain/dialog_tkg_graph_v1.py` 的 `rel_type` 精确对齐

```python
import torch
import torch.nn as nn
import torch.nn.functional as F
from torch_geometric.nn import HeteroConv, MessagePassing
from torch_geometric.utils import softmax
from typing import Dict, Tuple, Optional

# ═══════════════════════════════════════════════════════════════════════════
# 自定义支持边权重的 GAT 层
# ═══════════════════════════════════════════════════════════════════════════

class WeightedGATConv(MessagePassing):
    """
    支持边权重的 GAT 卷积层
    
    与标准 GATv2Conv 的区别：
    - 边权重 (confidence) 会乘入 attention logits
    - 这样"高置信度"的边会获得更高的注意力权重
    """
    def __init__(self, in_channels: int, out_channels: int, heads: int = 1, dropout: float = 0.0):
        super().__init__(aggr='add', node_dim=0)
        self.in_channels = in_channels
        self.out_channels = out_channels
        self.heads = heads
        self.dropout = dropout
        
        # 特征变换矩阵
        self.lin = nn.Linear(in_channels, heads * out_channels, bias=False)
        # 注意力参数
        self.att = nn.Parameter(torch.empty(1, heads, 2 * out_channels))
        nn.init.xavier_uniform_(self.att)
        
    def forward(self, x: Tuple[torch.Tensor, torch.Tensor], edge_index: torch.Tensor, 
                edge_attr: Optional[torch.Tensor] = None) -> torch.Tensor:
        """
        参数:
            x: (src_features, dst_features) 或 单个 features
            edge_index: [2, E] 边索引
            edge_attr: [E, 1] 边权重 (confidence)
        """
        if isinstance(x, torch.Tensor):
            x = (x, x)
        
        # 特征变换
        x_src = self.lin(x[0]).view(-1, self.heads, self.out_channels)
        x_dst = self.lin(x[1]).view(-1, self.heads, self.out_channels)
        
        # 消息传递
        out = self.propagate(edge_index, x=(x_src, x_dst), edge_attr=edge_attr)
        return out.view(-1, self.heads * self.out_channels)
    
    def message(self, x_i: torch.Tensor, x_j: torch.Tensor, 
                edge_attr: Optional[torch.Tensor], index: torch.Tensor) -> torch.Tensor:
        # 计算注意力 logits
        x_cat = torch.cat([x_i, x_j], dim=-1)  # [E, heads, 2*out]
        alpha = (x_cat * self.att).sum(dim=-1)  # [E, heads]
        alpha = F.leaky_relu(alpha, negative_slope=0.2)
        
        # 🔑 关键：边权重乘入注意力 logits
        if edge_attr is not None:
            # edge_attr: [E, 1] → [E, heads]
            edge_weight = edge_attr.squeeze(-1).unsqueeze(-1).expand_as(alpha)
            alpha = alpha * edge_weight
        
        # Softmax 归一化
        alpha = softmax(alpha, index)
        alpha = F.dropout(alpha, p=self.dropout, training=self.training)
        
        return x_j * alpha.unsqueeze(-1)


# ═══════════════════════════════════════════════════════════════════════════
# 主模型：MOYAN TKG-GAT
# ═══════════════════════════════════════════════════════════════════════════

class MOYAN_TKG_GAT(nn.Module):
    """
    MOYAN 时空知识图谱的 GAT 模型（工业级版本）
    
    架构：
    1. 投影层：将不同类型节点的特征统一到 hidden_dim
    2. 两层 GAT：消息传递与特征聚合（边权重参与计算）
    3. 三个任务头：Reaper / Oracle / StateMachine
    """
    
    # 节点原始特征维度（注意：EMBED_DIM 由嵌入提供商决定）
    # 建议默认与 Memory 配置对齐：modules/memory/config/memory.config.yaml:18（当前 1536）
    EMBED_DIM = 1536
    NODE_RAW_DIMS = {
        'Event': EMBED_DIM + 32,
        'UtteranceEvidence': EMBED_DIM,
        'Entity': EMBED_DIM + 16,
        'Knowledge': EMBED_DIM + 8,
        'TimeSlice': 68,
        'MediaSegment': 9,
    }
    
    # 训练视图边类型（推荐 Phase 0：Event-centric，只保留 dst_type=Event 的边）
    # - 存储边里很多是 Event 的“出边”，训练必须用反向边把信息送回 Event（见 1.2.1）。
    EDGE_TYPES = [
        # 时序链（双向）
        ('Event', 'NEXT_EVENT', 'Event'),
        ('Event', 'NEXT_EVENT_REV', 'Event'),
        # 证据 → 事件（反向边：SUPPORTED_BY_REV）
        ('UtteranceEvidence', 'SUPPORTED_BY_REV', 'Event'),
        # 实体 → 事件（反向边：INVOLVES_REV）
        ('Entity', 'INVOLVES_REV', 'Event'),
        # session/window 锚点
        ('TimeSlice', 'COVERS_EVENT', 'Event'),
        # 语义事实绑定（本来就是入边）
        ('Knowledge', 'DERIVED_FROM', 'Event'),
    ]
    
    def __init__(
        self,
        hidden_channels: int = 256,
        num_heads: int = 4,
        dropout: float = 0.1,
    ):
        super().__init__()
        
        # ═══════════════════════════════════════════════════════
        # 🔑 投影层：将各类节点特征统一到 hidden_dim
        # ═══════════════════════════════════════════════════════
        self.node_projections = nn.ModuleDict({
            node_type: nn.Linear(dim, hidden_channels)
            for node_type, dim in self.NODE_RAW_DIMS.items()
        })
        
        # ═══════════════════════════════════════════════════════
        # 第一层 GAT（使用自定义的带边权重版本）
        # ═══════════════════════════════════════════════════════
        self.conv1 = HeteroConv({
            edge_type: WeightedGATConv(
                hidden_channels, hidden_channels, heads=num_heads, dropout=dropout
            )
            for edge_type in self.EDGE_TYPES
        }, aggr='mean')
        
        # ═══════════════════════════════════════════════════════
        # 第二层 GAT
        # ═══════════════════════════════════════════════════════
        self.conv2 = HeteroConv({
            edge_type: WeightedGATConv(
                hidden_channels * num_heads, hidden_channels, heads=1, dropout=dropout
            )
            for edge_type in self.EDGE_TYPES
        }, aggr='mean')
        
        # ═══════════════════════════════════════════════════════
        # 任务头
        # ═══════════════════════════════════════════════════════
        
        # Reaper：预测节点保留价值
        self.reaper_head = nn.Sequential(
            nn.Linear(hidden_channels, 64),
            nn.ReLU(),
            nn.Dropout(dropout),
            nn.Linear(64, 1),
            nn.Sigmoid()
        )
        
        # Oracle：预测链接概率
        self.oracle_head = nn.Sequential(
            nn.Linear(hidden_channels * 2, 128),
            nn.ReLU(),
            nn.Dropout(dropout),
            nn.Linear(128, 1),
            nn.Sigmoid()
        )
        
        # StateMachine：生成状态向量
        self.state_head = nn.Sequential(
            nn.Linear(hidden_channels, 128),
            nn.ReLU(),
            nn.Linear(128, 64),
        )
        
    def forward(self, x_dict: Dict[str, torch.Tensor], 
                edge_index_dict: Dict[Tuple, torch.Tensor],
                edge_attr_dict: Optional[Dict[Tuple, torch.Tensor]] = None) -> Dict[str, torch.Tensor]:
        """
        前向传播
        
        参数:
            x_dict: 各类型节点的原始特征
            edge_index_dict: 各类型边的连接
            edge_attr_dict: 各类型边的权重（confidence）
        """
        # 1. 投影到统一维度
        x_dict = {
            node_type: self.node_projections[node_type](x)
            for node_type, x in x_dict.items()
            if node_type in self.node_projections
        }
        
        # 2. 第一层 GAT（只更新 dst_type 出现的节点；其余节点保持投影后的静态特征）
        out1 = self.conv1(x_dict, edge_index_dict, edge_attr_dict)
        out1 = {key: F.elu(x) for key, x in out1.items()}
        x_dict.update(out1)
        
        # 3. 第二层 GAT
        out2 = self.conv2(x_dict, edge_index_dict, edge_attr_dict)
        x_dict.update(out2)
        
        return x_dict
    
    def predict_ttl(self, event_embeddings: torch.Tensor) -> torch.Tensor:
        """Reaper: 预测节点保留价值分数 [0, 1]"""
        return self.reaper_head(event_embeddings).squeeze(-1)
    
    def predict_next_event(self, src_embed: torch.Tensor, dst_embed: torch.Tensor) -> torch.Tensor:
        """Oracle: 预测链接概率 [0, 1]"""
        pair_embed = torch.cat([src_embed, dst_embed], dim=-1)
        return self.oracle_head(pair_embed).squeeze(-1)
    
    def get_state_vector(self, event_embeddings: torch.Tensor) -> torch.Tensor:
        """StateMachine: 获取 64 维状态向量"""
        return self.state_head(event_embeddings)
```

### 2.4 模型参数量估算

让我们算一下这个模型有多大：

| 组件 | 参数计算 | 数量 |
|-----|---------|-----|
| node_projections (6类节点) | Σ(raw_dim×256 + 256)（EMBED_DIM=1536）≈ | 1.6M |
| conv1 (6种边 × WeightedGATConv, heads=4) | 6 × (256×256×4 + 4×(2×256)) ≈ | 1.6M |
| conv2 (6种边 × WeightedGATConv, heads=1) | 6 × (1024×256 + 1×(2×256)) ≈ | 1.6M |
| 三个任务头 | reaper/oracle/state ≈ | 0.12M |
| **总计** | | **~4.9M** |

**结论**：在 `EMBED_DIM=1536, hidden=256, heads=4, EDGE_TYPES=6` 的 Phase 0 配置下，模型约 **4.9M 参数**（fp32 约 19MB）。仍然是“非常小”的模型，适合近线训练与频繁迭代。

---

## 3. 三大任务的自监督训练策略

### 3.1 什么是"自监督"？

在传统机器学习中，你需要人工标注数据（如"这张图片是猫"）。但自监督学习的核心思想是：**让数据自己产生标签**。

| 任务 | 传统监督（需人工标注） | 自监督（数据自带标签） |
|-----|---------------------|---------------------|
| Reaper | "这个节点重要/不重要" ❌ 太贵 | "这个节点之后有没有被访问过" ✅ 日志里有 |
| Oracle | "下一个事件是X" ❌ 难定义 | "A事件后面确实发生了B事件" ✅ 图里有边 |
| StateMachine | "当前状态是X" ❌ 状态难定义 | "相似时间段的事件应该聚在一起" ✅ 自然聚类 |

### 3.2 任务一：The Reaper（死神）—— 动态 TTL 与图治理

**目标**：预测哪些节点在未来会被"访问"（检索/引用），从而决定保留还是清除。

> ⚠️ **系统性风险警告：反馈回路 (Feedback Loop)**
>
> Reaper 的监督信号是"未来访问"，但"访问"本身受检索策略、重排策略、甚至 Oracle 推荐影响。
> 一旦模型参与决策，**标签会被模型自己塑形**，导致：
> - **马太效应**：越被推荐越被访问 → 越高分 → 越被保留 → 越被推荐...
> - **冷门消亡**：冷启动节点永远低分 → 早删 → 永远学不到其价值
>
> 必须引入以下机制来打破闭环：

#### 3.2.1 监督信号的构造（带反馈回路对抗）

```python
import math
import random
import time
from typing import Dict, Set, Tuple, Optional
import torch

def create_reaper_labels_v2(
    node_ids: list[str],            # 需要打分的节点 ID（通常是 Event）
    t_ref_s: torch.Tensor,          # [N] 参考时间（秒）：优先 last_accessed_at，否则用 t_abs_start
    importance: torch.Tensor,       # [N] 重要性（来自 Provenanced.importance，缺省 0.5）
    access_count_by_id: Dict[str, int],  # 未来窗口的访问次数（可先用 0/1）
    retrieved_but_ignored: Optional[Set[str]] = None,  # 被召回但未被采纳（负信号）
    cold_start_window_s: float = 86400,  # 冷启动保护窗口
    exploration_rate: float = 0.1,       # 探索性保留比例
    now_s: Optional[float] = None,
) -> Tuple[torch.Tensor, torch.Tensor]:
    """
    构造 Reaper 任务的标签（V2：对抗反馈回路）
    
    改进点：
    1. 引入"语义价值"辅助目标（importance）
    2. 引入"负样本"（被召回但被忽略）
    3. 冷启动保护：新节点不参与训练
    4. 探索性保留：随机保留部分低分节点
    """
    n = len(node_ids)
    labels = torch.full((n,), 0.5, dtype=torch.float32)
    masks = torch.ones((n,), dtype=torch.bool)  # True = 参与训练，False = 跳过

    now = float(now_s) if now_s is not None else time.time()
    retrieved_but_ignored = retrieved_but_ignored or set()

    for i, node_id in enumerate(node_ids):
        ref = float(t_ref_s[i].item()) if i < int(t_ref_s.numel()) else 0.0
        if ref <= 0:
            masks[i] = False
            continue
        node_age = now - ref
        
        # 🔑 冷启动保护：新节点不参与训练（只收集数据）
        if node_age < cold_start_window_s:
            masks[i] = False  # 不参与损失计算
            continue
        
        # 访问信号
        access_count = int(access_count_by_id.get(node_id, 0) or 0)
        access_score = 1 - math.exp(-access_count * 0.5)
        
        # 🔑 语义价值信号（优先用图内 importance，缺省 0.5）
        importance_score = float(importance[i].item()) if i < int(importance.numel()) else 0.5
        
        # 🔑 负样本惩罚（被召回但被忽略 = 低价值信号）
        if node_id in retrieved_but_ignored:
            penalty = 0.3
        else:
            penalty = 0.0
        
        # 综合标签
        combined_label = 0.6 * access_score + 0.3 * importance_score - penalty
        combined_label = max(0.0, min(1.0, combined_label))
        
        # 🔑 探索性保留：随机提升部分低分节点的标签
        if combined_label < 0.3 and random.random() < exploration_rate:
            combined_label = 0.5  # 中性化，避免过早删除
        
        labels[i] = float(combined_label)
    
    return labels, masks
```

#### 3.2.2 训练流程图解（含反馈回路对抗）

```
┌─────────────────────────────────────────────────────────────────────────┐
│                    Reaper 训练流程 (V2)                                  │
├─────────────────────────────────────────────────────────────────────────┤
│                                                                         │
│   ┌─────────────┐   ┌─────────────┐   ┌─────────────┐                   │
│   │ Access Log  │   │ Importance  │   │ Ignored Set │                   │
│   │ (访问日志)   │   │ (用户标记)   │   │ (被忽略集)  │                   │
│   └──────┬──────┘   └──────┬──────┘   └──────┬──────┘                   │
│          │                 │                 │                          │
│          └────────────┬────┴─────────────────┘                          │
│                       ▼                                                 │
│              ┌────────────────┐                                         │
│              │  Multi-Signal  │  ← 综合三类信号                          │
│              │  Label Factory │                                         │
│              └───────┬────────┘                                         │
│                      │                                                  │
│   ┌──────────────────┼──────────────────┐                               │
│   │                  │                  │                               │
│   ▼                  ▼                  ▼                               │
│ [冷启动节点]      [正常节点]        [探索节点]                            │
│  mask=False       mask=True       label boosted                        │
│                                                                         │
│                      │                                                  │
│                      ▼                                                  │
│               Masked BCE Loss                                           │
│                      │                                                  │
│                      ▼                                                  │
│               反向传播更新                                               │
└─────────────────────────────────────────────────────────────────────────┘
```

#### 3.2.3 损失函数设计（带掩码）

```python
import torch
import torch.nn.functional as F

def reaper_loss_v2(
    pred_scores: torch.Tensor,      # 模型预测的保留分数 [N]
    labels: torch.Tensor,           # 综合标签 [N]
    masks: torch.Tensor,            # 是否参与训练 [N]
    node_ages: torch.Tensor,        # 节点年龄（秒）[N]
    importance: torch.Tensor,       # 节点初始重要性 [N]
) -> torch.Tensor:
    """
    Reaper 的复合损失函数（V2：带掩码）
    """
    # 主损失：二元交叉熵
    bce = F.binary_cross_entropy(pred_scores, labels, reduction='none')
    
    # 年龄权重：老节点权重更高（7天归一化）
    age_weight = 1 + torch.clamp(node_ages / (7 * 86400), 0, 2)
    
    # 重要性权重：重要节点预测错误代价更高
    importance_weight = 1 + importance * 2
    
    # 加权损失
    weighted_loss = bce * age_weight * importance_weight
    
    # 🔑 应用掩码：冷启动节点不参与损失
    masked_loss = weighted_loss * masks.float()
    
    # 只对参与训练的节点求平均
    return masked_loss.sum() / (masks.sum() + 1e-8)
```

#### 3.2.4 推理时如何使用

```python
def reaper_garbage_collection(
    model: MOYAN_TKG_GAT,
    current_graph: HeteroData,
    threshold: float = 0.3,         # 低于此分数的候选清理
    protected_ttl: float = 86400,   # 24小时内的节点不清理
) -> List[str]:
    """
    Reaper 垃圾回收：返回建议清理的节点 ID 列表
    """
    model.eval()
    with torch.no_grad():
        # 1. GAT 编码
        edge_attr_dict = {k: current_graph[k].edge_attr for k in current_graph.edge_types}
        embeddings = model(current_graph.x_dict, current_graph.edge_index_dict, edge_attr_dict)
        event_embeds = embeddings['Event']
        
        # 2. 预测保留分数
        retain_scores = model.predict_ttl(event_embeds)
        
        # 3. 筛选候选清理节点
        candidates = []
        current_time = time.time()
        
        for i, (score, node_id) in enumerate(zip(retain_scores, current_graph['Event'].node_ids)):
            # 跳过受保护的新节点
            t_ref = float(current_graph['Event'].t_ref_s[i].item()) if "t_ref_s" in current_graph["Event"] else 0.0
            node_age = current_time - t_ref if t_ref > 0 else protected_ttl + 1
            if node_age < protected_ttl:
                continue
            
            # 低分节点加入清理队列
            if float(score.item()) < threshold:
                candidates.append({
                    'node_id': node_id,
                    'score': score.item(),
                    'age_hours': node_age / 3600,
                })
        
        # 按分数排序，最低的优先清理
        candidates.sort(key=lambda x: x['score'])
        
        # ⚠️ Never break userspace：这里的“清理”应该落地为 soft TTL / archive，而不是物理删除。
        return candidates
```

---
好的，以下是 **第三部分（第3.3-3.4节 + 第4节）**：

---

### 3.3 任务二：The Oracle（先知）—— 下一事件预测

**目标**：给定当前事件序列，预测下一个可能发生的事件（或 Agent 将调用的 Tool/Action）。

#### 3.3.1 问题建模：链路预测

Oracle 本质上是一个 **链路预测 (Link Prediction)** 问题：

```
已知：Event_A --NEXT_EVENT--> Event_B --NEXT_EVENT--> Event_C
预测：Event_C --NEXT_EVENT--> ???

候选答案：
  - Event_D (打电话)     → 概率 0.7 ✓
  - Event_E (发邮件)     → 概率 0.2
  - Event_F (开会)       → 概率 0.1
```

#### 3.3.2 自监督信号：对比学习（硬负样本策略）

> ⚠️ **效能警告：随机负采样的问题**
>
> 如果负样本是完全随机的，模型只需学会判断"这两个事件是否在同一话题"就能区分正负。
> 这会导致 Oracle 学到的是**话题相似性**，而非**时序逻辑**。
>
> **解决方案**：使用**硬负样本**——时间接近、话题相似、但不是真正后继的事件。

```python
import random
from typing import List, Tuple
import torch

def create_oracle_training_pairs_v2(
    edge_index: torch.Tensor,       # NEXT_EVENT 边 [2, E]
    event_timestamps: torch.Tensor, # 事件时间戳 [N]
    event_session_ids: List[str],   # 事件所属会话 [N]
    num_nodes: int,
    hard_neg_ratio: int = 3,        # 硬负样本比例
    easy_neg_ratio: int = 2,        # 简单负样本比例（保留一些用于对比）
) -> Tuple[torch.Tensor, torch.Tensor, torch.Tensor]:
    """
    构造 Oracle 任务的训练数据（V2：硬负样本策略）
    
    硬负样本定义：
    1. 同一 session 内
    2. 时间差在 5 分钟内
    3. 但不是真正的 NEXT_EVENT 后继
    """
    num_edges = edge_index.size(1)
    
    # 正样本
    pos_src = edge_index[0].tolist()
    pos_dst = edge_index[1].tolist()
    
    existing_edges = set(zip(pos_src, pos_dst))
    
    all_src, all_dst, all_labels = [], [], []
    
    # 添加正样本
    all_src.extend(pos_src)
    all_dst.extend(pos_dst)
    all_labels.extend([1.0] * num_edges)
    
    for src in pos_src:
        src_session = event_session_ids[src]
        src_time = event_timestamps[src].item()
        
        # ═══════════════════════════════════════════════════════
        # 🔑 硬负样本：同 session、时间接近、但非后继
        # ═══════════════════════════════════════════════════════
        hard_candidates = []
        for dst in range(num_nodes):
            if dst == src or (src, dst) in existing_edges:
                continue
            # 同一 session
            if event_session_ids[dst] != src_session:
                continue
            # 时间差在 5 分钟内
            time_diff = abs(event_timestamps[dst].item() - src_time)
            if time_diff < 300:  # 5 分钟
                hard_candidates.append(dst)
        
        # 采样硬负样本
        if hard_candidates:
            sampled = random.sample(hard_candidates, min(hard_neg_ratio, len(hard_candidates)))
            all_src.extend([src] * len(sampled))
            all_dst.extend(sampled)
            all_labels.extend([0.0] * len(sampled))
        
        # ═══════════════════════════════════════════════════════
        # 简单负样本：完全随机（作为基线对比）
        # ═══════════════════════════════════════════════════════
        easy_sampled = 0
        while easy_sampled < easy_neg_ratio:
            fake_dst = random.randint(0, num_nodes - 1)
            if (src, fake_dst) not in existing_edges:
                all_src.append(src)
                all_dst.append(fake_dst)
                all_labels.append(0.0)
                easy_sampled += 1
    
    return (
        torch.tensor(all_src), 
        torch.tensor(all_dst), 
        torch.tensor(all_labels)
    )
```

#### 3.3.3 训练流程图解

```
┌──────────────────────────────────────────────────────────────────┐
│                     Oracle 训练流程                               │
├──────────────────────────────────────────────────────────────────┤
│                                                                  │
│   [当前图 G]                                                      │
│       │                                                          │
│       ▼                                                          │
│   ┌───────┐                                                      │
│   │  GAT  │  ──────▶  所有 Event 的嵌入向量 H                      │
│   │ 编码  │           H = [h_1, h_2, ..., h_N]                    │
│   └───────┘                                                      │
│       │                                                          │
│       ▼                                                          │
│   ┌─────────────────────────────────────────┐                    │
│   │  正样本对 (真实边)      负样本对 (假边)    │                    │
│   │  (A→B): h_A, h_B       (A→X): h_A, h_X   │                    │
│   │  label = 1             label = 0         │                    │
│   └─────────────────────────────────────────┘                    │
│                       │                                          │
│                       ▼                                          │
│               ┌──────────────┐                                   │
│               │  Oracle Head │                                   │
│               │  [h_i; h_j]  │ ──▶ sigmoid ──▶ P(边存在)          │
│               └──────────────┘                                   │
│                       │                                          │
│                       ▼                                          │
│               BCELoss(预测, 标签)                                  │
│                       │                                          │
│                       ▼                                          │
│                 反向传播更新                                       │
└──────────────────────────────────────────────────────────────────┘
```

#### 3.3.4 推理：预测下一个事件

```python
def oracle_predict_next_events(
    model: MOYAN_TKG_GAT,
    current_graph: HeteroData,
    current_event_id: str,          # 当前事件
    candidate_pool: List[str],      # 候选下一事件池
    top_k: int = 5,
) -> List[Dict]:
    """
    Oracle 预测：给定当前事件，返回最可能的下 k 个事件
    """
    model.eval()
    with torch.no_grad():
        # 1. 获取所有事件嵌入
        edge_attr_dict = {k: current_graph[k].edge_attr for k in current_graph.edge_types}
        embeddings = model(current_graph.x_dict, current_graph.edge_index_dict, edge_attr_dict)
        event_embeds = embeddings['Event']

        node_id_to_idx = {nid: i for i, nid in enumerate(current_graph["Event"].node_ids)}
        
        # 2. 获取当前事件的嵌入
        current_idx = node_id_to_idx[current_event_id]
        current_embed = event_embeds[current_idx]  # [hidden_dim]
        
        # 3. 计算与所有候选的链接概率
        results = []
        for candidate_id in candidate_pool:
            cand_idx = node_id_to_idx[candidate_id]
            cand_embed = event_embeds[cand_idx]
            
            # Oracle Head 预测
            prob = model.predict_next_event(
                current_embed.unsqueeze(0), 
                cand_embed.unsqueeze(0)
            )
            
            results.append({
                'event_id': candidate_id,
                'summary': (current_graph['Event'].summaries[cand_idx] if "summaries" in current_graph["Event"] else ""),
                'probability': prob.item(),
            })
        
        # 4. 按概率排序
        results.sort(key=lambda x: x['probability'], reverse=True)
        
        return results[:top_k]
```

#### 3.3.5 实际应用场景

```
用户对话历史：
  Event_1: "用户询问天气"
  Event_2: "Agent 调用 weather_tool"
  Event_3: "Agent 返回天气信息"
  Event_4: "用户说要出门"
  Event_5: [???]

Oracle 预测 Top-3:
  1. "Agent 调用 traffic_tool" (概率 0.72) ← 推荐
  2. "Agent 询问目的地"       (概率 0.18)
  3. "用户结束对话"           (概率 0.08)
```

---

### 3.4 任务三：StateMachine（状态机）—— 状态演化聚类

**目标**：追踪用户注意力的变化，将事件序列自动划分为不同的"状态阶段"。

#### 3.4.1 问题建模：时序聚类

这不是传统的分类问题（因为我们不知道有多少种状态），而是一个 **无监督聚类** 问题：

```
时间线：
  ──●──●──●──●──●──●──●──●──●──●──●──●──●──●──●──▶
    └──────┘  └────────────┘  └──────┘  └──────┘
    阶段1:     阶段2:          阶段3:    阶段4:
    闲聊      咨询产品价格      比价决策   下单支付
```

#### 3.4.2 自监督信号：时间连续性 + 阶段边界检测

> ⚠️ **效能警告：纯时间平滑的问题**
>
> 如果只用"时间邻近"作为正样本信号，模型容易学到"所有相邻事件都一样"的退化表示。
> 聚类结果会"看起来很连续"，但无法识别真正的状态阶段边界。
>
> **解决方案**：引入**阶段边界检测信号**——当检测到 Action 类型突变、topic 跳变时，鼓励状态向量产生可分割的间隔。

```python
from typing import List, Tuple
import random
import torch
import torch.nn.functional as F

def create_state_contrastive_pairs_v2(
    action_types: List[str],        # 每个事件的 action 类型
    topic_embeddings: torch.Tensor, # 每个事件的 topic 向量 [N, D]
    window_size: int = 5,
    boundary_threshold: float = 0.5,  # topic 余弦距离阈值
    max_pos_per_anchor: int = 2,      # 每个 anchor 采样几个正样本（控制规模）
) -> Tuple[torch.Tensor, torch.Tensor, torch.Tensor, torch.Tensor]:
    """
    构造状态机任务的对比学习样本（V2：含边界检测，输出对齐的三元组）
    
    改进点：
    1. 检测阶段边界（Action 突变 or Topic 跳变）
    2. 为每个 (anchor, positive) 采样一个 negative，确保三元组长度一致（否则 loss 直接炸）
    3. 返回边界掩码用于后续可视化
    """
    n = len(action_types)
    anchors, positives, negatives = [], [], []
    boundary_mask = torch.zeros(n, dtype=torch.bool)  # True = 是阶段边界
    
    # ═══════════════════════════════════════════════════════
    # 🔑 检测阶段边界
    # ═══════════════════════════════════════════════════════
    topic_norm = F.normalize(topic_embeddings, dim=-1)
    
    for i in range(1, n):
        # 条件 1：Action 类型突变
        action_changed = action_types[i] != action_types[i-1]
        
        # 条件 2：Topic 向量余弦距离超过阈值
        topic_sim = (topic_norm[i] * topic_norm[i-1]).sum().item()
        topic_jumped = topic_sim < (1 - boundary_threshold)
        
        if action_changed or topic_jumped:
            boundary_mask[i] = True
    
    # ═══════════════════════════════════════════════════════
    # 构造对比样本
    # ═══════════════════════════════════════════════════════
    for i in range(n):
        # 正样本候选：时间窗口内且不跨越边界
        pos_candidates = []
        for j in range(max(0, i - window_size), min(n, i + window_size + 1)):
            if i == j:
                continue
            has_boundary = boundary_mask[min(i, j) + 1 : max(i, j) + 1].any()
            if not has_boundary:
                pos_candidates.append(j)
        if not pos_candidates:
            continue

        # 负样本候选：优先用“边界两侧的邻居”做硬负；否则退化到远处采样
        hard_neg_candidates: list[int] = []
        # 边界在 i 和 i+1 之间（boundary_mask 标在右侧）
        if i + 1 < n and boundary_mask[i + 1]:
            hard_neg_candidates.append(i + 1)
        # 边界在 i-1 和 i 之间
        if i > 0 and boundary_mask[i]:
            hard_neg_candidates.append(i - 1)

        far_neg_candidates = (
            list(range(0, max(0, i - 3 * window_size)))
            + list(range(min(n, i + 3 * window_size + 1), n))
        )
        neg_candidates = hard_neg_candidates or far_neg_candidates
        neg_candidates = [k for k in neg_candidates if k != i]
        if not neg_candidates:
            continue

        for j in random.sample(pos_candidates, min(max_pos_per_anchor, len(pos_candidates))):
            k = random.choice(neg_candidates)
            if k == j:
                continue
            anchors.append(i)
            positives.append(j)
            negatives.append(k)
    
    return (
        torch.tensor(anchors, dtype=torch.long), 
        torch.tensor(positives, dtype=torch.long), 
        torch.tensor(negatives, dtype=torch.long),
        boundary_mask
    )
```

#### 3.4.3 损失函数：对比损失 + 平滑性 + 边界分离

```python
import torch
import torch.nn.functional as F

def state_machine_loss_v2(
    state_vectors: torch.Tensor,    # [N, 64] 状态向量
    anchors: torch.Tensor,
    positives: torch.Tensor,
    negatives: torch.Tensor,
    boundary_mask: torch.Tensor,    # [N] 边界位置
    temperature: float = 0.1,
    boundary_margin: float = 0.5,   # 边界两侧的最小距离
) -> torch.Tensor:
    """
    状态机的复合损失函数（V2：含边界分离）
    
    改进点：
    1. 对比损失：近处相似
    2. 平滑性损失：非边界处平滑
    3. 🔑 边界分离损失：边界处要有足够的间隔
    """
    state_norm = F.normalize(state_vectors, dim=-1)
    
    # 1. 对比损失 (InfoNCE)
    if anchors.numel() == 0:
        contrastive_loss = 0.0
    else:
        anchor_vecs = state_norm[anchors]
        pos_vecs = state_norm[positives]
        neg_vecs = state_norm[negatives]
        
        pos_sim = (anchor_vecs * pos_vecs).sum(dim=-1) / temperature
        neg_sim = (anchor_vecs * neg_vecs).sum(dim=-1) / temperature
        
        contrastive_loss = -torch.log(
            torch.exp(pos_sim) / (torch.exp(pos_sim) + torch.exp(neg_sim))
        ).mean()
    
    # 2. 平滑性损失：非边界处相邻状态应该相似
    diffs = (state_vectors[1:] - state_vectors[:-1]) ** 2
    non_boundary_diffs = diffs[~boundary_mask[1:]]  # 排除边界位置
    smoothness_loss = non_boundary_diffs.mean() if len(non_boundary_diffs) > 0 else 0
    
    # 3. 🔑 边界分离损失：边界处相邻状态应该有足够间隔
    boundary_indices = torch.where(boundary_mask)[0]
    boundary_indices = boundary_indices[boundary_indices > 0]
    if len(boundary_indices) > 0:
        before_boundary = state_norm[boundary_indices - 1]
        after_boundary = state_norm[boundary_indices]
        boundary_sim = (before_boundary * after_boundary).sum(dim=-1)
        # 如果相似度太高，惩罚
        separation_loss = F.relu(boundary_sim - (1 - boundary_margin)).mean()
    else:
        separation_loss = 0
    
    return contrastive_loss + 0.1 * smoothness_loss + 0.2 * separation_loss
```

#### 3.4.4 状态阶段发现（聚类）

```python
from sklearn.cluster import DBSCAN
import numpy as np

def discover_state_phases(
    model: MOYAN_TKG_GAT,
    current_graph: HeteroData,
    eps: float = 0.3,               # DBSCAN 邻域半径
    min_samples: int = 3,           # 最小簇大小
) -> List[Dict]:
    """
    状态阶段发现：自动将事件序列聚类为不同阶段
    
    返回每个阶段的信息
    """
    model.eval()
    with torch.no_grad():
        # 1. 获取所有事件的状态向量
        edge_attr_dict = {k: current_graph[k].edge_attr for k in current_graph.edge_types}
        embeddings = model(current_graph.x_dict, current_graph.edge_index_dict, edge_attr_dict)
        event_embeds = embeddings['Event']
        state_vectors = model.get_state_vector(event_embeds)  # [N, 64]
        
        # 2. 使用 DBSCAN 聚类（自动发现簇数量）
        state_np = state_vectors.cpu().numpy()
        clustering = DBSCAN(eps=eps, min_samples=min_samples, metric='cosine')
        labels = clustering.fit_predict(state_np)
        
        # 3. 整理阶段信息
        phases = []
        for cluster_id in set(labels):
            if cluster_id == -1:  # 噪声点
                continue
            
            mask = labels == cluster_id
            phase_indices = np.where(mask)[0]
            
            # 按时间排序
            phase_events = sorted([
                {
                    'idx': int(idx),
                    'event_id': current_graph['Event'].node_ids[idx],
                    'summary': (current_graph['Event'].summaries[idx] if "summaries" in current_graph["Event"] else ""),
                    'timestamp': (
                        float(current_graph['Event'].timestamps[idx].item())
                        if "timestamps" in current_graph["Event"]
                        else float(idx)
                    ),
                }
                for idx in phase_indices
            ], key=lambda x: x['timestamp'])
            
            phases.append({
                'phase_id': cluster_id,
                'start_time': phase_events[0]['timestamp'],
                'end_time': phase_events[-1]['timestamp'],
                'event_count': len(phase_events),
                'events': phase_events,
                'centroid': state_np[mask].mean(axis=0).tolist(),  # 阶段中心向量
            })
        
        # 按开始时间排序
        phases.sort(key=lambda x: x['start_time'])
        
        return phases
```

#### 3.4.5 可视化状态演化

```python
import matplotlib.pyplot as plt
from sklearn.manifold import TSNE

def visualize_state_evolution(phases: List[Dict], state_vectors: np.ndarray):
    """
    将64维状态向量降到2维进行可视化
    """
    # t-SNE 降维
    tsne = TSNE(n_components=2, random_state=42)
    coords_2d = tsne.fit_transform(state_vectors)
    
    plt.figure(figsize=(12, 8))
    
    # 按阶段着色
    colors = plt.cm.tab10(np.linspace(0, 1, len(phases)))
    
    for phase, color in zip(phases, colors):
        phase_indices = [e['idx'] for e in phase['events']]
        plt.scatter(
            coords_2d[phase_indices, 0],
            coords_2d[phase_indices, 1],
            c=[color],
            label=f"阶段 {phase['phase_id']}: {phase['event_count']} 事件",
            alpha=0.7,
        )
        
        # 用箭头连接时间顺序
        for i in range(len(phase_indices) - 1):
            curr, next_ = phase_indices[i], phase_indices[i + 1]
            plt.annotate(
                '', xy=coords_2d[next_], xytext=coords_2d[curr],
                arrowprops=dict(arrowstyle='->', color=color, alpha=0.3)
            )
    
    plt.legend()
    plt.title("用户状态演化轨迹")
    plt.xlabel("维度 1")
    plt.ylabel("维度 2")
    plt.show()
```

---

## 4. 完整训练流程与资源估算

### 4.1 训练循环代码

```python
import time
import torch
import torch.nn.functional as F
from torch.optim import AdamW
from torch.optim.lr_scheduler import CosineAnnealingLR
from typing import List, Dict, Optional
from torch_geometric.data import HeteroData

TIME_ENC_DIM = 32  # 与 build_hetero_graph 里的 temporal_encoding(dim=32) 对齐


def _edge_attr_dict(g: HeteroData) -> dict:
    # HeteroConv 需要 edge_attr_dict 与 edge_index_dict 对齐
    return {k: g[k].edge_attr for k in g.edge_types}


def _event_session_ids(g: HeteroData) -> list[str]:
    # 由 (TimeSlice -> Event) 的 COVERS_EVENT 边导出 session id（TimeSlice.node_id 视为 session）
    n = g["Event"].x.size(0)
    session_ids = ["unknown"] * n
    edge = g[("TimeSlice", "COVERS_EVENT", "Event")].edge_index
    for ts_idx, ev_idx in zip(edge[0].tolist(), edge[1].tolist()):
        if 0 <= ev_idx < n and 0 <= ts_idx < len(g["TimeSlice"].node_ids):
            session_ids[ev_idx] = g["TimeSlice"].node_ids[ts_idx]
    return session_ids

def train_moyan_gat(
    model: MOYAN_TKG_GAT,
    train_graphs: List[HeteroData],     # 多个时间快照
    access_logs: List[Dict[str, int]],  # 对应的访问日志：node_id -> future_window_access_count
    retrieved_but_ignored_logs: Optional[List[set[str]]] = None,  # 可选：负信号集合
    epochs: int = 100,
    lr: float = 1e-3,
    device: str = 'cuda',
):
    """
    三任务联合训练
    """
    model = model.to(device)
    optimizer = AdamW(model.parameters(), lr=lr, weight_decay=0.01)
    scheduler = CosineAnnealingLR(optimizer, T_max=epochs)
    
    for epoch in range(epochs):
        model.train()
        total_loss = 0
        
        ignored_iter = retrieved_but_ignored_logs or [set() for _ in train_graphs]
        for graph, access_log, ignored_set in zip(train_graphs, access_logs, ignored_iter):
            # 先在 CPU 上准备标签/采样（避免在 GPU 上 .item() 造成同步开销）
            node_ids = list(graph["Event"].node_ids)
            if not node_ids:
                continue
            t_ref_s_cpu = graph["Event"].t_ref_s.detach().cpu()
            importance_cpu = graph["Event"].importance.detach().cpu()
            event_ts_cpu = (
                graph["Event"].timestamps.detach().cpu()
                if "timestamps" in graph["Event"]
                else t_ref_s_cpu
            )
            event_session_ids = _event_session_ids(graph)
            action_types = (
                list(graph["Event"].actions)
                if "actions" in graph["Event"]
                else ["unknown"] * int(graph["Event"].x.size(0))
            )
            embed_dim = int(graph["Event"].x.size(1) - TIME_ENC_DIM)
            topic_embeddings_cpu = graph["Event"].x[:, :embed_dim].detach().cpu()

            labels, masks = create_reaper_labels_v2(
                node_ids=node_ids,
                t_ref_s=t_ref_s_cpu,
                importance=importance_cpu,
                access_count_by_id=access_log,
                retrieved_but_ignored=set(ignored_set),
            )
            src, dst, oracle_labels = create_oracle_training_pairs_v2(
                graph[("Event", "NEXT_EVENT", "Event")].edge_index.detach().cpu(),
                event_timestamps=event_ts_cpu,
                event_session_ids=event_session_ids,
                num_nodes=int(graph["Event"].x.size(0)),
            )
            anchors, positives, negatives, boundary_mask = create_state_contrastive_pairs_v2(
                action_types=action_types,
                topic_embeddings=topic_embeddings_cpu,
            )

            # 准备完成后再搬到 GPU
            graph = graph.to(device)
            optimizer.zero_grad()
            
            # ═══════════════════════════════════════════
            # 1. GAT 前向传播（共享骨干）
            # ═══════════════════════════════════════════
            embeddings = model(graph.x_dict, graph.edge_index_dict, _edge_attr_dict(graph))
            event_embeds = embeddings['Event']
            
            # ═══════════════════════════════════════════
            # 2. Reaper 任务损失
            # ═══════════════════════════════════════════
            reaper_pred = model.predict_ttl(event_embeds)
            now_s = float(time.time())
            t0 = graph["Event"].timestamps if "timestamps" in graph["Event"] else graph["Event"].t_ref_s
            node_ages = torch.clamp(torch.tensor(now_s, device=device) - t0, min=0.0)
            loss_reaper = reaper_loss_v2(
                pred_scores=reaper_pred,
                labels=labels.to(device),
                masks=masks.to(device),
                node_ages=node_ages,
                importance=graph["Event"].importance.to(device),
            )
            
            # ═══════════════════════════════════════════
            # 3. Oracle 任务损失
            # ═══════════════════════════════════════════
            if oracle_labels.numel() == 0:
                loss_oracle = 0.0
            else:
                oracle_pred = model.predict_next_event(
                    event_embeds[src.to(device)],
                    event_embeds[dst.to(device)],
                )
                loss_oracle = F.binary_cross_entropy(oracle_pred, oracle_labels.to(device))
            
            # ═══════════════════════════════════════════
            # 4. StateMachine 任务损失
            # ═══════════════════════════════════════════
            state_vectors = model.get_state_vector(event_embeds)
            loss_state = state_machine_loss_v2(
                state_vectors,
                anchors.to(device),
                positives.to(device),
                negatives.to(device),
                boundary_mask.to(device),
            )
            
            # ═══════════════════════════════════════════
            # 5. 联合损失（可调权重）
            # ═══════════════════════════════════════════
            loss = loss_reaper + loss_oracle + 0.5 * loss_state
            
            loss.backward()
            torch.nn.utils.clip_grad_norm_(model.parameters(), max_norm=1.0)
            optimizer.step()
            
            total_loss += loss.item()
        
        scheduler.step()
        
        if (epoch + 1) % 10 == 0:
            print(f"Epoch {epoch+1}/{epochs}, Loss: {total_loss:.4f}")
    
    return model
```

### 4.2 资源需求估算

| 场景 | 节点数 | 边数 | 显存需求 | 训练时间 (100 epochs) |
|-----|-------|-----|---------|---------------------|
| 小型 (1天对话) | 1K | 5K | ~2 GB | ~5 分钟 |
| 中型 (1周活跃用户) | 10K | 50K | ~4 GB | ~30 分钟 |
| 大型 (1月全量数据) | 100K | 500K | ~12 GB | ~3 小时 |
| 超大型 (持续增长) | 1M+ | 5M+ | 需采样 | 需分布式 |

### 4.3 硬件配置建议

| 配置 | 适用场景 | 估计成本 |
|-----|---------|---------|
| **入门** RTX 3060 12GB | 小型开发测试 | ¥2,500 |
| **推荐** RTX 4090 24GB | 中大型生产训练 | ¥14,000 |
| **云端** A100 40GB | 超大规模/多租户 | ¥30/小时 |

### 4.4 生产部署建议

```yaml
# 推荐的训练调度配置
training:
  schedule: "0 3 * * *"           # 每天凌晨3点
  
  data:
    snapshot_window: "24h"        # 每24小时一个快照
    max_snapshots: 7              # 保留7天数据
    
  model:
    checkpoint_dir: "/models/gat/"
    save_best: true
    early_stopping_patience: 10
    
  resources:
    gpu_memory_limit: "20GB"
    batch_size: 1                 # 全图训练
    num_workers: 4
    
  tasks:
    reaper:
      enabled: true
      weight: 1.0
      threshold: 0.3              # 推理时的清理阈值
      
    oracle:
      enabled: true
      weight: 1.0
      neg_ratio: 5
      
    state_machine:
      enabled: true
      weight: 0.5
      window_size: 5
```

---

## 5. 快速开始 Checklist

- [ ] **环境准备**
  - [ ] 安装 PyTorch >= 2.0
  - [ ] 安装 PyG: `uv add torch-geometric`（本项目依赖管理统一用 `uv`，不要直接用 `pip`）
  - [ ] 确认 CUDA 可用: `torch.cuda.is_available()`

- [ ] **数据准备**
  - [ ] 从 Neo4j 导出 TKG 快照
  - [ ] 使用 LLM 生成节点嵌入 (可离线)
  - [ ] 收集 `last_accessed_at` 访问日志
  - [ ] 收集 `retrieved_but_ignored` 负样本集合

- [ ] **模型训练**
  - [ ] 初始化 `MOYAN_TKG_GAT` 模型
  - [ ] 运行 `train_moyan_gat()` 训练循环
  - [ ] 保存最佳 checkpoint

- [ ] **任务部署**
  - [ ] Reaper: 定时运行垃圾回收
  - [ ] Oracle: 集成到 Agent 决策流程
  - [ ] StateMachine: 接入状态监控面板

---

## 6. 方案评价与进一步思考

### 6.1 战略评价：三大任务对图治理的价值定位

| 任务 | 战略价值 | 核心优势 | 主要风险 |
|------|---------|---------|---------|
| **Reaper** | ⭐⭐⭐⭐⭐ | 从"规则治理"升级为"可学习治理"，自适应不同用户/domain 的使用模式 | 反馈回路导致马太效应 |
| **Oracle** | ⭐⭐⭐⭐ | 将图表征直接服务于决策，实现"预测式 Agent" | 时间泄漏导致评估虚高 |
| **StateMachine** | ⭐⭐⭐ | 提供状态感知能力，可指导阶段性记忆压缩 | 信号弱导致退化为时间平滑器 |

**综合判断**：
- 这套方案的**核心价值**在于：让图治理从"静态规则"变成"动态学习"。Reaper 不再是"超过 7 天就删"，而是"预测未来价值决定保留"。
- 三任务共享 GAT backbone 是正确的设计——它们都需要理解图的拓扑结构和时序逻辑，共享表征可以相互增强。
- **最大的战略风险**是 Reaper 的反馈回路。如果不加控制，系统会陷入"热门越热、冷门越冷"的恶性循环。

### 6.2 技术评价：V2 版本的改进要点

| 问题类别 | V1 版本缺陷 | V2 版本修正 |
|---------|-----------|-----------|
| **工程硬伤** | Schema 不对齐、维度不统一 | 与 `modules/memory/domain/dialog_tkg_graph_v1.py` 精确对齐 + 投影层 |
| **模型效能** | 边权重被忽略、负采样太简单 | `WeightedGATConv` + 硬负样本策略 |
| **系统风险** | Reaper 反馈回路 | 冷启动保护 + 探索性保留 + 多信号融合 |
| **状态退化** | 纯时间平滑 | 阶段边界检测 + 边界分离损失 |

### 6.3 进一步思考：未解决的问题与演进方向

#### 6.3.0 基于当前代码库的“落地前最小 TODO”（不做这些 = 指标虚高/上线翻车）

**A. 训练数据导出（必须有快照，否则全是空话）**
- 当前代码库还缺一个“把 Neo4j 图快照导出成训练样本”的稳定出口：你需要导出 **节点属性 + 边三元组 + edge_attr + layer/kind/time**，再喂给 PyG。
- 现有的 `modules/memory/infra/neo4j_store.py:2343` 提供了 `export_srot()`（只导出边的 (s,r,o,t) 视图），它不足以训练（缺节点文本/属性）。要么扩展它导出节点属性，要么新增 `export_snapshot()` 专用接口。

**B. Reaper 标签数据（访问日志/负信号）**
- 现在 Neo4j 里只有 `last_accessed_at`（通过 `modules/memory/infra/neo4j_store.py:2406` 的 `touch_nodes()` 更新），没有“访问次数/曝光次数/被采纳次数”。  
  这会让 Reaper 只能做粗糙的 0/1 标签，且更容易陷入反馈回路。
- 最小可行做法：在检索链路记录两类日志（可先落到 JSONL/DB/消息队列，不必进 Neo4j）：
  - `retrieved`：被召回的 node_id 列表（曝光）
  - `adopted`：最终被答案/工具决策真正用到的 node_id 列表（被采纳）
  这两者的差集就是文档里提到的 `retrieved_but_ignored` 负信号来源。

**C. Oracle 要从“预测下一 Event 节点”升级到“预测下一步 Action/Tool”**
- 当前对话图里 `NEXT_EVENT` 只连接“已发生的事件”，而 Agent 的下一步通常会产生**新事件**（Tool Call / 追问 / 总结）。  
  所以 NEXT_EVENT 链路预测更适合作为 **表征学习 pretext**，不是最终产品形态。
- 让 Oracle 真正服务决策，你必须让图里可学习到“动作标签”：
  - 最小改造：确保写入时填充 `Event.action`/`Event.event_type`（见 `modules/memory/contracts/graph_models.py:92`）。
  - 进阶改造：引入 `Tool` 节点 + `CALLS_TOOL` 边（或把 tool_name 标准化进 `Event.action`），把 Oracle 变成可评估的分类/排序问题。

**D. StateMachine 的边界信号必须来自真实字段，而不是“脑补”**
- 你现在的对话图构建（`modules/memory/domain/dialog_tkg_graph_v1.py`）并不会自动产生稳定的 `action/type/topic`。  
  所以 StateMachine 的“边界检测”要么来自上游（tool/action 结构化写入），要么来自你能稳定计算的信号（比如事件文本 embedding 的余弦跳变）。

**E. 治理动作必须走“软删除/可回退”，别破坏用户空间**
- 现有 Memory/Graph 已经有治理字段：`ttl / expires_at / memory_strength / forgetting_policy / last_accessed_at`（见 `modules/memory/contracts/graph_models.py:16`），且 GraphService 已用 `memory_strength + last_accessed_at` 做衰减重排（见 `modules/memory/application/graph_service.py:195`）。
- Reaper 的第一版落地建议：只“写回分数/TTL/过期时间”，不做物理删除；并保留回退策略（Never break userspace）。

#### 问题 1：Reaper 的因果推断困境
当前的 Reaper 本质上在做**相关性预测**（"被访问过 → 高价值"），而非**因果推断**（"保留它 → 会带来更多价值"）。

**演进方向**：
- 引入 **反事实评估**：随机保留一批"本该删除"的节点，观察它们是否产生了意外的访问价值。
- 借鉴推荐系统的 **Inverse Propensity Scoring (IPS)**，对"被系统推荐过"的节点进行降权。

#### 问题 2：Oracle 的开放域预测
当前的 Oracle 只能从**已存在的候选池**中预测下一个事件。但在实际场景中，下一个事件可能是**全新的、从未见过的**。

**演进方向**：
- 将 Oracle 改造为**生成式预测**：输出下一个事件的 embedding 向量，再通过最近邻检索或 LLM 解码。
- 结合 **Retrieval-Augmented Generation (RAG)**：预测 + 检索 + 生成。

#### 问题 3：StateMachine 的阶段语义
当前的 StateMachine 只做聚类，不解释"这个阶段是什么"。

**演进方向**：
- 对每个聚类簇的事件做 LLM 摘要，生成阶段标签（如"产品咨询阶段"、"支付决策阶段"）。
- 将阶段标签反馈回 Reaper：同一阶段的记忆可以压缩为一条摘要。

#### 问题 4：多任务训练的目标冲突
三个任务共享 backbone，但目标可能冲突：
- Oracle 追求**可预测性**（频繁模式）
- StateMachine 追求**平滑性**（连续性）
- Reaper 追求**访问相关性**（系统行为）

**演进方向**：
- 采用 **渐进式训练**：先 Oracle + StateMachine 学表征，再加入 Reaper 微调。
- 引入 **动态权重调整**：根据各任务的验证损失自动调整权重（如 Uncertainty Weighting）。

### 6.4 结论

这套 TKG-GAT 自监督学习方案是一个**方向正确、框架完整、但需要工业化改造**的初版设计。

**核心护城河**：
> 当别人的 Memory 系统还是"存了就放着、定时清理"的仓库时，你们的 Memory 系统将是一个**"会自我整理、能预测需求、有状态感知"的知识器官**。

**落地优先级建议**：
1. **先做 Reaper**：它直接服务于成本控制和系统健康度
2. **再做 Oracle**：它直接服务于 Agent 决策质量
3. **最后做 StateMachine**：它是锦上添花的"可解释性"能力

---

*文档版本：V2.1 | 更新日期：2025-12-29 | 审阅：技术顾问*
