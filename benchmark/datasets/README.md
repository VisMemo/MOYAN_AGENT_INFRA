# Benchmark 数据集指引

本目录整理了长时序记忆基准的下载地址、解压结构与字段映射，方便通过 `scripts/lifelog_converter.py` 统一转换为事件/查询 JSONL。

## 数据集下载

- **LoCoMo**（Long Conversation Memory）
  - 官网：https://github.com/wyu-du/LoCoMo
  - 数据：`https://huggingface.co/datasets/wyu-du/LoCoMo`
  - 典型结构：`locomo.jsonl`（包含对话 turn，带 `dialog_id`、`turn_id`、`speaker`、`text`、`scene` 等）和 `locomo_queries.jsonl`。

- **LongMemEval**
  - 官网：https://github.com/tianyi-lab/LongMemEval
  - 数据：`https://huggingface.co/datasets/Tianyi-Lab/LongMemEval`
  - 典型结构：事件包含 `chunk_id`、`content`/`text`、`timestamp`；查询包含 `qid`、`question`、`answer`、`supporting_facts`。

- **BAMBOO**（长文档 QA）
  - 官网：https://github.com/baai-research/BAMBOO
  - 数据：`https://huggingface.co/datasets/BAAI/BAMBOO`
  - 典型结构：事件包含 `doc_id`、`topic`、`sentence`/`summary`；查询包含 `question_id`、`question`、`answer`、`options`/`type`。

- **InfiniteBench**
  - 官网：https://github.com/GAIR-NLP/InfiniteBench
  - 数据：`https://huggingface.co/datasets/infinite-bench/InfiniteBench`
  - 典型结构：事件包含 `episode`、`content`、`timestamp`；查询包含 `instruction`/`query`、`answer`、`evidence`、`temporal`。

- **LifeLog 内部基准**
  - 存储在团队内部对象存储或压缩包，通常包含 `events.jsonl` 与 `queries.jsonl`，字段已接近标准 Schema，仅需轻微清洗。

## 字段映射到统一 Schema

统一事件 Schema 见 `lifelog_converter.py` 文件头，核心字段为 `event_id`、`timestamp`、`text`、`participants`、`relations`、`states`、`metadata`。

各数据集的常见映射策略如下：

| 数据集 | 事件字段映射 | 查询字段映射 |
| --- | --- | --- |
| LoCoMo | `event_id`: `event_id/id/turn_id`；`timestamp`: `timestamp/time/turn_id`；`text`: `text/content/sentence`；`participants`: `speaker/speakers`；`metadata.scene`: `scene`；`metadata.relative_time`: `relative_time`. | `id/qid/query_id`; `text`: `question/query`; `task`: `task/level/type`（默认 L3）；`metadata.ground_truth`: `answer/answers`; `metadata.temporal`: `temporal/time`; `metadata.supporting_facts`: 如存在。 |
| LongMemEval | `event_id`: `chunk_id/id`; `timestamp`: `timestamp/order`; `text`: `content/text`; `metadata.chunk_id`: `chunk_id`. | `id/qid`; `text`: `question`; `task`: `level/type`（默认 L5）；`metadata.ground_truth`: `answer/answers`; `metadata.supporting_facts`: `supporting_facts`. |
| BAMBOO | `event_id`: `doc_id/id`; `timestamp`: `timestamp`（若无则 `index`）；`text`: `sentence/summary/text`; `metadata.topic`: `topic`. | `id/question_id`; `text`: `question`; `task`: `type/level`（默认 L2-L3）；`metadata.ground_truth`: `answer`; `metadata.options`: `options`. |
| InfiniteBench | `event_id`: `id/index`; `timestamp`: `timestamp/time`; `text`: `content/description`; `metadata.episode`: `episode`. | `id`; `text`: `instruction/query`; `task`: `type`（默认 L4-L5）；`metadata.ground_truth`: `answer`; `metadata.evidence`: `evidence`; `metadata.temporal`: `temporal`. |
| LifeLog 内部 | 直接透传 `event_id/timestamp/text/participants/relations/states`，其余入 `metadata`。 | `id/text/task/metadata` 可直接使用；若存在 `answer/ground_truth` 会落入 `metadata.ground_truth`。 |

## 转换示例

```bash
# LoCoMo
events_raw=~/data/locomo/locomo.jsonl
queries_raw=~/data/locomo/locomo_queries.jsonl
python benchmark/scripts/lifelog_converter.py \
  --source locomo \
  --events-input "$events_raw" \
  --queries-input "$queries_raw" \
  --events-output benchmark/data/locomo/events.jsonl \
  --queries-output benchmark/data/locomo/queries.jsonl \
  --task L3
```

转换后的 JSONL 可直接被 `benchmark/scripts/runner.py` 与 `benchmark/scripts/run_all.sh` 使用。
