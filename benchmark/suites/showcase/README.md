# Memory Showcase

这个目录专门放对外体验 Memory 的脚本和内置体验包，不和正式 benchmark 混在一起。

## 最小运行要求

- Python `3.11+`
- 一个可用的 Memory `API token`
- Python 依赖：
  - `httpx`
  - `python-dotenv`（可选，仅用于自动读取 `.env`）

如果你只想跑 showcase，不想安装整个项目依赖，可以直接用：

```bash
cd benchmark/suites/showcase
bash setup_env.sh
source .venv/bin/activate
python memory_showcase.py --api-token <YOUR_TOKEN>
```

或者手动安装最小依赖：

```bash
cd benchmark/suites/showcase
python -m pip install -r requirements.txt
python memory_showcase.py --api-token <YOUR_TOKEN>
```

## 运行方式

```bash
cd benchmark/suites/showcase
python memory_showcase.py --api-token <YOUR_TOKEN>
```

fresh run 默认会自动生成一个唯一 tenant，并通过 `X-Tenant-ID` 传给服务端做硬隔离。

如果你希望手动固定 tenant，或者多人共享同一个隔离池，再显式指定 `--tenant`：

```bash
cd benchmark/suites/showcase
python memory_showcase.py \
  --api-token <YOUR_TOKEN> \
  --tenant showcase_local_20260312
```

说明：

- fresh run 不传 `--tenant` 时，脚本会自动生成一个不重复的 tenant；
- `--tenant` 会通过 `X-Tenant-ID` 透传给服务端，隔离向量检索和图检索范围；
- 如果使用 `--state-file` 复用已有记忆，脚本会优先复用 state 里记录的 tenant。

脚本会自动：

1. 加载内置中文多会话记忆包；
2. 调用 Memory 服务执行 ingest；
3. 自动发起一组预设问答；
4. 用内置标准答案做确定性评分；
5. 生成一份对外展示用的 `showcase_report.md`；
6. 同时生成内部排障用的 `showcase_debug.md`。

## 参数优化

如果你要在固定 ingest state 上做 `dialog_v2` 的参数优化，可以用：

```bash
cd benchmark/suites/showcase
python dialog_v2_param_optimizer.py \
  --state-file ./outputs/<your_run>/showcase_state.json \
  --skip-ingest
```

这个脚本会：

1. 复用同一个 `tenant_id / user_id / session_id`
2. 先跑 service 层 preset 粗筛
3. 再跑 `dialog_v2` 外层参数的轴向粗筛
4. 再做组合粗筛和 winner 周边细筛
5. 输出 `report.md` 和 `results.json`

当前优化脚本主要搜索这些外层参数：

- `rrf_k`
- `knowledge`
- `multi`
- `graph_cap`

如果不传 `--state-file`，fresh run 也会自动生成唯一 tenant，并先做一次 ingest。

## 结果边界

这个 showcase 有一个必须明确的边界：

- `showcase_report.md` 里的问答答案，来自真实 Memory 服务的 `/retrieval` 返回
- `showcase_report.md` 里的证据片段，来自真实 Memory 服务返回的 `evidence_details`


## 输出目录规则

默认输出路径固定在：

1. 环境变量 `MEMORY_SHOWCASE_OUTPUT_ROOT`（如果显式设置）
2. 否则使用当前 `showcase` 目录下的 `./outputs/`

如果你想完全自己控制输出位置，可以显式传：

```bash
python memory_showcase.py \
  --api-token <YOUR_TOKEN> \
  --output-dir /your/output/path
```

## 目录内容

- `memory_showcase.py`
  - 对外体验脚本
- `dialog_v2_param_optimizer.py`
  - fixed-state 的 coarse-to-fine 参数优化脚本
- `showcase_pack_v1.json`
  - 手工设计的中文体验包
- `outputs/`
  - 默认结果目录，里面会保存 `showcase_report.md`、`showcase_debug.md`、`showcase_state.json`
- `requirements.txt`
  - showcase 最小依赖清单
- `setup_env.sh`
  - 一键创建 showcase 专用虚拟环境

## 打包说明

如果你要把 showcase 单独打包给别人用，至少保留这几个文件在同一个目录中：

- `memory_showcase.py`
- `showcase_pack_v1.json`
- `requirements.txt`
- `setup_env.sh`
- `README.md`

`memory_showcase.py` 会从自身所在目录旁边读取 `showcase_pack_v1.json`，并默认把结果写到同目录下的 `./outputs/`，所以这些文件最好保持同级关系。

## 其他说明

- 对外只要求用户提供 `API token`
- 默认服务地址由脚本内置，可通过环境变量覆盖
- 开发者文档与 SDK 入口统一使用：<https://www.omnimemory.ai/zh/docs>
- 这是产品化体验入口，不是论文 benchmark
