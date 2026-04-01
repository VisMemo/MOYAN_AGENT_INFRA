from __future__ import annotations

import argparse
import os
import subprocess
import sys
from datetime import datetime
from pathlib import Path
from typing import List
from urllib.request import urlopen

from benchmark.suites.locomo.ablation.matrix import AblationSpec, default_ablation_specs
from benchmark.suites.locomo.ablation.report import build_summary_rows, write_summary_files
from benchmark.suites.locomo.dataset import discover_sample_ids

DEFAULT_SAMPLE_IDS = ["conv-26", "conv-30", "conv-41", "conv-44", "conv-50"]


def _timestamp() -> str:
    return datetime.now().strftime("%Y-%m-%d %H:%M:%S")


def _log(message: str) -> None:
    print(f"[{_timestamp()}] {message}", flush=True)


def _mask_command(cmd: List[str]) -> List[str]:
    masked = list(cmd)
    for index, token in enumerate(masked[:-1]):
        if token == "--byok-api-key":
            masked[index + 1] = "***"
    return masked


def _default_output_dir(output_root: Path, qa_prompt_style: str) -> Path:
    ts = datetime.now().strftime("%Y%m%d_%H%M%S")
    safe_prompt = "".join(ch if ch.isalnum() or ch in {"_", "-"} else "_" for ch in qa_prompt_style)
    return output_root / f"suite_{ts}_gpt41mini_{safe_prompt}_ablation"


def check_health(base_url: str) -> None:
    with urlopen(f"{base_url.rstrip('/')}/health", timeout=5.0) as response:
        status = getattr(response, "status", 200)
        if int(status) >= 400:
            raise RuntimeError(f"health check failed with status={status}")


def check_judge_config() -> None:
    from modules.memory.application.config import get_llm_selection, load_memory_config

    cfg = load_memory_config()
    judge = get_llm_selection(cfg, "judge")
    provider = str(judge.get("provider") or "").strip()
    model = str(judge.get("model") or "").strip()
    _log(f"Judge config provider={provider} model={model}")
    if provider != "openrouter" or model != "openai/gpt-4o-mini":
        raise RuntimeError("Judge config drifted. Expected openrouter/openai/gpt-4o-mini.")


def build_run_command(
    *,
    repo_root: Path,
    spec: AblationSpec,
    output_dir: Path,
    sample_id: str,
    limit: int | None,
    base_url: str,
    tenant_id: str,
    user_prefix: str,
    topk: int,
    concurrency: int,
    query_retries: int,
    qa_retries: int,
    qa_prompt_style: str,
    reranker_pool_size: int,
    openrouter_api_key: str,
) -> List[str]:
    cmd: List[str] = [
        sys.executable,
        "benchmark/suites/locomo/run_e2e.py",
        "--sample-id",
        str(sample_id),
        "--base-url",
        str(base_url),
        "--tenant",
        str(tenant_id),
        "--user-prefix",
        str(user_prefix),
        "--skip-session-write",
        "--backend",
        "tkg",
        "--strategy",
        "dialog_v2_test",
        "--topk",
        str(int(topk)),
        "--concurrency",
        str(int(concurrency)),
        "--query-retries",
        str(int(query_retries)),
        "--qa-retries",
        str(int(qa_retries)),
        "--judge",
        "--qa-prompt-style",
        str(qa_prompt_style),
        "--llm-mode",
        "byok",
        "--byok-provider",
        "openrouter",
        "--byok-model",
        "openai/gpt-4.1-mini",
        "--byok-api-key",
        str(openrouter_api_key),
        "--run-tag",
        f"ablation_{spec.name}",
        "--output-dir",
        str(output_dir),
    ]
    if limit is not None and int(limit) > 0:
        cmd.extend(["--limit", str(int(limit))])
    cmd.extend(spec.cli_flags(reranker_pool_size=int(reranker_pool_size)))
    return cmd


def run_experiment(cmd: List[str], *, cwd: Path, print_only: bool) -> None:
    printable = " ".join(_mask_command(cmd))
    _log(f"COMMAND {printable}")
    if print_only:
        return
    subprocess.run(cmd, cwd=str(cwd), check=True)


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Run LoCoMo retrieval ablations on a stable tenant.")
    parser.add_argument("--base-url", default="http://127.0.0.1:18080")
    parser.add_argument("--tenant", required=True)
    parser.add_argument("--user-prefix", required=True)
    parser.add_argument("--qa-prompt-style", default="ever_memos", choices=["omnimemory", "moyan", "memos", "ever_memos"])
    parser.add_argument("--topk", default=20, type=int)
    parser.add_argument("--concurrency", default=5, type=int)
    parser.add_argument("--query-retries", default=3, type=int)
    parser.add_argument("--qa-retries", default=5, type=int)
    parser.add_argument("--reranker-pool-size", default=80, type=int)
    parser.add_argument("--output-root", default="benchmark/suites/locomo/ablation/outputs")
    parser.add_argument("--output-dir", default="")
    parser.add_argument("--sample-ids", default=",".join(DEFAULT_SAMPLE_IDS))
    parser.add_argument("--spec-names", default="")
    parser.add_argument("--skip-smoke", action="store_true")
    parser.add_argument("--smoke-sample-id", default="conv-26")
    parser.add_argument("--smoke-limit", default=1, type=int)
    parser.add_argument("--skip-summary", action="store_true")
    parser.add_argument("--summary-only", action="store_true")
    parser.add_argument("--print-only", action="store_true")
    return parser.parse_args()


def parse_sample_ids(raw_value: str) -> List[str]:
    out: List[str] = []
    for item in str(raw_value or "").split(","):
        sample_id = str(item).strip()
        if sample_id:
            out.append(sample_id)
    if not out:
        raise ValueError("sample_ids cannot be empty")
    return out


def validate_sample_ids(sample_ids: List[str], *, dataset_path: Path) -> None:
    known = set(discover_sample_ids(dataset_path))
    missing = [sample_id for sample_id in sample_ids if sample_id not in known]
    if missing:
        raise ValueError(f"unknown sample_ids: {missing}")


def parse_spec_names(raw_value: str) -> List[str]:
    out: List[str] = []
    for item in str(raw_value or "").split(","):
        spec_name = str(item).strip()
        if spec_name:
            out.append(spec_name)
    return out


def resolve_specs(raw_value: str) -> List[AblationSpec]:
    all_specs = default_ablation_specs()
    selected = parse_spec_names(raw_value)
    if not selected:
        return all_specs
    selected_set = set(selected)
    known = {spec.name for spec in all_specs}
    unknown = [name for name in selected if name not in known]
    if unknown:
        raise ValueError(f"unknown spec_names: {unknown}")
    return [spec for spec in all_specs if spec.name in selected_set]


def main() -> int:
    args = parse_args()
    repo_root = Path(__file__).resolve().parents[4]
    output_root = Path(args.output_root)
    suite_dir = Path(args.output_dir) if str(args.output_dir).strip() else _default_output_dir(output_root, str(args.qa_prompt_style))
    suite_dir.mkdir(parents=True, exist_ok=True)
    sample_ids = parse_sample_ids(str(args.sample_ids))
    validate_sample_ids(sample_ids, dataset_path=repo_root / "benchmark/data/locomo/raw/locomo10.json")
    specs = resolve_specs(str(args.spec_names))

    openrouter_api_key = str(os.environ.get("OPENROUTER_API_KEY") or "").strip()
    if not openrouter_api_key and not bool(args.print_only) and not bool(args.summary_only):
        raise SystemExit("OPENROUTER_API_KEY is required unless --print-only is used.")
    if not openrouter_api_key:
        openrouter_api_key = "print-only-placeholder"

    _log(f"repo_root={repo_root}")
    _log(f"suite_dir={suite_dir}")
    _log(f"tenant={args.tenant}")
    _log(f"user_prefix={args.user_prefix}")
    _log(f"qa_prompt_style={args.qa_prompt_style}")
    _log(f"sample_ids={sample_ids}")
    _log(f"spec_names={[spec.name for spec in specs]}")
    _log("retrieval_strategy=dialog_v2_test")

    if bool(args.summary_only):
        rows = build_summary_rows(suite_dir, specs, sample_ids)
        outputs = write_summary_files(suite_dir, rows)
        _log(f"Summary markdown -> {outputs['markdown']}")
        _log(f"Summary csv -> {outputs['csv']}")
        return 0

    if not bool(args.print_only):
        check_health(str(args.base_url))
        check_judge_config()

    if not bool(args.skip_smoke):
        smoke_spec = specs[0]
        smoke_output_dir = suite_dir / "_smoke"
        smoke_output_dir.mkdir(parents=True, exist_ok=True)
        smoke_sample_id = str(args.smoke_sample_id or sample_ids[0])
        smoke_cmd = build_run_command(
            repo_root=repo_root,
            spec=smoke_spec,
            output_dir=smoke_output_dir,
            sample_id=smoke_sample_id,
            limit=int(args.smoke_limit),
            base_url=str(args.base_url),
            tenant_id=str(args.tenant),
            user_prefix=str(args.user_prefix),
            topk=int(args.topk),
            concurrency=1,
            query_retries=int(args.query_retries),
            qa_retries=int(args.qa_retries),
            qa_prompt_style=str(args.qa_prompt_style),
            reranker_pool_size=int(args.reranker_pool_size),
            openrouter_api_key=openrouter_api_key,
        )
        _log("Running smoke check")
        run_experiment(smoke_cmd, cwd=repo_root, print_only=bool(args.print_only))

    for spec in specs:
        run_root_dir = suite_dir / spec.name
        run_root_dir.mkdir(parents=True, exist_ok=True)
        for sample_id in sample_ids:
            run_dir = run_root_dir / sample_id
            run_dir.mkdir(parents=True, exist_ok=True)
            cmd = build_run_command(
                repo_root=repo_root,
                spec=spec,
                output_dir=run_dir,
                sample_id=sample_id,
                limit=None,
                base_url=str(args.base_url),
                tenant_id=str(args.tenant),
                user_prefix=str(args.user_prefix),
                topk=int(args.topk),
                concurrency=int(args.concurrency),
                query_retries=int(args.query_retries),
                qa_retries=int(args.qa_retries),
                qa_prompt_style=str(args.qa_prompt_style),
                reranker_pool_size=int(args.reranker_pool_size),
                openrouter_api_key=openrouter_api_key,
            )
            _log(f"Running experiment={spec.name} sample_id={sample_id}")
            run_experiment(cmd, cwd=repo_root, print_only=bool(args.print_only))

    if bool(args.print_only):
        _log("Print-only mode completed")
        return 0

    if bool(args.skip_summary):
        _log("Run phase completed (summary skipped)")
        return 0

    rows = build_summary_rows(suite_dir, specs, sample_ids)
    outputs = write_summary_files(suite_dir, rows)
    _log(f"Summary markdown -> {outputs['markdown']}")
    _log(f"Summary csv -> {outputs['csv']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
