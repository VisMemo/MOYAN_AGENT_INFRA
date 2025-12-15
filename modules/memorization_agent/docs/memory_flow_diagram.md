# Memory Flow Diagram

本文档描述了 Memorization Agent 从视频处理到内存写入的完整内存流。

## 内存流总览

```mermaid
flowchart TD
    Start([视频文件输入]) --> Probe[媒体探测<br/>Probe Media]
    Probe --> Slice[切片检测<br/>Shot/Scene Detection]
    Slice --> Vision[视觉提取<br/>Vision Extraction]
    Slice --> Audio[音频提取<br/>Audio Extraction]
    
    Vision --> VG[VideoGraph 构建<br/>构建节点与边]
    Audio --> VG
    
    VG --> Map[映射到 Memory<br/>VideoGraphMapper]
    
    Map --> Entries[MemoryEntry 列表<br/>Episodic/Semantic/Image]
    Map --> Edges[Edge 列表<br/>关系边]
    Map --> Graph[Graph 结构<br/>Segments/Evidences/Entities]
    
    Entries --> Batch[批处理准备<br/>Batch Preparation]
    Edges --> Batch
    
    Batch --> Dedup{去重检查<br/>Deduplication}
    Dedup -->|新条目| Merge[合并决策<br/>Merge Decision]
    Dedup -->|已存在| Update[更新现有<br/>Update Existing]
    
    Merge --> Adapter{Memory Adapter<br/>模式选择}
    Update --> Adapter
    
    Adapter -->|local| Local[本地 Memory Service<br/>Local Mode]
    Adapter -->|http| HTTP[HTTP Memory Service<br/>HTTP Mode]
    
    Local --> WriteLocal[写入向量库<br/>Qdrant/Neo4j]
    HTTP --> WriteHTTP[HTTP POST<br/>with Retry/Circuit Breaker]
    
    WriteLocal --> Version[返回版本号<br/>Version]
    WriteHTTP --> Version
    
    Version --> GraphWrite{Graph 写入<br/>Graph Upsert}
    GraphWrite -->|有内容| GraphAPI[Graph API 调用<br/>Segments/Evidences/Entities]
    GraphWrite -->|无内容| Skip[跳过]
    
    GraphAPI --> Result([完成<br/>返回结果])
    Skip --> Result
    
    style Start fill:#e1f5ff
    style Result fill:#c8e6c9
    style Adapter fill:#fff9c4
    style Dedup fill:#ffccbc
    style GraphWrite fill:#f3e5f5
```

## 详细内存写入流程

```mermaid
sequenceDiagram
    participant Pipeline as Pipeline Steps
    participant Mapper as VideoGraphMapper
    participant Adapter as MemoryAdapter
    participant Service as Memory Service
    participant VectorDB as Vector Store<br/>Qdrant
    participant GraphDB as Graph Store<br/>Neo4j
    
    Pipeline->>Mapper: map(videograph, segments, detections)
    Mapper->>Mapper: 构建 MemoryEntry<br/>(Episodic/Semantic/Image)
    Mapper->>Mapper: 构建 Edge<br/>(temporal_next, appears_in, etc.)
    Mapper->>Mapper: 构建 Graph 结构<br/>(Segments/Evidences/Entities)
    Mapper-->>Pipeline: entries, edges, graph_data
    
    Pipeline->>Adapter: write(entries, edges)
    
    alt Local Mode
        Adapter->>Service: create_service()
        Service->>VectorDB: ensure_collections()
        Adapter->>Service: write(entries, edges)
        Service->>VectorDB: upsert vectors
        Service->>GraphDB: create/update nodes & edges
        Service-->>Adapter: version
    else HTTP Mode
        Adapter->>Adapter: 构建路由头<br/>(X-Tenant-ID, X-Run-ID, X-User-ID)
        Adapter->>Adapter: 生成幂等键<br/>Idempotency-Key
        Adapter->>Service: POST /write<br/>(with retry & circuit breaker)
        Service->>VectorDB: upsert vectors
        Service->>GraphDB: create/update nodes & edges
        Service-->>Adapter: {version, count}
    end
    
    Adapter-->>Pipeline: {version, count}
    
    Pipeline->>Service: graph_upsert_v0(request)
    Service->>GraphDB: upsert graph structure
    Service-->>Pipeline: graph_version
    
    Pipeline->>Pipeline: 记录可观测指标<br/>(latency, counts, errors)
```

## 内存条目类型与关系

```mermaid
graph LR
    subgraph Entry Types
        E1[Episodic<br/>事件记忆<br/>kind=episodic]
        E2[Semantic<br/>语义记忆<br/>kind=semantic]
        E3[Image<br/>图像记忆<br/>kind=image]
    end
    
    subgraph Graph Types
        G1[Segment<br/>媒体段]
        G2[Evidence<br/>证据]
        G3[Entity<br/>实体]
        G4[Event<br/>事件]
        G5[Place<br/>地点]
    end
    
    subgraph Relationships
        R1[temporal_next<br/>时间顺序]
        R2[appears_in<br/>出现在]
        R3[said_by<br/>由...说]
        R4[located_in<br/>位于]
        R5[describes<br/>描述]
        R6[SUMMARIZES<br/>总结]
        R7[INVOLVES<br/>涉及]
        R8[OCCURS_AT<br/>发生在]
    end
    
    E1 --> R1
    E1 --> R2
    E1 --> R3
    E1 --> R4
    E2 --> R5
    
    G2 --> R2
    G3 --> R3
    G4 --> R6
    G4 --> R7
    G4 --> R8
    G1 --> G2
    G2 --> G3
```

## 批处理与去重流程

```mermaid
flowchart TD
    Input[MemoryEntry 列表] --> Batch[分批处理<br/>Batch Processing]
    
    Batch --> Check{检查现有条目<br/>Existing Index}
    
    Check -->|找到匹配| Compare[比较相似度<br/>Similarity Check]
    Check -->|未找到| New[标记为新条目<br/>New Entry]
    
    Compare -->|相似度高| Merge[合并决策<br/>Merge Decision]
    Compare -->|相似度低| New
    
    Merge -->|自动合并| AutoMerge[自动合并<br/>Auto Merge]
    Merge -->|需要确认| Pending[待确认合并<br/>Pending Merge]
    Merge -->|拒绝合并| New
    
    AutoMerge --> Update[更新现有条目<br/>Update Existing]
    New --> Create[创建新条目<br/>Create New]
    Pending --> Create
    
    Update --> Write[写入 Memory]
    Create --> Write
    
    Write --> Result[返回版本号<br/>Version & Count]
    
    style Merge fill:#fff9c4
    style Compare fill:#ffccbc
    style Write fill:#c8e6c9
```

## 路由上下文与多租户

```mermaid
flowchart LR
    Video[视频文件路径] --> Router[路由上下文构建<br/>build_routing_context]
    
    Router --> Cfg[配置规则<br/>routing.rules]
    Cfg --> Domain[memory_domain<br/>根据路径提取]
    Cfg --> Users[user_id<br/>默认+路径追加]
    
    Router --> Tenant[tenant_id<br/>租户标识]
    Router --> RunID[run_id<br/>运行标识]
    Router --> TraceID[trace_id<br/>追踪标识]
    
    Domain --> Headers[路由头<br/>routing_headers]
    Users --> Headers
    Tenant --> Headers
    RunID --> Headers
    
    Headers --> HTTP[X-Tenant-ID<br/>X-Run-ID<br/>X-User-ID]
    
    HTTP --> Memory[Memory Service<br/>多租户隔离]
    
    style Router fill:#e1f5ff
    style Headers fill:#fff9c4
    style Memory fill:#c8e6c9
```

## 异常处理与可靠性

```mermaid
flowchart TD
    Request[写入请求] --> Try[尝试写入]
    
    Try -->|成功| Success[返回版本号]
    Try -->|失败| Retry{重试逻辑<br/>Retry Logic}
    
    Retry -->|可重试| Wait[等待后重试<br/>Exponential Backoff]
    Retry -->|不可重试| Circuit{熔断器检查<br/>Circuit Breaker}
    
    Wait --> Try
    
    Circuit -->|熔断器关闭| Try
    Circuit -->|熔断器开启| Fail[返回错误<br/>Circuit Open]
    
    Try -->|网络错误| Log[记录错误<br/>Structured Logging]
    Try -->|验证错误| Log
    Try -->|服务错误| Log
    
    Log --> Metrics[更新指标<br/>Metrics]
    Metrics --> Alert{告警检查}
    
    Alert -->|超过阈值| Notify[发送告警]
    Alert -->|正常| Continue[继续处理]
    
    style Retry fill:#fff9c4
    style Circuit fill:#ffccbc
    style Log fill:#f3e5f5
    style Success fill:#c8e6c9
```

