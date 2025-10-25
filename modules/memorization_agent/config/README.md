配置总览（Memorization Agent）

目录与用途
- memorization.config.yaml：主配置（编排/流水线/限流/LLM 语义增强/合并/采样日志/背压等）
- profile.dev.yaml / profile.prod.yaml：快捷档位配置（开发/生产），可直接传给脚本 --config 使用
- processing_config.json：多模态算子与图谱的处理参数（检测阈值/聚类/匹配阈值等）
- 01-memorization.config.guide.md：主配置参数详解与示例
- 02-profiles.guide.md：dev/prod 档位说明与差异
- 03-processing_config.guide.md：processing_config 参数详解与调参建议

加载与校验
- 加载优先级（高→低）：运行时热配置（runtime_config） > YAML（本目录） > 环境变量（少量开关）
- 校验：`python -m modules.memorization_agent.scripts.mema_validate_config --config <path/to/yaml>`
  - 通过显示“OK: config valid”，否则逐项报错（未知键/类型错误/缺必填项等）

快速开始
- 开发：直接使用 `profile.dev.yaml` 并按 03-processing_config.guide.md 安装依赖、准备权重
- 生产：从 `profile.prod.yaml` 起步，按照吞吐/延迟目标调节并发/限流/采样等参数

