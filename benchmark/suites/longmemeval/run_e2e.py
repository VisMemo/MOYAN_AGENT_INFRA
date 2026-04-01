#!/usr/bin/env python3
from __future__ import annotations

import argparse
import asyncio
import importlib.util
import json
import os
import re
import sys
import time
from collections import Counter
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Sequence, Tuple

try:
    from dotenv import load_dotenv
except Exception:  # pragma: no cover
    load_dotenv = None  # type: ignore[assignment]

try:
    import yaml
except Exception:  # pragma: no cover
    yaml = None  # type: ignore[assignment]

try:
    import tiktoken
except Exception:  # pragma: no cover
    tiktoken = None  # type: ignore[assignment]


ROOT = Path(__file__).resolve().parents[3]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
if callable(load_dotenv):
    load_dotenv(ROOT / ".env")

from modules.memory.application.config import load_memory_config
from modules.memory.application.service import MemoryService
from modules.memory.infra.audit_store import AuditStore
from modules.memory.infra.neo4j_store import Neo4jStore
from modules.memory.infra.qdrant_store import QdrantStore
from modules.memory.retrieval import retrieval
from modules.memory.session_write import session_write


QUESTION_TYPES = {
    "single-session-user",
    "single-session-assistant",
    "single-session-preference",
    "multi-session",
    "knowledge-update",
    "temporal-reasoning",
}


@dataclass(frozen=True)
class LongMemEvalItem:
    question_id: str
    question_type: str
    question: str
    question_date: str
    answer: str
    answer_session_ids: List[str]
    haystack_dates: List[str]
    haystack_session_ids: List[str]
    haystack_sessions: List[List[Dict[str, Any]]]


@dataclass(frozen=True)
class LLMRuntimeConfig:
    provider: str
    model: str
    api_key_env: str
    base_url: Optional[str]
    temperature: float
    max_tokens: int


@dataclass(frozen=True)
class PromptTemplate:
    style_name: str
    template: str
    path: Path


@dataclass(frozen=True)
class BinaryJudgePromptTemplate:
    style_name: str
    system_prompt: str
    user_template: str
    system_path: Path
    user_path: Path


@dataclass(frozen=True)
class ExperimentConfig:
    name: str
    input_path: Path
    qa: LLMRuntimeConfig
    judge: LLMRuntimeConfig
    topk: int
    ingest_concurrency: int
    concurrency: int
    judge_runs: int
    qa_style: str
    qa_prompt_path: Path
    judge_style: str
    judge_system_prompt_path: Path
    judge_user_prompt_path: Path
    judge_protocol: str
    judge_implementation: str


_TOKEN_ENCODER_CACHE: Dict[str, Any] = {}


def _default_input_path() -> Path:
    return Path(__file__).resolve().parent / "data" / "longmemeval_s_cleaned.json"


def _default_output_root() -> Path:
    return Path(__file__).resolve().parent / "outputs"


def _default_experiment_config_path() -> Path:
    return Path(__file__).resolve().parent / "config" / "experiment.yaml"


def _now_stamp() -> str:
    return datetime.now().strftime("%Y%m%d_%H%M%S")


def _format_error(exc: BaseException) -> str:
    return f"{type(exc).__name__}: {str(exc)[:240]}"


def _read_yaml_dict(path: Path) -> Dict[str, Any]:
    if yaml is None:
        raise RuntimeError("PyYAML is required to load LongMemEval experiment config.")
    raw = path.read_text(encoding="utf-8")
    expanded = os.path.expandvars(raw)
    data = yaml.safe_load(expanded) or {}
    if not isinstance(data, dict):
        raise ValueError(f"yaml root must be a mapping: {path}")
    return data


def _resolve_provider_default_api_env(provider: str) -> str:
    return {
        "openai": "OPENAI_API_KEY",
        "openrouter": "OPENROUTER_API_KEY",
        "anthropic": "ANTHROPIC_API_KEY",
        "gemini": "GEMINI_API_KEY",
        "google": "GOOGLE_API_KEY",
        "dashscope": "DASHSCOPE_API_KEY",
        "qwen": "DASHSCOPE_API_KEY",
    }.get(str(provider or "").strip().lower(), "OPENAI_API_KEY")


def _resolve_provider_default_base_url(provider: str) -> Optional[str]:
    norm = str(provider or "").strip().lower()
    if norm == "openrouter":
        return "https://openrouter.ai/api/v1"
    if norm in {"dashscope", "qwen"}:
        return "https://dashscope.aliyuncs.com/compatible-mode/v1"
    return None


def _resolve_config_path(base_dir: Path, ref: str) -> Path:
    candidate = Path(str(ref).strip())
    if candidate.is_absolute():
        return candidate.resolve()
    return (base_dir / candidate).resolve()


def _build_dialog_v2_reranker_override(args: argparse.Namespace) -> Optional[Dict[str, Any]]:
    out: Dict[str, Any] = {}
    if bool(getattr(args, "dialog_v2_reranker_enabled", False)):
        out["enabled"] = True
    for arg_name, key in (
        ("dialog_v2_reranker_engine", "engine"),
        ("dialog_v2_reranker_stage", "stage"),
        ("dialog_v2_reranker_score_mode", "score_mode"),
        ("dialog_v2_reranker_llm_kind", "llm_kind"),
        ("dialog_v2_reranker_instruct", "instruct"),
    ):
        value = getattr(args, arg_name, None)
        if value is not None and str(value).strip():
            out[key] = str(value).strip()
    for arg_name, key in (
        ("dialog_v2_reranker_pool_size", "rerank_pool_size"),
    ):
        value = getattr(args, arg_name, None)
        if value is not None:
            out[key] = int(value)
    for arg_name, key in (
        ("dialog_v2_reranker_weight_base", "weight_base"),
        ("dialog_v2_reranker_weight_rerank", "weight_rerank"),
    ):
        value = getattr(args, arg_name, None)
        if value is not None:
            out[key] = float(value)
    return out or None


def load_experiment_config(path: Path) -> ExperimentConfig:
    raw = _read_yaml_dict(path)
    base_dir = path.parent.parent

    dataset_node = dict(raw.get("dataset") or {})
    qa_node = dict(raw.get("qa") or {})
    judge_node = dict(raw.get("judge") or {})
    evaluation_node = dict(raw.get("evaluation") or {})
    prompting_node = dict(raw.get("prompting") or {})

    input_path = _resolve_config_path(
        base_dir,
        str(dataset_node.get("input_path") or "data/longmemeval_s_cleaned.json"),
    )

    def _build_llm_config(node: Dict[str, Any], *, default_provider: str, default_model: str) -> LLMRuntimeConfig:
        provider = str(node.get("provider") or default_provider).strip().lower()
        model = str(node.get("model") or default_model).strip()
        api_key_env = str(node.get("api_key_env") or _resolve_provider_default_api_env(provider)).strip()
        base_url_raw = str(node.get("base_url") or "").strip()
        base_url = base_url_raw or _resolve_provider_default_base_url(provider)
        try:
            temperature = float(node.get("temperature", 0.0))
        except Exception:
            temperature = 0.0
        try:
            max_tokens = max(1, int(node.get("max_tokens", 1024)))
        except Exception:
            max_tokens = 1024
        return LLMRuntimeConfig(
            provider=provider,
            model=model,
            api_key_env=api_key_env,
            base_url=base_url,
            temperature=temperature,
            max_tokens=max_tokens,
        )

    qa_cfg = _build_llm_config(
        qa_node,
        default_provider="openrouter",
        default_model="openai/gpt-4.1-mini",
    )
    judge_cfg = _build_llm_config(
        judge_node,
        default_provider="openrouter",
        default_model="openai/gpt-4o-mini",
    )
    qa_prompt_path = _resolve_config_path(
        base_dir,
        str(prompting_node.get("qa_prompt_path") or "prompts/qa/ever_memos/structured_cot.txt"),
    )
    judge_system_prompt_path = _resolve_config_path(
        base_dir,
        str(prompting_node.get("judge_system_prompt_path") or "prompts/judge/omnimemory/binary_system.txt"),
    )
    judge_user_prompt_path = _resolve_config_path(
        base_dir,
        str(prompting_node.get("judge_user_prompt_path") or "prompts/judge/omnimemory/binary_user.txt"),
    )

    try:
        topk = max(1, int(evaluation_node.get("topk", 20)))
    except Exception:
        topk = 20
    try:
        ingest_concurrency = max(1, int(evaluation_node.get("ingest_concurrency", 8)))
    except Exception:
        ingest_concurrency = 8
    try:
        concurrency = max(1, int(evaluation_node.get("concurrency", 1)))
    except Exception:
        concurrency = 1
    try:
        judge_runs = max(1, int(evaluation_node.get("judge_runs", 3)))
    except Exception:
        judge_runs = 3

    return ExperimentConfig(
        name=str(raw.get("name") or "longmemeval_local_v1").strip() or "longmemeval_local_v1",
        input_path=input_path,
        qa=qa_cfg,
        judge=judge_cfg,
        topk=topk,
        ingest_concurrency=ingest_concurrency,
        concurrency=concurrency,
        judge_runs=judge_runs,
        qa_style=str(prompting_node.get("qa_style") or "ever_memos").strip() or "ever_memos",
        qa_prompt_path=qa_prompt_path,
        judge_style=str(prompting_node.get("judge_style") or "omnimemory").strip() or "omnimemory",
        judge_system_prompt_path=judge_system_prompt_path,
        judge_user_prompt_path=judge_user_prompt_path,
        judge_protocol=str(judge_node.get("protocol") or "binary_correct_wrong").strip() or "binary_correct_wrong",
        judge_implementation=str(judge_node.get("implementation") or "").strip(),
    )


def load_prompt_template(path: Path, *, style_name: str) -> PromptTemplate:
    template = path.read_text(encoding="utf-8").strip()
    if not template:
        raise ValueError(f"prompt template is empty: {path}")
    return PromptTemplate(
        style_name=str(style_name or "ever_memos").strip() or "ever_memos",
        template=template,
        path=path,
    )


def load_binary_judge_prompt_template(
    *,
    style_name: str,
    system_path: Path,
    user_path: Path,
) -> BinaryJudgePromptTemplate:
    system_prompt = system_path.read_text(encoding="utf-8").strip()
    user_template = user_path.read_text(encoding="utf-8").strip()
    if not system_prompt:
        raise ValueError(f"judge system prompt is empty: {system_path}")
    if not user_template:
        raise ValueError(f"judge user prompt is empty: {user_path}")
    return BinaryJudgePromptTemplate(
        style_name=str(style_name or "omnimemory").strip() or "omnimemory",
        system_prompt=system_prompt,
        user_template=user_template,
        system_path=system_path,
        user_path=user_path,
    )


def _pct(values: Sequence[float], p: float) -> Optional[float]:
    if not values:
        return None
    xs = sorted(float(x) for x in values)
    if p <= 0:
        return xs[0]
    if p >= 100:
        return xs[-1]
    k = (len(xs) - 1) * (p / 100.0)
    f = int(k)
    c = min(f + 1, len(xs) - 1)
    if f == c:
        return xs[f]
    d0 = xs[f] * (c - k)
    d1 = xs[c] * (k - f)
    return d0 + d1


def _latency_stats(values: Sequence[float]) -> Dict[str, Any]:
    xs = [float(x) for x in values]
    if not xs:
        return {"count": 0}
    return {
        "count": len(xs),
        "min_ms": min(xs),
        "max_ms": max(xs),
        "mean_ms": sum(xs) / len(xs),
        "p50_ms": _pct(xs, 50),
        "p95_ms": _pct(xs, 95),
        "p99_ms": _pct(xs, 99),
    }


def _token_stats(values: Sequence[int]) -> Dict[str, Any]:
    xs = [int(x) for x in values]
    if not xs:
        return {"count": 0}
    return {
        "count": len(xs),
        "total_tokens": int(sum(xs)),
        "min_tokens": int(min(xs)),
        "max_tokens": int(max(xs)),
        "mean_tokens": (sum(xs) / len(xs)),
        "p50_tokens": _pct(xs, 50),
        "p95_tokens": _pct(xs, 95),
        "p99_tokens": _pct(xs, 99),
    }


def _get_token_encoder(model_hint: str) -> Optional[Any]:
    if tiktoken is None:
        return None
    model_name = str(model_hint or "").strip()
    cache_key = model_name or "o200k_base"
    cached = _TOKEN_ENCODER_CACHE.get(cache_key)
    if cached is not None:
        return cached
    try:
        enc = tiktoken.encoding_for_model(model_name)
    except Exception:
        try:
            fallback_name = model_name.split("/")[-1] if "/" in model_name else model_name
            enc = tiktoken.encoding_for_model(fallback_name)
        except Exception:
            enc = tiktoken.get_encoding("o200k_base")
    _TOKEN_ENCODER_CACHE[cache_key] = enc
    return enc


def _estimate_text_tokens(text: str, *, model_hint: str) -> Optional[int]:
    enc = _get_token_encoder(model_hint)
    if enc is None:
        return None
    try:
        return int(len(enc.encode(str(text or ""))))
    except Exception:
        return None


def _estimate_chat_input_tokens(
    *,
    system_prompt: str,
    user_prompt: str,
    model_hint: str,
) -> Optional[int]:
    system_tokens = _estimate_text_tokens(str(system_prompt or ""), model_hint=model_hint)
    user_tokens = _estimate_text_tokens(str(user_prompt or ""), model_hint=model_hint)
    if system_tokens is None or user_tokens is None:
        return None
    # Approximate OpenAI chat wrapper overhead for 2-message requests.
    return int(system_tokens + user_tokens + 9)


def _get_next_seq(root: Path) -> int:
    max_seq = 0
    if not root.exists():
        return 1
    for child in root.iterdir():
        if child.is_dir() and child.name.startswith("run_"):
            match = re.match(r"^run_(\d+)_", child.name)
            if not match:
                continue
            try:
                max_seq = max(max_seq, int(match.group(1)))
            except ValueError:
                continue
    return max_seq + 1


def _safe_tag(raw: str) -> str:
    tag = re.sub(r"[^a-zA-Z0-9_\\-]+", "_", str(raw or "").strip()).strip("_")
    return tag or "longmemeval"


def _parse_longmemeval_datetime(dt_str: str) -> datetime:
    s = str(dt_str or "").strip()
    m = re.search(r"(\d{4})/(\d{1,2})/(\d{1,2}).*?(\d{1,2}):(\d{2})", s)
    if not m:
        return datetime(2023, 5, 1, 12, 0, tzinfo=timezone.utc)
    y, mo, d, h, mi = (
        int(m.group(1)),
        int(m.group(2)),
        int(m.group(3)),
        int(m.group(4)),
        int(m.group(5)),
    )
    return datetime(y, mo, d, h, mi, tzinfo=timezone.utc)


def _format_qa_context(evidence: Sequence[Dict[str, Any]], *, limit: int) -> str:
    if not evidence:
        return "No memories were retrieved."
    lines: List[str] = []
    for idx, entry in enumerate(list(evidence)[: max(1, int(limit))], start=1):
        event_id = str(entry.get("event_id") or f"e{idx}")
        source = str(entry.get("source") or "unknown")
        timestamp = str(entry.get("timestamp") or "unknown")
        text = str(entry.get("text") or "").strip()
        lines.append(f"[{idx}] source={source} id={event_id} ts={timestamp}\n{text}")
    return "\n\n".join(lines)


def build_longmemeval_qa_prompts(
    *,
    prompt_template: PromptTemplate,
    question: str,
    evidence: Sequence[Dict[str, Any]],
) -> Tuple[str, str]:
    context = _format_qa_context(evidence, limit=len(list(evidence or [])) or 1)
    user_prompt = prompt_template.template.format(
        context=context,
        question=str(question or "").strip(),
    )
    return "", user_prompt


def build_binary_judge_prompts(
    *,
    prompt_template: BinaryJudgePromptTemplate,
    question: str,
    generated_answer: str,
    gold_answer: str,
) -> Tuple[str, str]:
    user_prompt = prompt_template.user_template.format(
        question=question or "",
        expected_answer=gold_answer or "",
        ai_response=generated_answer or "",
    )
    return str(prompt_template.system_prompt or ""), str(user_prompt)


def _load_items(path: Path) -> Tuple[Dict[str, Any], List[LongMemEvalItem]]:
    raw = json.loads(path.read_text(encoding="utf-8"))
    if isinstance(raw, dict) and isinstance(raw.get("items"), list):
        meta = dict(raw.get("meta") or {})
        items_raw = list(raw.get("items") or [])
    elif isinstance(raw, list):
        meta = {}
        items_raw = list(raw)
    else:
        raise ValueError("input must be a list or a dict with items")

    items: List[LongMemEvalItem] = []
    for idx, item in enumerate(items_raw):
        if not isinstance(item, dict):
            raise ValueError(f"item[{idx}] must be a dict")
        question_id = str(item.get("question_id") or "").strip()
        question_type = str(item.get("question_type") or "").strip()
        question = str(item.get("question") or "").strip()
        question_date = str(item.get("question_date") or "").strip()
        answer = str(item.get("answer") or "").strip()
        answer_session_ids = [str(x).strip() for x in (item.get("answer_session_ids") or []) if str(x).strip()]
        haystack_dates = [str(x).strip() for x in (item.get("haystack_dates") or []) if str(x).strip()]
        haystack_session_ids = [str(x).strip() for x in (item.get("haystack_session_ids") or []) if str(x).strip()]
        haystack_sessions = list(item.get("haystack_sessions") or [])
        if not question_id:
            raise ValueError(f"item[{idx}] missing question_id")
        if question_type not in QUESTION_TYPES:
            raise ValueError(f"item[{idx}] invalid question_type: {question_type}")
        if not (
            len(haystack_dates) == len(haystack_session_ids) == len(haystack_sessions)
        ):
            raise ValueError(
                f"item[{idx}] haystack lists not aligned: "
                f"dates={len(haystack_dates)} ids={len(haystack_session_ids)} sessions={len(haystack_sessions)}"
            )
        items.append(
            LongMemEvalItem(
                question_id=question_id,
                question_type=question_type,
                question=question,
                question_date=question_date,
                answer=answer,
                answer_session_ids=answer_session_ids,
                haystack_dates=haystack_dates,
                haystack_session_ids=haystack_session_ids,
                haystack_sessions=haystack_sessions,
            )
        )
    return meta, items


def _select_items(
    items: Sequence[LongMemEvalItem],
    *,
    offset: int,
    limit: int,
    question_types: Sequence[str],
    question_ids: Sequence[str],
) -> List[LongMemEvalItem]:
    selected = list(items)
    type_filter = {str(x).strip() for x in question_types if str(x).strip()}
    id_filter = {str(x).strip() for x in question_ids if str(x).strip()}
    if type_filter:
        selected = [item for item in selected if item.question_type in type_filter]
    if id_filter:
        selected = [item for item in selected if item.question_id in id_filter]
    if offset > 0:
        selected = selected[offset:]
    if limit > 0:
        selected = selected[:limit]
    return selected


def build_service_from_env() -> MemoryService:
    cfg = load_memory_config()
    vcfg = cfg.get("memory", {}).get("vector_store", {})
    gcfg = cfg.get("memory", {}).get("graph_store", {})
    rcfg = cfg.get("memory", {}).get("reliability", {})

    q_host = os.getenv("QDRANT_HOST") or vcfg.get("host", "127.0.0.1")
    q_port = os.getenv("QDRANT_PORT") or vcfg.get("port", 6333)
    q_api = os.getenv("QDRANT_API_KEY") or vcfg.get("api_key", "")
    qdr = QdrantStore(
        {
            "host": str(q_host),
            "port": int(q_port),
            "api_key": str(q_api),
            "collections": vcfg.get(
                "collections",
                {"text": "memory_text", "image": "memory_image", "audio": "memory_audio"},
            ),
            "embedding": vcfg.get("embedding", {}),
            "reliability": rcfg,
        }
    )

    n_uri = os.getenv("NEO4J_URI") or gcfg.get("uri", "bolt://127.0.0.1:7687")
    n_user = os.getenv("NEO4J_USER") or gcfg.get("user", "neo4j")
    n_pass = os.getenv("NEO4J_PASSWORD") or gcfg.get("password", "password")
    neo = Neo4jStore(
        {
            "uri": str(n_uri),
            "user": str(n_user),
            "password": str(n_pass),
            "reliability": rcfg,
        }
    )
    audit_path = os.getenv("MEMORY_AUDIT_SQLITE_PATH") or ":memory:"
    audit = AuditStore({"sqlite_path": str(audit_path)})
    return MemoryService(qdr, neo, audit)


def _resolve_runtime_api_key(spec: LLMRuntimeConfig) -> str:
    env_name = str(spec.api_key_env or "").strip() or _resolve_provider_default_api_env(spec.provider)
    return str(os.environ.get(env_name, "") or "").strip()


def build_qa_generate_from_spec(spec: LLMRuntimeConfig) -> Optional[Callable[[str, str], str]]:
    api_key = _resolve_runtime_api_key(spec)
    if not api_key:
        return None

    provider = str(spec.provider or "").strip().lower()
    base_url = spec.base_url or _resolve_provider_default_base_url(provider)

    if provider in {"openai", "openrouter", "dashscope", "qwen", "openai_compat", "openai-compatible", "openai_compatible"}:
        try:
            import openai
        except Exception:
            openai = None  # type: ignore[assignment]

        if openai is not None:
            client = openai.OpenAI(api_key=api_key, base_url=base_url)

            def _gen(system_prompt: str, user_prompt: str) -> str:
                kwargs: Dict[str, Any] = {
                    "model": spec.model,
                    "messages": [
                        {"role": "system", "content": system_prompt},
                        {"role": "user", "content": user_prompt},
                    ],
                    "temperature": float(spec.temperature),
                }
                if int(spec.max_tokens) > 0:
                    kwargs["max_tokens"] = int(spec.max_tokens)
                response = client.chat.completions.create(**kwargs)
                return str(response.choices[0].message.content or "")

            return _gen

    try:
        from modules.memory.application.llm_adapter import build_llm_from_byok

        adapter = build_llm_from_byok(
            provider=provider,
            model=spec.model,
            api_key=api_key,
            base_url=base_url,
        )
    except Exception:
        adapter = None
    if adapter is None:
        return None

    def _gen(system_prompt: str, user_prompt: str) -> str:
        return adapter.generate(
            [
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_prompt},
            ]
        )

    return _gen


def _load_llm_judge_module() -> Optional[Any]:
    try:
        judge_path = ROOT / "benchmark" / "evaluation" / "llm_judge.py"
        spec = importlib.util.spec_from_file_location("llm_judge_local", judge_path)
        if spec is None or spec.loader is None:
            return None
        module = importlib.util.module_from_spec(spec)
        sys.modules[spec.name] = module
        spec.loader.exec_module(module)  # type: ignore[call-arg]
        return module
    except Exception:
        return None


class FileBackedBinaryJudge:
    def __init__(
        self,
        *,
        judge_module: Any,
        llm_spec: LLMRuntimeConfig,
        prompt_template: BinaryJudgePromptTemplate,
    ) -> None:
        self._judge_module = judge_module
        self._llm_spec = llm_spec
        self._prompt_template = prompt_template

        JudgeConfig = getattr(judge_module, "JudgeConfig", None)
        if JudgeConfig is None:
            raise RuntimeError("JudgeConfig is unavailable from judge module.")

        provider = str(llm_spec.provider or "").strip().lower()
        backend = provider
        if provider == "qwen":
            backend = "dashscope"
        if backend not in {"openai", "openrouter", "anthropic", "gemini", "dashscope"}:
            raise ValueError(f"Unsupported judge backend: {provider}")

        api_key = _resolve_runtime_api_key(llm_spec)
        if not api_key:
            raise RuntimeError("Judge API key is missing.")

        self._config = JudgeConfig(  # type: ignore[call-arg]
            backend=backend,
            model=llm_spec.model,
            api_key=api_key,
            base_url=llm_spec.base_url,
            temperature=float(llm_spec.temperature),
            max_tokens=int(llm_spec.max_tokens),
        )

    def evaluate_binary(
        self,
        question: str,
        generated_answer: str,
        gold_answer: str,
    ) -> Any:
        user_prompt = self._prompt_template.user_template.format(
            question=question or "",
            expected_answer=gold_answer or "",
            ai_response=generated_answer or "",
        )

        backend = str(self._config.backend or "").strip().lower()
        if backend in {"openai", "openrouter"}:
            response = self._judge_module._call_openai(  # type: ignore[attr-defined]
                self._config, self._prompt_template.system_prompt, user_prompt
            )
        elif backend == "anthropic":
            response = self._judge_module._call_anthropic(  # type: ignore[attr-defined]
                self._config, self._prompt_template.system_prompt, user_prompt
            )
        elif backend == "gemini":
            response = self._judge_module._call_gemini(  # type: ignore[attr-defined]
                self._config, self._prompt_template.system_prompt, user_prompt
            )
        elif backend == "dashscope":
            response = self._judge_module._call_dashscope(  # type: ignore[attr-defined]
                self._config, self._prompt_template.system_prompt, user_prompt
            )
        else:
            raise ValueError(f"Unsupported judge backend: {backend}")

        return self._judge_module._parse_binary_judge_response(response)  # type: ignore[attr-defined]


def build_judge_from_spec(
    spec: LLMRuntimeConfig,
    *,
    prompt_template: BinaryJudgePromptTemplate,
) -> Optional[Any]:
    judge_mod = _load_llm_judge_module()
    if judge_mod is None:
        return None
    try:
        return FileBackedBinaryJudge(
            judge_module=judge_mod,
            llm_spec=spec,
            prompt_template=prompt_template,
        )
    except Exception:
        return None


def _question_user_id(prefix: str, item: LongMemEvalItem) -> str:
    return f"{str(prefix)}{item.question_id}"


def _build_session_turns(item: LongMemEvalItem, session_idx: int) -> Tuple[str, List[Dict[str, Any]], str]:
    session_id = item.haystack_session_ids[session_idx]
    dt_str = item.haystack_dates[session_idx]
    session_msgs = list(item.haystack_sessions[session_idx] or [])
    base_dt = _parse_longmemeval_datetime(dt_str)
    turns: List[Dict[str, Any]] = []
    for turn_idx, turn in enumerate(session_msgs, start=1):
        role = str(turn.get("role") or "Unknown").strip() or "Unknown"
        content = str(turn.get("content") or "").strip()
        if not content:
            continue
        ts = base_dt + timedelta(seconds=(turn_idx - 1) * 60)
        turns.append(
            {
                "dia_id": f"{session_id}_{turn_idx}",
                "speaker": role,
                "text": content,
                "timestamp_iso": ts.isoformat(),
                "session_idx": session_idx + 1,
                "session_date_time": dt_str,
                "blip_caption": None,
            }
        )
    return session_id, turns, base_dt.isoformat()


def _extract_session_id_from_event_id(event_id: object, known_session_ids: Sequence[str]) -> Optional[str]:
    raw = str(event_id or "").strip()
    if not raw:
        return None
    if raw in known_session_ids:
        return raw
    for session_id in sorted(known_session_ids, key=len, reverse=True):
        if raw.startswith(f"{session_id}_"):
            return session_id
    return None


def _compute_session_recall(
    gold_session_ids: Sequence[str],
    retrieved_event_ids: Sequence[object],
    known_session_ids: Sequence[str],
) -> Tuple[List[str], Optional[float]]:
    retrieved_session_ids: List[str] = []
    seen: set[str] = set()
    for event_id in retrieved_event_ids:
        session_id = _extract_session_id_from_event_id(event_id, known_session_ids)
        if session_id and session_id not in seen:
            seen.add(session_id)
            retrieved_session_ids.append(session_id)
    gold = [sid for sid in gold_session_ids if sid]
    if not gold:
        return retrieved_session_ids, None
    hits = sum(1 for sid in gold if sid in seen)
    return retrieved_session_ids, float(hits) / len(gold)


def _judge_vote_summary(raw_results: Sequence[Any]) -> Dict[str, Any]:
    labels = []
    serialized = []
    for result in raw_results:
        label = str(getattr(result, "label", "") or "").strip().upper()
        reasoning = str(getattr(result, "reasoning", "") or "").strip()
        if label:
            labels.append(label)
        serialized.append({"label": label, "reasoning": reasoning})
    correct_votes = sum(1 for label in labels if label == "CORRECT")
    wrong_votes = sum(1 for label in labels if label == "WRONG")
    verdict: Optional[bool]
    if correct_votes == wrong_votes == 0:
        verdict = None
    elif correct_votes > wrong_votes:
        verdict = True
    elif wrong_votes > correct_votes:
        verdict = False
    else:
        verdict = True if labels and labels[-1] == "CORRECT" else False
    return {
        "runs": len(serialized),
        "correct_votes": correct_votes,
        "wrong_votes": wrong_votes,
        "verdict": verdict,
        "raw": serialized,
    }


def _safe_debug_latency(debug: Dict[str, Any], key: str) -> Optional[float]:
    plan = debug.get("plan") if isinstance(debug, dict) else None
    if not isinstance(plan, dict):
        return None
    value = plan.get(key)
    try:
        return float(value) if value is not None else None
    except Exception:
        return None


async def run_ingest(
    *,
    svc: MemoryService,
    items: Sequence[LongMemEvalItem],
    tenant_id: str,
    memory_domain: str,
    user_prefix: str,
    ingest_concurrency: int,
    overwrite_existing: bool,
    extract: bool,
    llm_policy: str,
    graph_policy: str,
    output_dir: Path,
) -> Dict[str, Any]:
    ingest_path = output_dir / "ingest.jsonl"
    artifact_dir = output_dir / "artifacts" / "ingest"
    artifact_dir.mkdir(parents=True, exist_ok=True)
    ingest_path.write_text("", encoding="utf-8")

    question_failures = 0
    session_failures = 0
    sem = asyncio.Semaphore(max(1, int(ingest_concurrency)))
    lock = asyncio.Lock()
    total_items = len(items)
    progress_done = 0

    async def _run_one(item: LongMemEvalItem, fh: Any) -> None:
        nonlocal question_failures, session_failures, progress_done
        user_id = _question_user_id(user_prefix, item)
        session_results: List[Dict[str, Any]] = []
        failed_sessions = 0
        unexpected_error: Optional[str] = None

        async with sem:
            try:
                for session_idx in range(len(item.haystack_sessions)):
                    session_id, turns, reference_time_iso = _build_session_turns(item, session_idx)
                    started = time.perf_counter()
                    try:
                        result = await session_write(
                            svc,
                            tenant_id=str(tenant_id),
                            user_tokens=[user_id],
                            session_id=str(session_id),
                            turns=turns,
                            memory_domain=str(memory_domain),
                            overwrite_existing=bool(overwrite_existing),
                            extract=bool(extract),
                            llm_policy=str(llm_policy),
                            graph_policy=str(graph_policy),
                            reference_time_iso=str(reference_time_iso),
                        )
                        error = None
                    except Exception as exc:
                        result = {
                            "status": "failed",
                            "session_id": str(session_id),
                            "trace": {"error": f"{type(exc).__name__}: {str(exc)[:240]}"},
                        }
                        error = result["trace"]["error"]
                        failed_sessions += 1
                    session_results.append(
                        {
                            "session_id": str(session_id),
                            "session_date": item.haystack_dates[session_idx],
                            "turns": len(turns),
                            "elapsed_ms": (time.perf_counter() - started) * 1000.0,
                            "result": result,
                            "error": error,
                        }
                    )
            except Exception as exc:
                unexpected_error = f"{type(exc).__name__}: {str(exc)[:240]}"

        if unexpected_error and not session_results:
            failed_sessions = len(item.haystack_session_ids)

        artifact_path = artifact_dir / f"{item.question_id}.json"
        artifact = {
            "question_id": item.question_id,
            "question_type": item.question_type,
            "tenant_id": str(tenant_id),
            "memory_domain": str(memory_domain),
            "user_id": str(user_id),
            "session_count": len(item.haystack_session_ids),
            "failed_sessions": failed_sessions,
            "sessions": session_results,
        }
        if unexpected_error:
            artifact["unexpected_error"] = unexpected_error
        artifact_path.write_text(
            json.dumps(artifact, ensure_ascii=False, indent=2, default=str),
            encoding="utf-8",
        )

        row = {
            "question_id": item.question_id,
            "question_type": item.question_type,
            "user_id": user_id,
            "session_count": len(item.haystack_session_ids),
            "failed_sessions": failed_sessions,
            "artifact_path": str(artifact_path),
        }
        if unexpected_error:
            row["unexpected_error"] = unexpected_error

        async with lock:
            if failed_sessions:
                question_failures += 1
            session_failures += int(failed_sessions)
            fh.write(json.dumps(row, ensure_ascii=False, default=str) + "\n")
            fh.flush()
            progress_done += 1
            done = progress_done

        print(
            f"[ingest {done}/{total_items}] qid={item.question_id} "
            f"sessions={len(item.haystack_session_ids)} failed={failed_sessions}",
            flush=True,
        )

    with ingest_path.open("a", encoding="utf-8") as fh:
        tasks = [asyncio.create_task(_run_one(item, fh)) for item in items]
        task_results = await asyncio.gather(*tasks, return_exceptions=True)
        for task_result in task_results:
            if isinstance(task_result, BaseException):
                raise task_result

    summary = {
        "questions": len(items),
        "ingest_concurrency": max(1, int(ingest_concurrency)),
        "question_failures": question_failures,
        "session_failures": session_failures,
        "ingest_path": str(ingest_path),
    }
    (output_dir / "ingest_summary.json").write_text(
        json.dumps(summary, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    return summary


async def run_benchmark(
    *,
    svc: MemoryService,
    items: Sequence[LongMemEvalItem],
    experiment_cfg: ExperimentConfig,
    prompt_template: PromptTemplate,
    judge_prompt_template: BinaryJudgePromptTemplate,
    tenant_id: str,
    memory_domain: str,
    user_prefix: str,
    topk: int,
    concurrency: int,
    dialog_v2_reranker_override: Optional[Dict[str, Any]],
    strategy: str,
    backend: str,
    with_answer: bool,
    llm_policy: str,
    judge_enabled: bool,
    judge_required: bool,
    judge_runs: int,
    save_debug: bool,
    qa_without_evidence: bool,
    tkg_explain: bool,
    output_dir: Path,
) -> Dict[str, Any]:
    results_path = output_dir / "results.jsonl"
    artifact_dir = output_dir / "artifacts" / "benchmark"
    artifact_dir.mkdir(parents=True, exist_ok=True)
    results_path.write_text("", encoding="utf-8")

    qa_generate = build_qa_generate_from_spec(experiment_cfg.qa) if with_answer else None
    judge = (
        build_judge_from_spec(
            experiment_cfg.judge,
            prompt_template=judge_prompt_template,
        )
        if judge_enabled
        else None
    )
    if with_answer and qa_generate is None and str(llm_policy or "best_effort").lower() == "require":
        raise RuntimeError("QA model is required by config but is not available.")
    if judge_enabled and judge is None and judge_required:
        raise RuntimeError("judge is enabled but not configured")
    if judge_enabled and judge is None:
        print("warning: judge is not configured, accuracy will be skipped", flush=True)

    rows: List[Dict[str, Any]] = []
    sem = asyncio.Semaphore(max(1, int(concurrency)))
    lock = asyncio.Lock()
    total_items = len(items)
    progress_done = 0

    async def _run_one(item: LongMemEvalItem, fh: Any) -> None:
        nonlocal progress_done
        user_id = _question_user_id(user_prefix, item)
        error: Optional[str] = None
        response: Dict[str, Any] = {}
        pred_answer = ""
        verdict: Optional[bool] = None
        judge_votes: Optional[Dict[str, Any]] = None
        debug: Dict[str, Any] = {}
        evidence_details: List[Dict[str, Any]] = []
        retrieved_event_ids: List[str] = []
        retrieved_session_ids: List[str] = []
        session_recall: Optional[float] = None
        retrieval_latency_ms: Optional[float] = None
        qa_latency_ms: Optional[float] = None
        total_latency_ms: Optional[float] = None
        qa_input_tokens_est: Optional[int] = None
        qa_output_tokens_est: Optional[int] = None
        judge_input_tokens_est: Optional[int] = None
        total_input_tokens_est: Optional[int] = None

        async with sem:
            try:
                try:
                    response = await retrieval(
                        svc,
                        tenant_id=str(tenant_id),
                        user_tokens=[user_id],
                        query=str(item.question),
                        strategy=str(strategy),
                        memory_domain=str(memory_domain),
                        user_match="all",
                        run_id=None,
                        topk=int(topk),
                        debug=True,
                        with_answer=False,
                        task=str(item.question_type),
                        llm_policy=str(llm_policy),
                        backend=str(backend),
                        tkg_explain=bool(tkg_explain),
                        dialog_v2_reranker=(
                            dict(dialog_v2_reranker_override)
                            if isinstance(dialog_v2_reranker_override, dict)
                            else None
                        ),
                        time_hints={"question_date": str(item.question_date)},
                    )
                except Exception as exc:
                    error = f"retrieval_error: {type(exc).__name__}: {str(exc)[:240]}"

                retrieved_event_ids = list(response.get("evidence") or [])
                evidence_details = list(response.get("evidence_details") or [])
                retrieved_session_ids, session_recall = _compute_session_recall(
                    item.answer_session_ids,
                    retrieved_event_ids,
                    item.haystack_session_ids,
                )
                debug = dict(response.get("debug") or {}) if isinstance(response, dict) else {}
                retrieval_latency_ms = _safe_debug_latency(debug, "retrieval_latency_ms")
                total_latency_ms = retrieval_latency_ms

                if error is None and with_answer:
                    if not evidence_details:
                        pred_answer = "insufficient information"
                        qa_latency_ms = 0.0
                    elif qa_generate is None:
                        pred_answer = "Unable to answer in dummy mode."
                        qa_latency_ms = 0.0
                    else:
                        qa_evidence = [] if qa_without_evidence else evidence_details[: int(topk)]
                        system_prompt, user_prompt = build_longmemeval_qa_prompts(
                            prompt_template=prompt_template,
                            question=item.question,
                            evidence=qa_evidence,
                        )
                        qa_input_tokens_est = _estimate_chat_input_tokens(
                            system_prompt=system_prompt,
                            user_prompt=user_prompt,
                            model_hint=experiment_cfg.qa.model,
                        )
                        qa_started = time.perf_counter()
                        try:
                            pred_answer = str(
                                await asyncio.to_thread(qa_generate, system_prompt, user_prompt)
                            ).strip()
                        except Exception as exc:
                            error = f"qa_error: {type(exc).__name__}: {str(exc)[:240]}"
                            pred_answer = ""
                        qa_output_tokens_est = _estimate_text_tokens(
                            pred_answer,
                            model_hint=experiment_cfg.qa.model,
                        )
                        qa_latency_ms = (time.perf_counter() - qa_started) * 1000.0
                    if retrieval_latency_ms is not None or qa_latency_ms is not None:
                        total_latency_ms = float(retrieval_latency_ms or 0.0) + float(qa_latency_ms or 0.0)

                if error is None and with_answer and judge is not None:
                    raw_results = []
                    judge_system_prompt, judge_user_prompt = build_binary_judge_prompts(
                        prompt_template=judge_prompt_template,
                        question=item.question,
                        generated_answer=pred_answer,
                        gold_answer=item.answer,
                    )
                    judge_input_once = _estimate_chat_input_tokens(
                        system_prompt=judge_system_prompt,
                        user_prompt=judge_user_prompt,
                        model_hint=experiment_cfg.judge.model,
                    )
                    if judge_input_once is not None:
                        judge_input_tokens_est = int(judge_input_once * max(1, int(judge_runs)))
                    try:
                        for _ in range(max(1, int(judge_runs))):
                            raw_results.append(
                                await asyncio.to_thread(
                                    judge.evaluate_binary,
                                    item.question,
                                    pred_answer,
                                    item.answer,
                                )
                            )
                    except Exception as exc:
                        error = f"judge_error: {type(exc).__name__}: {str(exc)[:240]}"
                    if error is None:
                        judge_votes = _judge_vote_summary(raw_results)
                        verdict = judge_votes.get("verdict")
                elif error is None and with_answer and judge_enabled and judge is None:
                    verdict = None
            except Exception as exc:
                error = error or f"unexpected_error: {type(exc).__name__}: {str(exc)[:240]}"

        row: Dict[str, Any] = {
            "question_id": item.question_id,
            "question_type": item.question_type,
            "question": item.question,
            "question_date": item.question_date,
            "ground_truth": item.answer,
            "pred_answer": pred_answer,
            "verdict": verdict,
            "error": error,
            "answer_session_ids": list(item.answer_session_ids),
            "retrieved_session_ids": list(retrieved_session_ids),
            "retrieved_event_ids": list(retrieved_event_ids),
            "session_recall_at_k": session_recall,
            "retrieval_latency_ms": retrieval_latency_ms,
            "qa_latency_ms": qa_latency_ms,
            "total_latency_ms": total_latency_ms,
            "evidence_count": len(retrieved_event_ids),
        }
        if qa_input_tokens_est is not None:
            row["qa_input_tokens_est"] = int(qa_input_tokens_est)
        if qa_output_tokens_est is not None:
            row["qa_output_tokens_est"] = int(qa_output_tokens_est)
        if judge_input_tokens_est is not None:
            row["judge_input_tokens_est"] = int(judge_input_tokens_est)
        if qa_input_tokens_est is not None or judge_input_tokens_est is not None:
            row["total_input_tokens_est"] = int((qa_input_tokens_est or 0) + (judge_input_tokens_est or 0))
        if judge_votes is not None:
            row["judge_votes"] = judge_votes
        if save_debug and debug:
            row["debug"] = debug
            row["evidence_details"] = evidence_details

        artifact_path = artifact_dir / f"{item.question_id}.json"
        artifact_path.write_text(
            json.dumps(row, ensure_ascii=False, indent=2, default=str),
            encoding="utf-8",
        )
        row["artifact_path"] = str(artifact_path)

        async with lock:
            rows.append(row)
            fh.write(json.dumps(row, ensure_ascii=False, default=str) + "\n")
            fh.flush()
            progress_done += 1
            done = progress_done

        recall_str = "n/a" if session_recall is None else f"{session_recall:.3f}"
        print(
            f"[bench {done}/{total_items}] qid={item.question_id} "
            f"type={item.question_type} recall={recall_str} verdict={verdict}",
            flush=True,
        )

    with results_path.open("a", encoding="utf-8") as fh:
        tasks = [asyncio.create_task(_run_one(item, fh)) for item in items]
        task_results = await asyncio.gather(*tasks, return_exceptions=True)
        for task_result in task_results:
            if isinstance(task_result, BaseException):
                raise task_result

    return summarize_results(
        rows,
        tenant_id=tenant_id,
        memory_domain=memory_domain,
        topk=topk,
        concurrency=max(1, int(concurrency)),
        with_answer=with_answer,
        judge_enabled=bool(judge is not None),
        judge_runs=max(1, int(judge_runs)),
        results_path=results_path,
    )


def summarize_results(
    rows: Sequence[Dict[str, Any]],
    *,
    tenant_id: str,
    memory_domain: str,
    topk: int,
    concurrency: int,
    with_answer: bool,
    judge_enabled: bool,
    judge_runs: int,
    results_path: Path,
) -> Dict[str, Any]:
    by_type: Dict[str, Dict[str, int]] = {}
    recall_values: List[float] = []
    retrieval_latencies: List[float] = []
    qa_latencies: List[float] = []
    total_latencies: List[float] = []
    qa_input_tokens: List[int] = []
    qa_output_tokens: List[int] = []
    judge_input_tokens: List[int] = []
    total_input_tokens: List[int] = []
    abstention_rows = 0
    abstention_correct = 0
    judged = 0
    correct = 0
    errors = []

    for row in rows:
        qt = str(row.get("question_type") or "UNKNOWN")
        bucket = by_type.setdefault(qt, {"count": 0, "correct": 0, "errors": 0})
        bucket["count"] += 1
        verdict = row.get("verdict")
        if verdict is not None:
            judged += 1
            correct += int(bool(verdict))
            bucket["correct"] += int(bool(verdict))
        if row.get("error"):
            bucket["errors"] += 1
            errors.append(
                {
                    "question_id": row.get("question_id"),
                    "error": row.get("error"),
                }
            )
        recall = row.get("session_recall_at_k")
        if recall is not None:
            recall_values.append(float(recall))
        for key, target in (
            ("retrieval_latency_ms", retrieval_latencies),
            ("qa_latency_ms", qa_latencies),
            ("total_latency_ms", total_latencies),
        ):
            value = row.get(key)
            if value is not None:
                target.append(float(value))
        for key, target in (
            ("qa_input_tokens_est", qa_input_tokens),
            ("qa_output_tokens_est", qa_output_tokens),
            ("judge_input_tokens_est", judge_input_tokens),
            ("total_input_tokens_est", total_input_tokens),
        ):
            value = row.get(key)
            if value is not None:
                target.append(int(value))
        if str(row.get("question_id") or "").endswith("_abs"):
            abstention_rows += 1
            abstention_correct += int(bool(verdict))

    by_type_summary = {
        qt: {
            "count": bucket["count"],
            "correct": bucket["correct"],
            "errors": bucket["errors"],
            "accuracy": (bucket["correct"] / bucket["count"]) if bucket["count"] else None,
        }
        for qt, bucket in sorted(by_type.items())
    }

    return {
        "tenant_id": str(tenant_id),
        "memory_domain": str(memory_domain),
        "rows": len(rows),
        "topk": int(topk),
        "concurrency": int(concurrency),
        "with_answer": bool(with_answer),
        "judge_enabled": bool(judge_enabled),
        "judge_runs": int(judge_runs),
        "results_path": str(results_path),
        "accuracy": {
            "judged": judged,
            "correct": correct,
            "overall": (correct / judged) if judged else None,
            "by_question_type": by_type_summary,
            "abstention_count": abstention_rows,
            "abstention_accuracy": (abstention_correct / abstention_rows) if abstention_rows else None,
        },
        "recall": {
            "mean_session_recall_at_k": (sum(recall_values) / len(recall_values)) if recall_values else None,
            "session_hit_rate_at_k": (
                sum(1 for value in recall_values if value > 0.0) / len(recall_values)
            ) if recall_values else None,
        },
        "latency_ms": {
            "retrieval": _latency_stats(retrieval_latencies),
            "qa": _latency_stats(qa_latencies),
            "total": _latency_stats(total_latencies),
        },
        "token_estimates": {
            "qa_input": _token_stats(qa_input_tokens),
            "qa_output": _token_stats(qa_output_tokens),
            "judge_input": _token_stats(judge_input_tokens),
            "total_input": _token_stats(total_input_tokens),
        },
        "errors": {
            "count": len(errors),
            "examples": errors[:20],
        },
    }


def build_aggregate_payload(
    *,
    run_meta: Dict[str, Any],
    ingest_summary: Optional[Dict[str, Any]],
    benchmark_summary: Optional[Dict[str, Any]],
) -> Dict[str, Any]:
    benchmark = dict(benchmark_summary or {})
    ingest = dict(ingest_summary or {})
    query_rows = int(benchmark.get("rows") or 0)
    judged = int(((benchmark.get("accuracy") or {}).get("judged") or 0))
    correct = int(((benchmark.get("accuracy") or {}).get("correct") or 0))
    errors = dict(benchmark.get("errors") or {})

    return {
        "dataset": "LongMemEval-S cleaned",
        "meta": {
            "timestamp": datetime.now().isoformat(),
            "experiment_name": run_meta.get("experiment_name"),
            "experiment_config_path": run_meta.get("experiment_config_path"),
            "input_path": run_meta.get("input_path"),
            "tenant_id": run_meta.get("tenant_id"),
            "memory_domain": run_meta.get("memory_domain"),
            "mode": run_meta.get("mode"),
            "selection": dict(run_meta.get("selection") or {}),
            "benchmark": dict(run_meta.get("benchmark") or {}),
        },
        "queries": query_rows,
        "completed_queries": query_rows,
        "judge_enabled": bool(benchmark.get("judge_enabled")),
        "judged": judged,
        "correct": correct,
        "accuracy": ((correct / judged) if judged else None),
        "retrieval_failures": int(errors.get("count") or 0),
        "qa_failures": 0,
        "unexpected_failures": 0,
        "ingest": ingest,
        "benchmark": benchmark,
        "partial": bool((errors.get("count") or 0) > 0),
    }


def render_report_md(aggregate: Dict[str, Any]) -> str:
    meta = aggregate.get("meta") if isinstance(aggregate.get("meta"), dict) else {}
    benchmark = aggregate.get("benchmark") if isinstance(aggregate.get("benchmark"), dict) else {}
    accuracy = benchmark.get("accuracy") if isinstance(benchmark.get("accuracy"), dict) else {}
    recall = benchmark.get("recall") if isinstance(benchmark.get("recall"), dict) else {}
    latency = benchmark.get("latency_ms") if isinstance(benchmark.get("latency_ms"), dict) else {}
    token_estimates = benchmark.get("token_estimates") if isinstance(benchmark.get("token_estimates"), dict) else {}
    by_type = accuracy.get("by_question_type") if isinstance(accuracy.get("by_question_type"), dict) else {}
    qa_prompt = ((meta.get("benchmark") or {}) if isinstance(meta.get("benchmark"), dict) else {}).get("qa_prompt")
    judge_prompt = ((meta.get("benchmark") or {}) if isinstance(meta.get("benchmark"), dict) else {}).get("judge_prompt")
    reranker = ((meta.get("benchmark") or {}) if isinstance(meta.get("benchmark"), dict) else {}).get("dialog_v2_reranker")

    lines: List[str] = []
    lines.append("# LongMemEval E2E Report")
    lines.append("")
    lines.append("## Summary")
    lines.append(f"- experiment_name: `{meta.get('experiment_name')}`")
    lines.append(f"- tenant_id: `{meta.get('tenant_id')}`")
    lines.append(f"- mode: `{meta.get('mode')}`")
    lines.append(f"- queries: `{aggregate.get('queries')}`")
    if benchmark.get("concurrency") is not None:
        lines.append(f"- concurrency: `{benchmark.get('concurrency')}`")
    lines.append(f"- judge_enabled: `{aggregate.get('judge_enabled')}`")
    if accuracy.get("overall") is not None:
        lines.append(f"- judge_accuracy: `{float(accuracy.get('overall')):.4f}`")
    if recall.get("mean_session_recall_at_k") is not None:
        lines.append(f"- mean_session_recall_at_k: `{float(recall.get('mean_session_recall_at_k')):.4f}`")
    if recall.get("session_hit_rate_at_k") is not None:
        lines.append(f"- session_hit_rate_at_k: `{float(recall.get('session_hit_rate_at_k')):.4f}`")
    lines.append(f"- abstention_count: `{accuracy.get('abstention_count')}`")
    if accuracy.get("abstention_accuracy") is not None:
        lines.append(f"- abstention_accuracy: `{float(accuracy.get('abstention_accuracy')):.4f}`")
    lines.append(f"- retrieval_failures: `{aggregate.get('retrieval_failures')}`")
    lines.append("")

    lines.append("## Prompting")
    if isinstance(qa_prompt, dict):
        lines.append(f"- qa_prompt.style: `{qa_prompt.get('style')}`")
        lines.append(f"- qa_prompt.path: `{qa_prompt.get('path')}`")
    if isinstance(judge_prompt, dict):
        lines.append(f"- judge_prompt.style: `{judge_prompt.get('style')}`")
        lines.append(f"- judge_prompt.system_path: `{judge_prompt.get('system_path')}`")
        lines.append(f"- judge_prompt.user_path: `{judge_prompt.get('user_path')}`")
    if isinstance(reranker, dict):
        lines.append(f"- dialog_v2_reranker: `{json.dumps(reranker, ensure_ascii=False, sort_keys=True)}`")
    lines.append("")

    lines.append("## Accuracy By Question Type")
    for question_type, bucket in sorted(by_type.items()):
        if not isinstance(bucket, dict):
            continue
        acc = bucket.get("accuracy")
        acc_str = f"{float(acc):.4f}" if acc is not None else "n/a"
        lines.append(
            f"- {question_type}: {bucket.get('correct')}/{bucket.get('count')} accuracy={acc_str} errors={bucket.get('errors')}"
        )
    lines.append("")

    lines.append("## Latency (ms)")
    for name in ("retrieval", "qa", "total"):
        stats = latency.get(name) if isinstance(latency, dict) else None
        if not isinstance(stats, dict) or not stats.get("count"):
            continue
        lines.append(
            f"- {name}: count={stats.get('count')} mean={float(stats.get('mean_ms')):.2f} "
            f"p50={float(stats.get('p50_ms')):.2f} p95={float(stats.get('p95_ms')):.2f}"
        )
    lines.append("")

    lines.append("## Token Estimates")
    for name in ("qa_input", "qa_output", "judge_input", "total_input"):
        stats = token_estimates.get(name) if isinstance(token_estimates, dict) else None
        if not isinstance(stats, dict) or not stats.get("count"):
            continue
        lines.append(
            f"- {name}: count={stats.get('count')} mean={float(stats.get('mean_tokens')):.2f} "
            f"p50={float(stats.get('p50_tokens')):.2f} p95={float(stats.get('p95_tokens')):.2f} "
            f"total={int(stats.get('total_tokens') or 0)}"
        )
    lines.append("")

    errors = benchmark.get("errors") if isinstance(benchmark.get("errors"), dict) else {}
    examples = list(errors.get("examples") or []) if isinstance(errors, dict) else []
    if examples:
        lines.append("## Error Examples")
        for item in examples[:20]:
            if not isinstance(item, dict):
                continue
            lines.append(f"- `{item.get('question_id')}`: {item.get('error')}")
        lines.append("")

    return "\n".join(lines).rstrip() + "\n"


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="LongMemEval-S local benchmark: session-level ingest, user-level retrieval, judge-based evaluation."
    )
    parser.add_argument("--experiment-config", type=str, default=str(_default_experiment_config_path()))
    parser.add_argument("--input", type=str, default="")
    parser.add_argument("--output-dir", type=str, default="")
    parser.add_argument("--run-tag", type=str, default="")
    parser.add_argument("--mode", type=str, default="all", choices=["ingest", "benchmark", "all"])
    parser.add_argument("--tenant", type=str, default="auto")
    parser.add_argument("--memory-domain", type=str, default="longmemeval_s_cleaned")
    parser.add_argument("--user-prefix", type=str, default="lme_user_")
    parser.add_argument("--config-profile", type=str, default="")
    parser.add_argument("--limit", type=int, default=0)
    parser.add_argument("--offset", type=int, default=0)
    parser.add_argument("--question-type", action="append", default=[])
    parser.add_argument("--question-id", action="append", default=[])
    parser.add_argument("--overwrite-existing", action="store_true")
    parser.add_argument("--extract", action="store_true")
    parser.add_argument("--llm-policy", type=str, default="require", choices=["require", "best_effort"])
    parser.add_argument("--graph-policy", type=str, default="best_effort", choices=["require", "best_effort"])
    parser.add_argument("--topk", type=int, default=0)
    parser.add_argument("--ingest-concurrency", type=int, default=0)
    parser.add_argument("--concurrency", type=int, default=0)
    parser.add_argument("--strategy", type=str, default="dialog_v2", choices=["dialog_v1", "dialog_v2"])
    parser.add_argument("--backend", type=str, default="tkg", choices=["tkg", "memory"])
    parser.add_argument("--dialog-v2-reranker-enabled", action="store_true")
    parser.add_argument("--dialog-v2-reranker-engine", default=None)
    parser.add_argument("--dialog-v2-reranker-stage", default=None)
    parser.add_argument("--dialog-v2-reranker-score-mode", default=None)
    parser.add_argument("--dialog-v2-reranker-llm-kind", default=None)
    parser.add_argument("--dialog-v2-reranker-pool-size", default=None, type=int)
    parser.add_argument("--dialog-v2-reranker-weight-base", default=None, type=float)
    parser.add_argument("--dialog-v2-reranker-weight-rerank", default=None, type=float)
    parser.add_argument("--dialog-v2-reranker-instruct", default=None)
    parser.add_argument("--no-with-answer", action="store_true")
    parser.add_argument("--judge-runs", type=int, default=0)
    parser.add_argument("--judge-required", action="store_true")
    parser.add_argument("--save-debug", action="store_true")
    parser.add_argument("--qa-without-evidence", action="store_true")
    parser.add_argument("--no-tkg-explain", action="store_true")
    parser.add_argument("--keep-proxies", action="store_true")
    judge_group = parser.add_mutually_exclusive_group()
    judge_group.add_argument("--judge", dest="judge", action="store_true")
    judge_group.add_argument("--no-judge", dest="judge", action="store_false")
    parser.set_defaults(judge=True)
    return parser.parse_args()


async def _main_async(args: argparse.Namespace) -> int:
    if str(getattr(args, "config_profile", "") or "").strip():
        os.environ["MEMORY_CONFIG_PROFILE"] = str(args.config_profile).strip()

    if not bool(args.keep_proxies):
        for key in ["http_proxy", "https_proxy", "HTTP_PROXY", "HTTPS_PROXY", "all_proxy", "ALL_PROXY"]:
            os.environ.pop(key, None)
        os.environ.setdefault("NO_PROXY", "localhost,127.0.0.1")

    experiment_config_path = Path(str(args.experiment_config)).expanduser().resolve()
    experiment_cfg = load_experiment_config(experiment_config_path)
    dialog_v2_reranker_override = _build_dialog_v2_reranker_override(args)
    prompt_template = load_prompt_template(
        experiment_cfg.qa_prompt_path,
        style_name=experiment_cfg.qa_style,
    )
    judge_prompt_template = load_binary_judge_prompt_template(
        style_name=experiment_cfg.judge_style,
        system_path=experiment_cfg.judge_system_prompt_path,
        user_path=experiment_cfg.judge_user_prompt_path,
    )

    input_path = (
        Path(str(args.input)).expanduser().resolve()
        if str(args.input).strip()
        else experiment_cfg.input_path.resolve()
    )
    meta, items = _load_items(input_path)
    selected = _select_items(
        items,
        offset=max(0, int(args.offset)),
        limit=max(0, int(args.limit)),
        question_types=list(args.question_type or []),
        question_ids=list(args.question_id or []),
    )

    topk = max(1, int(args.topk)) if int(args.topk) > 0 else int(experiment_cfg.topk)
    ingest_concurrency = (
        max(1, int(args.ingest_concurrency))
        if int(args.ingest_concurrency) > 0
        else int(experiment_cfg.ingest_concurrency)
    )
    concurrency = (
        max(1, int(args.concurrency))
        if int(args.concurrency) > 0
        else int(experiment_cfg.concurrency)
    )
    judge_runs = (
        max(1, int(args.judge_runs))
        if int(args.judge_runs) > 0
        else int(experiment_cfg.judge_runs)
    )

    if str(args.output_dir).strip():
        output_dir = Path(str(args.output_dir)).expanduser().resolve()
    else:
        dest_root = _default_output_root()
        seq = _get_next_seq(dest_root)
        ts = _now_stamp()
        if str(args.run_tag or "").strip():
            tag = _safe_tag(str(args.run_tag))
        elif list(args.question_type or []):
            tag = _safe_tag("_".join(str(x) for x in list(args.question_type or [])))
        else:
            tag = _safe_tag(experiment_cfg.name)
        output_dir = (dest_root / f"run_{seq:03d}_{ts}_{tag}").resolve()
    output_dir.mkdir(parents=True, exist_ok=True)

    tenant_id = str(args.tenant).strip()
    if tenant_id.lower() in {"", "auto"}:
        tenant_id = f"longmemeval_s_{_now_stamp()}"

    os.environ["MEMORY_AUDIT_SQLITE_PATH"] = str(output_dir / "audit.db")
    svc = build_service_from_env()

    run_meta = {
        "experiment_config_path": str(experiment_config_path),
        "experiment_name": experiment_cfg.name,
        "dataset_meta": meta,
        "input_path": str(input_path),
        "selected_items": len(selected),
        "tenant_id": tenant_id,
        "memory_domain": str(args.memory_domain),
        "mode": str(args.mode),
        "selection": {
            "offset": int(args.offset),
            "limit": int(args.limit),
            "question_types": list(args.question_type or []),
            "question_ids": list(args.question_id or []),
        },
        "run_tag": str(args.run_tag or ""),
        "ingest": {
            "concurrency": int(ingest_concurrency),
            "overwrite_existing": bool(args.overwrite_existing),
            "extract": bool(args.extract),
            "llm_policy": str(args.llm_policy),
            "graph_policy": str(args.graph_policy),
        },
        "benchmark": {
            "topk": int(topk),
            "concurrency": int(concurrency),
            "strategy": str(args.strategy),
            "backend": str(args.backend),
            "tkg_explain": not bool(args.no_tkg_explain),
            "dialog_v2_reranker": (
                dict(dialog_v2_reranker_override)
                if isinstance(dialog_v2_reranker_override, dict)
                else None
            ),
            "with_answer": not bool(args.no_with_answer),
            "qa_without_evidence": bool(args.qa_without_evidence),
            "judge": bool(args.judge),
            "judge_runs": int(judge_runs),
            "qa_model": {
                "provider": experiment_cfg.qa.provider,
                "model": experiment_cfg.qa.model,
                "base_url": experiment_cfg.qa.base_url,
            },
            "judge_model": {
                "provider": experiment_cfg.judge.provider,
                "model": experiment_cfg.judge.model,
                "base_url": experiment_cfg.judge.base_url,
                "protocol": experiment_cfg.judge_protocol,
                "implementation": experiment_cfg.judge_implementation,
            },
            "qa_prompt": {
                "style": prompt_template.style_name,
                "path": str(prompt_template.path),
            },
            "judge_prompt": {
                "style": judge_prompt_template.style_name,
                "system_path": str(judge_prompt_template.system_path),
                "user_path": str(judge_prompt_template.user_path),
            },
        },
    }
    (output_dir / "run_meta.json").write_text(
        json.dumps(run_meta, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )

    if not selected:
        raise RuntimeError("no items selected")

    ingest_summary: Optional[Dict[str, Any]] = None
    benchmark_summary: Optional[Dict[str, Any]] = None

    if str(args.mode) in {"ingest", "all"}:
        ingest_summary = await run_ingest(
            svc=svc,
            items=selected,
            tenant_id=tenant_id,
            memory_domain=str(args.memory_domain),
            user_prefix=str(args.user_prefix),
            ingest_concurrency=int(ingest_concurrency),
            overwrite_existing=bool(args.overwrite_existing),
            extract=bool(args.extract),
            llm_policy=str(args.llm_policy),
            graph_policy=str(args.graph_policy),
            output_dir=output_dir,
        )

    if str(args.mode) in {"benchmark", "all"}:
        benchmark_summary = await run_benchmark(
            svc=svc,
            items=selected,
            experiment_cfg=experiment_cfg,
            prompt_template=prompt_template,
            judge_prompt_template=judge_prompt_template,
            tenant_id=tenant_id,
            memory_domain=str(args.memory_domain),
            user_prefix=str(args.user_prefix),
            topk=int(topk),
            concurrency=int(concurrency),
            dialog_v2_reranker_override=dialog_v2_reranker_override,
            strategy=str(args.strategy),
            backend=str(args.backend),
            with_answer=not bool(args.no_with_answer),
            llm_policy=str(args.llm_policy),
            judge_enabled=bool(args.judge),
            judge_required=bool(args.judge_required),
            judge_runs=int(judge_runs),
            save_debug=bool(args.save_debug),
            qa_without_evidence=bool(args.qa_without_evidence),
            tkg_explain=not bool(args.no_tkg_explain),
            output_dir=output_dir,
        )
        benchmark_summary["experiment"] = {
            "name": experiment_cfg.name,
            "concurrency": int(concurrency),
            "dialog_v2_reranker": (
                dict(dialog_v2_reranker_override)
                if isinstance(dialog_v2_reranker_override, dict)
                else None
            ),
            "qa_model": {
                "provider": experiment_cfg.qa.provider,
                "model": experiment_cfg.qa.model,
                "base_url": experiment_cfg.qa.base_url,
            },
            "judge_model": {
                "provider": experiment_cfg.judge.provider,
                "model": experiment_cfg.judge.model,
                "base_url": experiment_cfg.judge.base_url,
                "protocol": experiment_cfg.judge_protocol,
            },
            "qa_prompt": {
                "style": prompt_template.style_name,
                "path": str(prompt_template.path),
            },
            "judge_prompt": {
                "style": judge_prompt_template.style_name,
                "system_path": str(judge_prompt_template.system_path),
                "user_path": str(judge_prompt_template.user_path),
            },
        }
        (output_dir / "summary.json").write_text(
            json.dumps(benchmark_summary, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
        print(f"summary -> {output_dir / 'summary.json'}", flush=True)

    aggregate = build_aggregate_payload(
        run_meta=run_meta,
        ingest_summary=ingest_summary,
        benchmark_summary=benchmark_summary,
    )
    aggregate_path = output_dir / "aggregate.json"
    report_path = output_dir / "report.md"
    aggregate_path.write_text(json.dumps(aggregate, ensure_ascii=False, indent=2), encoding="utf-8")
    report_path.write_text(render_report_md(aggregate), encoding="utf-8")
    print(f"aggregate -> {aggregate_path}", flush=True)
    print(f"report -> {report_path}", flush=True)

    print(f"output_dir -> {output_dir}", flush=True)
    return 0


def main() -> int:
    args = parse_args()
    return asyncio.run(_main_async(args))


if __name__ == "__main__":
    raise SystemExit(main())
