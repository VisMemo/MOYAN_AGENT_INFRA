import sys
import json
import statistics
from collections import defaultdict
import argparse
from pathlib import Path
from datetime import datetime

def analyze(file_path):
    fpath = Path(file_path)
    print(f"Reading results from: {fpath}")
    
    data = []
    try:
        with open(fpath, 'r', encoding='utf-8') as f:
            for line in f:
                if line.strip():
                    data.append(json.loads(line))
    except FileNotFoundError:
        print("File not found.")
        return

    count = len(data)
    print(f"Total processed queries: {count}")
    
    if count == 0:
        return

    # --- Extract Meta Context ---
    qa_model = "Unknown"
    judge_model = "Unknown"
    run_tag = "n/a"
    timestamp = "n/a"
    dataset = "LoCoMo-Bench"  # Default assumption
    sample_id = "unknown"

    # Try to find aggregate file in same dir
    agg_file = None
    for child in fpath.parent.iterdir():
        if child.name.startswith("aggregate_") and child.name.endswith(".json"):
             agg_file = child
             break
    
    if agg_file:
        try:
            with open(agg_file, 'r', encoding='utf-8') as f:
                agg_data = json.load(f)
                meta = agg_data.get("meta", {})
                qa_model = meta.get("qa_model", qa_model)
                judge_model = meta.get("judge_model", judge_model)
                run_tag = meta.get("run_tag", run_tag)
                timestamp = meta.get("timestamp", timestamp)
                sample_id = agg_data.get("sample_id", sample_id)
        except Exception:
            pass
    
    # Fallback extraction from jsonl if meta missing
    if qa_model == "Unknown" and data:
        # Try extract from first row usage
        u = data[0].get("usage", {})
        details = u.get("details", {})
        llms = details.get("llm", [])
        if llms and isinstance(llms, list):
             qa_model = llms[0].get("model", "Unknown")

    if sample_id == "unknown" and "conv-" in fpath.name:
         # simple guess
         parts = fpath.name.split("_")
         for p in parts:
             if "conv-" in p:
                 sample_id = p.replace(".jsonl", "")

    dataset = f"LoCoMo-Bench ({sample_id})"

    # --- Print Header ---
    print("\n" + "="*40)
    print("📊 OmniMem Benchmark Report")
    print("="*40)
    print("")
    print("【📝 Context】")
    print(f"  - Dataset:      {dataset}")
    print(f"  - QA Model:     {qa_model}")
    print(f"  - Judge Model:  {judge_model}")
    print(f"  - Run Tag:      {run_tag}")
    if timestamp != "n/a":
        print(f"  - Timestamp:    {timestamp}")

    # Metrics containers
    latencies = []
    retrieval_latencies = []
    qa_latencies = []
    prompt_tokens = []
    completion_tokens = []
    total_tokens = []
    costs = []
    
    # Accuracy by task
    task_stats = defaultdict(lambda: {"correct": 0, "total": 0})
    total_correct = 0
    total_judged = 0
    evidence_counts = []

    for row in data:
        # Latency
        debug = row.get("debug", {})
        plan = debug.get("plan", {})
        latencies.append(plan.get("total_latency_ms", 0))
        # retrieval_latency_ms in the log is misleading (it covers the whole process).
        # We calculate "True Retrieval" = Total - QA.
        true_retrieval_ms = plan.get("total_latency_ms", 0) - plan.get("qa_latency_ms", 0)
        retrieval_latencies.append(true_retrieval_ms)
        qa_latencies.append(plan.get("qa_latency_ms", 0))
        
        # Evidence Stats
        evlist = row.get("evidence", [])
        if isinstance(evlist, list):
             evidence_counts.append(len(evlist))
        else:
             evidence_counts.append(0)

        # Usage
        usage = row.get("usage", {})
        u_total = usage.get("total", {})
        prompt_tokens.append(u_total.get("prompt_tokens", 0))
        completion_tokens.append(u_total.get("completion_tokens", 0))
        total_tokens.append(u_total.get("total_tokens", 0))
        
        # Cost - handle nested or top-level
        cost = usage.get("total_cost_usd")
        if cost is None:
            cost = u_total.get("cost_usd", 0)
        costs.append(cost if cost else 0)

        # Accuracy
        j_score = row.get("j_score", {})
        label = j_score.get("label")
        task = row.get("task", "Unknown")
        
        if label:
            total_judged += 1
            task_stats[task]["total"] += 1
            if label == "CORRECT":
                total_correct += 1
                task_stats[task]["correct"] += 1

    # Calculations
    avg_latency = statistics.mean(latencies) if latencies else 0
    avg_retrieval = statistics.mean(retrieval_latencies) if retrieval_latencies else 0
    avg_qa = statistics.mean(qa_latencies) if qa_latencies else 0
    
    avg_prompt = statistics.mean(prompt_tokens) if prompt_tokens else 0
    avg_completion = statistics.mean(completion_tokens) if completion_tokens else 0
    avg_total_tokens = statistics.mean(total_tokens) if total_tokens else 0
    
    total_cost = sum(costs)
    avg_cost = statistics.mean(costs) if costs else 0
    
    accuracy = (total_correct / total_judged * 100) if total_judged else 0

    print(f"\n✅ Accuracy (Overall): {accuracy:.2f}% ({total_correct}/{total_judged})")
    
    print("\n📂 Breakdown by Task:")
    for task, stats in sorted(task_stats.items()):
        acc = (stats["correct"] / stats["total"] * 100) if stats["total"] else 0
        print(f"  - {task}: {acc:.1f}% ({stats['correct']}/{stats['total']})")
    
    avg_evidence = statistics.mean(evidence_counts) if evidence_counts else 0
    print("\n🔍 Retrieval Stats")
    print(f"  - Avg Evidence: {avg_evidence:.1f} docs / query")
    print(f"  - Strategy:     DialogV2 (Graph + Vector)")

    print("\n⚡ Performance (Average):")
    print(f"  - E2E Latency:     {avg_latency:.2f} ms")
    print(f"  - Retrieval Only:  {avg_retrieval:.2f} ms")
    print(f"  - Generation (QA): {avg_qa:.2f} ms")

    print("\n💰 Cost & Usage (Average per query):")
    print(f"  - Avg Tokens:      {avg_total_tokens:.1f} (Prompt: {avg_prompt:.1f}, Compl: {avg_completion:.1f})")
    print(f"  - Avg Cost:        ${avg_cost:.6f}")
    print(f"  - Total Cost:      ${total_cost:.6f}")

if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Analyze benchmark results JSONL.")
    parser.add_argument("file_path", help="Path to the results JSONL file")
    args = parser.parse_args()
    analyze(args.file_path)
