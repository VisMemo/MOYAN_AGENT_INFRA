#!/usr/bin/env python3
"""
快速运行一个小规模的 QA Agent 随机采样评测。
Steps:
1. 读取 benchmark/datasets/converted/locomo/queries.jsonl
2. 随机采样 100 条
3. 生成临时 config (指向采样后的 queries)
4. 调用 runner.py 执行评测
"""
import json
import random
import argparse
import subprocess
import os
from pathlib import Path

def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--count", type=int, default=100, help="采样数量")
    parser.add_argument("--base-config", default="benchmark/configs/eval_qa_agent.json")
    args = parser.parse_args()

    # 1. 路径设置
    queries_path = Path("benchmark/datasets/converted/locomo/queries.jsonl")
    output_dir = Path("benchmark/datasets/subsets")
    output_dir.mkdir(parents=True, exist_ok=True)
    
    subset_queries_path = output_dir / f"queries_subset_{args.count}.jsonl"
    subset_config_path = Path("benchmark/configs") / f"eval_qa_agent_subset_{args.count}.json"

    # 2. 采样 Queries
    print(f"Loading queries from {queries_path}...")
    all_queries = []
    if not queries_path.exists():
        print(f"Error: {queries_path} not found. Please run convert_datasets.py first.")
        return

    with queries_path.open() as f:
        for line in f:
            if line.strip():
                all_queries.append(json.loads(line))

    if len(all_queries) <= args.count:
        sampled = all_queries
        print(f"Warning: Total queries ({len(all_queries)}) <= count ({args.count}). Using all found.")
    else:
        sampled = random.sample(all_queries, args.count)
        print(f"Sampled {len(sampled)} / {len(all_queries)} queries.")

    # 3. 写入 Subset
    with subset_queries_path.open("w") as f:
        for q in sampled:
            f.write(json.dumps(q, ensure_ascii=False) + "\n")
    print(f"subset queries saved to: {subset_queries_path}")

    # 4. 生成/修改 Config
    print(f"Reading base config from {args.base_config}...")
    with open(args.base_config) as f:
        config = json.load(f)

    # 修改 queries_path
    # 假设 config 结构是 {"dataset": {"queries_path": ...}}，参考 eval_qa_agent.json
    if "dataset" in config:
        config["dataset"]["queries_path"] = str(subset_queries_path.absolute())
    else:
        # 如果结构不同，做个 fallback，但通常是 dataset 字段
        print("Warning: 'dataset' field not found in config. Appending/Overwriting root key 'dataset'")
        config["dataset"] = {"queries_path": str(subset_queries_path.absolute())}

    # 修改 output_dir 以免覆盖全量结果
    if "output" in config:
        config["output"]["base_dir"] = "benchmark/outputs/subset_test"
        
    with subset_config_path.open("w") as f:
        json.dump(config, f, indent=2, ensure_ascii=False)
    print(f"Subset config saved to: {subset_config_path}")

    # 5. 执行 Runner
    cmd = [
        "python", "benchmark/scripts/runner.py",
        "--config", str(subset_config_path),
        "--enable-judge" # Enable judge by default for QA Agent track
    ]
    
    print("-" * 60)
    print(f"Executing: {' '.join(cmd)}")
    print("-" * 60)
    
    try:
        subprocess.run(cmd, check=True)
    except subprocess.CalledProcessError as e:
        print(f"\n❌ Benchmark failed with exit code {e.returncode}")
    except KeyboardInterrupt:
        print("\n🛑 Benchmark interrupted by user.")

if __name__ == "__main__":
    main()
