# Memorization Agent 使用指南（m3-style 思路）

本指南介绍如何使用 Memorization Agent 完成“视频→图谱→记忆”的流程，并与记忆模块协同，达成更省 tokens、更稳检索的目标。

---

## 核心思路（小白友好版）
- 只留代表性样本：同一张脸/同一段声音不囤海量特征（默认 image≤10, audio≤20）。
- 用标签说话：统一用 `<face_X>/<voice_Y>` 指人和声，减少贴大图。
- 两步记忆：
  1) 情节记忆（episodic）：一条一句，描述“发生了什么”。
  2) 语义记忆（semantic）：在事实之上总结“更抽象的理解”和“等价关系”。
- 角色合并：把多个脸/声音标签合成一个角色名（如 `Alice`），后续可以“按角色检索”。

---

## 快速上手

### 1) 准备配置
编辑 `modules/memorization_agent/config/memorization.config.yaml`：
```yaml
pipeline:
  llm_semantic:
    enable: true           # 开启语义增强
    provider: m3_style     # 使用 m3-style Provider
    attach_frames: 0       # 默认不贴图（更省 tokens），需要时可改为 1~2
    include_allowed_tags: true
    include_samples: true
    include_tag_summaries: true
    prompt_profile: strict_json
```

### 2) 运行最小 E2E（示例脚本）
```bash
python -m modules.memorization_agent.scripts.e2e_minimal_demo \
  --config modules/memorization_agent/config/memorization.config.yaml \
  --video /path/to/video.mp4 \
  --summary-out .artifacts/mema_summary.json
```

流程会：
1. 抽帧/可选语音切片；
2. 人脸/声音入图；
3. m3-style 语义增强（严格 JSON 输出）；
4. 映射为 MemoryEntry/Edge 并写入记忆服务；
5. 生成可选 summary（便于人工核查）。

### 3) 文件监听方式（持续处理目录）
```bash
python -m modules.memorization_agent.scripts.watch_and_run \
  --config modules/memorization_agent/config/memorization.config.yaml \
  --once   # 只跑一轮
```

---

## 角色标注与检索（P2）

- 角色标注：在 `map()` 阶段（videograph_to_memory.py）若发现 `vg.character_mappings = {"Alice":["face_1"], "Bob":["voice_2"]}`，会将对应的 `img/voice` 条目打上 `metadata.character_id = "Alice"/"Bob"`。
- 按角色检索（记忆服务侧）：
  - 方式一：过滤。`filters.character_id=["Alice"]`。
  - 方式二：查询语法。自然语言中写 `character:Alice` 或 `<character_Alice>`，系统自动转换为按角色过滤（且自动扩大到 text/image/audio 三模态）。

示例（HTTP）：
```bash
curl -s http://127.0.0.1:8000/search -H 'Content-Type: application/json' -d '{
  "query": "character:Alice 在做什么？",
  "topk": 5,
  "expand_graph": false
}' | jq '.hits[] | {id: .id, character: .entry.metadata.character_id, text: .entry.contents[0]}'
```

---

## 降 tokens 的实用建议
- `attach_frames: 0`（默认）：仅用标签与文字框坐标描述人脸/声音，必要时设为 1~2 以贴少量裁剪图。
- 控制样本注入规模：`max_samples_per_type` 与 `max_text_len`；
- 只注入“关键标签摘要”：`include_tag_summaries: true`。

---

## 运行日志与观测
- 采样日志（可选）：在配置中开启 `pipeline.sampling_log.enabled`，可按比例记录输出片段（注意脱敏与截断）。
- 指标：记忆服务侧 `/metrics_prom` 包含写入/检索指标、payload 项数与向量维度直方图（排查“胖请求”很有用）。

---

## 常见问题
- 没有装 `insightface/torchaudio` 也能跑单元层面的流程吗？
  - 可以。相关依赖只在启用视觉/语音算子时导入，单测里会跳过。
- LLM 不可用/无网络怎么办？
  - Provider 会回退空结果；模块内单测不会因无 LLM 而失败。需要真实调用时配置 .env 与提供商。

