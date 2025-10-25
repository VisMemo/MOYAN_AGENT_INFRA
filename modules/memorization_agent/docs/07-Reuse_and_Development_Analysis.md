# 07 - 复用与自研分析

本文档旨在清晰地阐述 `Memorization Agent` 与 `m3-agent` 在技术实现上的关系，明确哪些模块被复用，哪些模块为自研，以便于后续的开发和维护。

## 一、核心思想

`Memorization Agent` 的核心架构思想是：**复用 `m3-agent` 成熟的底层多模态分析算子，并围绕其构建一个全新的、生产级的、可靠的编排与应用层。**

这种策略的优势在于，我们能够利用 `m3-agent` 在视频切片、人脸/声音处理、`VideoGraph` 中间表示等方面的成熟实践，同时又不必受其原有执行流程的限制，可以构建更灵活、更可靠的系统。

## 二、技术框架概览

下图详细展示了自研模块如何编排复用的 `m3-agent` 算子，以及核心的数据流转关系。

```mermaid
graph TD
    subgraph New_Implementation ["自研模块 (New Implementation)"]
        direction TB
        Watcher["File Watcher<br>(监听目录)"]
        Orchestrator["Orchestrator<br>(DAG任务编排)"]
        Mapper["Memory Mapper<br>(VideoGraph -> Memory)"]
        LLM_Adapter["LLM/Embedding Adapter"]
    end

    subgraph Reused_Ops ["复用算子 (from m3-agent)"]
        direction TB
        VideoProc["video_processing.py<br>(抽帧/音频)"]
        FaceProc["face_processing.py<br>(人脸检测/聚类)"]
        VoiceProc["voice_processing.py<br>(声纹/ASR)"]
        VideoGraphObj(VideoGraph Object)
    end

    subgraph Dependencies ["核心依赖"]
        direction TB
        MemoryModule[Memory Module]
        Qdrant[Qdrant]
        Neo4j[Neo4j]
    end

    Watcher -- "新文件" --> Orchestrator
    Orchestrator -- "帧/音频数据" --> VideoProc
    Orchestrator -- "帧数据" --> FaceProc
    Orchestrator -- "音频数据" --> VoiceProc
    Orchestrator -- "LLM请求" --> LLM_Adapter

    VideoProc -- "更新" --> VideoGraphObj
    FaceProc -- "更新" --> VideoGraphObj
    VoiceProc -- "更新" --> VideoGraphObj
    LLM_Adapter -- "语义增强" --> VideoGraphObj

    VideoGraphObj -- "完成的VideoGraph" --> Mapper
    Mapper -- "Memory Entries & Edges" --> MemoryModule
    MemoryModule -- "写入" --> Qdrant & Neo4j

    classDef New_Implementation fill:#D2EAD3,stroke:#333,stroke-width:2px;
    classDef Reused_Ops fill:#E8F0FE,stroke:#333,stroke-width:2px;
    classDef Dependencies fill:#FFE6CC,stroke:#333,stroke-width:2px;
```

## 三、复用模块清单 (Reused from m3-agent)

以下模块被从 `m3-agent` 中拷贝并作为底层的“算子”使用，构成了 `Memorization Agent` 的核心分析能力。

- **视觉/音频算子与中间图谱**
  - `ops/video_processing.py`: 视频探测、帧采样、音频提取等。
  - `ops/face_processing.py` & `ops/src/`: 完整的人脸处理工作流，包括检测、嵌入、聚类和入图。
  - `ops/voice_processing.py`: 端到端的声学处理链路，包括 ASR、说话人分离和声纹嵌入。
  - `ops/videograph.py`: `VideoGraph` 的数据结构定义，作为我们流程中的标准中间表示。

- **辅助工具**
  - `ops/general.py`: 提供了统一的文件存取、命名和衍生品生成工具。
  - `ops/memory_processing.py`: 主要复用了 `parse_video_caption` 等工具，用于解析记忆文本中的实体，为建立图关系提供支持。

## 四、自研模块清单 (New Implementation)

为了达到生产级标准，我们自研了全新的应用和编排层，以实现高可靠性、可观测性和灵活性。

- **目录监听器 (`application/watcher.py`)**
  - **功能**: 实现了高可靠的文件监听机制，包括“稳定性窗口”判断、基于 SHA256 和 inode 的文件去重、以及状态持久化，确保重启后不重复处理。

- **轻编排器 (`application/orchestrator.py`)**
  - **功能**: 构建了基于有向无环图 (DAG) 的任务编排器，支持步骤的并行执行 (如视觉和音频)、独立的重试与退避、以及步骤级的超时控制。
  - **可靠性**: 引入了背压 (Backpressure) 和限速 (Rate Limiting) 机制，防止系统在任务峰值时过载。

- **VideoGraph 到 Memory 的映射器 (`application/videograph_to_memory.py`)**
  - **功能**: 核心的转换逻辑，负责将 `VideoGraph` 的节点和边，精确地映射为 `Memory` 模块所需的 `MemoryEntry` 和 `Edge` 格式，并在此过程中注入 `user_id`, `memory_domain`, `run_id` 这“三键”。
  - **合并策略**: 实现了批内去重和可选的跨批合并（UPDATE/REINFORCE）逻辑，并为敏感操作（如 `equivalence`）提供了需人工确认的安全路径。

- **LLM/Embedding 适配器与 Provider (`application/llm_provider.py`)**
  - **功能**: 抽象了 LLM 的调用，通过可注入的 `Provider` 模式与具体的 `llm_adapter` 解耦。这使得上层业务逻辑无需关心底层使用的是 OpenAI、Gemini 还是其他模型。
  - **上下文构建**: 实现了精细的上下文管理，包括样本排序、去噪、标签统计和摘要，以生成更可控、更高质量的 LLM 提示。

- **配置与运维**
  - **统一配置**: 通过 `application/config.py` 和 `profile` 文件，实现了中心化的配置管理。
  - **可观测性**: 建立了完整的指标体系 (`/metrics_prom`) 和健康检查 (`/health`)，并引入了贯穿始终的 `trace_id` 和结构化采样日志。
  - **运维脚本**: 提供了一系列用于索引创建、配置校验、备份和回滚的脚本，简化了部署和维护工作。
