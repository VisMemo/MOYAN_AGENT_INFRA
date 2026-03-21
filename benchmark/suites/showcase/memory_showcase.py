#!/usr/bin/env python3
from __future__ import annotations

"""Product-facing Memory showcase runner.

Goal:
- User only provides an API token.
- Script injects a built-in multi-session Chinese memory pack.
- Script asks a curated set of QA questions.
- Script writes a single Markdown report with objective metrics and curated examples.

Example:
  python memory_showcase.py --api-token <YOUR_TOKEN>
"""

import argparse
import asyncio
import json
import os
import re
import sys
import time
import unicodedata
import uuid
from collections import defaultdict
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Tuple

try:
    from dotenv import load_dotenv
except Exception:  # pragma: no cover - optional convenience dependency
    def load_dotenv(*_args: Any, **_kwargs: Any) -> bool:
        return False

_ROOT = Path(__file__).resolve().parents[3]
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))

load_dotenv(_ROOT / ".env")

try:
    import httpx
except Exception as exc:  # pragma: no cover - import-time dependency guard
    raise SystemExit(
        "Missing dependency 'httpx'. Install requirements.txt "
        "or run setup_env.sh first."
    ) from exc


HARD_CODED_DEFAULT_BASE_URL = "https://zdfdulpnyaci.sealoshzh.site/api/v1/memory"
DEFAULT_BASE_URL = (
    os.getenv("MEMORY_SHOWCASE_BASE_URL")
    or os.getenv("MEMORY_API_BASE_URL")
    or HARD_CODED_DEFAULT_BASE_URL
)
DEFAULT_API_TOKEN_HEADER = os.getenv("MEMORY_SHOWCASE_API_TOKEN_HEADER", "X-API-Token")
ENV_TENANT_ID = os.getenv("MEMORY_SHOWCASE_TENANT", "")
DEFAULT_PACK_PATH = Path(__file__).resolve().with_name("showcase_pack_v1.json")
DEFAULT_SHOWCASE_DIR = Path(__file__).resolve().parent
_NORM_RE = re.compile(r"[^\w\u4e00-\u9fff]+", flags=re.UNICODE)


def _is_writable_dir(path: Path) -> bool:
    try:
        path.mkdir(parents=True, exist_ok=True)
        probe = path / ".showcase_write_probe"
        probe.write_text("ok", encoding="utf-8")
        probe.unlink(missing_ok=True)
        return True
    except Exception:
        return False


def _resolve_default_output_root() -> Path:
    env_value = str(os.getenv("MEMORY_SHOWCASE_OUTPUT_ROOT") or "").strip()
    if env_value:
        return Path(env_value).expanduser()

    showcase_output = DEFAULT_SHOWCASE_DIR / "outputs"
    if _is_writable_dir(showcase_output):
        return showcase_output
    return showcase_output


DEFAULT_OUTPUT_ROOT = _resolve_default_output_root()


@dataclass(frozen=True)
class QuerySpec:
    query_id: str
    category: str
    display_title: str
    question: str
    gold_answer: str
    aliases_any: Tuple[str, ...]
    require_all: Tuple[str, ...]
    why_this_matters: str


@dataclass(frozen=True)
class QueryScore:
    correct: bool
    matched_aliases: Tuple[str, ...]
    missing_required: Tuple[str, ...]


@dataclass(frozen=True)
class QueryResult:
    query: QuerySpec
    answer: str
    correct: bool
    latency_ms: float
    retrieval_latency_ms: Optional[float]
    qa_latency_ms: Optional[float]
    remote_total_latency_ms: Optional[float]
    prompt_tokens: Optional[float]
    completion_tokens: Optional[float]
    total_cost_usd: Optional[float]
    evidence_details: Tuple[Dict[str, Any], ...]
    commentary: str
    matched_aliases: Tuple[str, ...]
    missing_required: Tuple[str, ...]
    error: Optional[str] = None
    judge_label: Optional[str] = None
    judge_reasoning: Optional[str] = None
    judge_latency_ms: Optional[float] = None
    judge_error: Optional[str] = None


def _normalize_text(value: str) -> str:
    s = unicodedata.normalize("NFKC", str(value or "")).strip().lower()
    s = s.replace("星期日", "周日").replace("星期天", "周日")
    s = s.replace("星期一", "周一").replace("星期二", "周二").replace("星期三", "周三")
    s = s.replace("星期四", "周四").replace("星期五", "周五").replace("星期六", "周六")
    return _NORM_RE.sub("", s)


def _latency_stats(values: Sequence[float]) -> Dict[str, Any]:
    xs = sorted(float(v) for v in values if v is not None)
    if not xs:
        return {"count": 0}

    def _pct(p: float) -> float:
        if len(xs) == 1:
            return xs[0]
        k = (len(xs) - 1) * p
        lo = int(k)
        hi = min(lo + 1, len(xs) - 1)
        if lo == hi:
            return xs[lo]
        return xs[lo] * (hi - k) + xs[hi] * (k - lo)

    return {
        "count": len(xs),
        "mean_ms": sum(xs) / len(xs),
        "min_ms": xs[0],
        "max_ms": xs[-1],
        "p50_ms": _pct(0.50),
        "p95_ms": _pct(0.95),
    }


def _scalar_mean(values: Sequence[Optional[float]]) -> Optional[float]:
    xs = [float(v) for v in values if v is not None]
    if not xs:
        return None
    return sum(xs) / len(xs)


def _get_usage_field(res: Dict[str, Any], path: Sequence[str]) -> Optional[float]:
    cur: Any = res.get("usage")
    for key in path:
        if not isinstance(cur, dict):
            return None
        cur = cur.get(key)
    if cur is None:
        return None
    try:
        return float(cur)
    except Exception:
        return None


def _get_debug_plan_field(res: Dict[str, Any], key: str) -> Optional[float]:
    cur: Any = res.get("debug")
    if not isinstance(cur, dict):
        return None
    plan = cur.get("plan")
    if not isinstance(plan, dict):
        return None
    value = plan.get(key)
    if value is None:
        return None
    try:
        return float(value)
    except Exception:
        return None


def _get_executed_calls(res: Dict[str, Any]) -> Tuple[Dict[str, Any], ...]:
    cur: Any = res.get("debug")
    if not isinstance(cur, dict):
        return tuple()
    calls = cur.get("executed_calls")
    if not isinstance(calls, list):
        return tuple()
    return tuple(item for item in calls if isinstance(item, dict))


def _derive_retrieval_latency_ms(res: Dict[str, Any]) -> Optional[float]:
    calls = _get_executed_calls(res)
    call_latencies: List[float] = []
    for item in calls:
        value = item.get("latency_ms")
        try:
            call_latencies.append(float(value))
        except Exception:
            continue
    if call_latencies:
        return float(sum(call_latencies))

    total_ms = _get_debug_plan_field(res, "total_latency_ms")
    qa_ms = _get_debug_plan_field(res, "qa_latency_ms")
    plan_ms = _get_debug_plan_field(res, "retrieval_latency_ms")
    if total_ms is not None and qa_ms is not None:
        return max(0.0, float(total_ms) - float(qa_ms))
    if plan_ms is not None and qa_ms is not None:
        return max(0.0, float(plan_ms) - float(qa_ms))
    return plan_ms


def _derive_remote_total_latency_ms(
    res: Dict[str, Any],
    *,
    retrieval_latency_ms: Optional[float],
    qa_latency_ms: Optional[float],
) -> Optional[float]:
    total_ms = _get_debug_plan_field(res, "total_latency_ms")
    if total_ms is not None:
        derived_total = (float(retrieval_latency_ms or 0.0) + float(qa_latency_ms or 0.0))
        if derived_total > float(total_ms):
            return derived_total
        return float(total_ms)
    if retrieval_latency_ms is None and qa_latency_ms is None:
        return None
    return float(retrieval_latency_ms or 0.0) + float(qa_latency_ms or 0.0)


def _effective_retrieval_latency(row: QueryResult) -> float:
    if row.retrieval_latency_ms is not None:
        return float(row.retrieval_latency_ms)
    return float(row.latency_ms)


def _judge_is_correct(row: QueryResult) -> bool:
    return str(row.judge_label or "").strip().upper() == "CORRECT"


def _judge_is_scored(row: QueryResult) -> bool:
    return row.judge_label is not None


def _judge_is_unscored(row: QueryResult) -> bool:
    return row.judge_label is None and row.judge_error is not None


def _judge_enabled(rows: Sequence[QueryResult]) -> bool:
    return any(
        row.judge_label is not None
        or row.judge_error is not None
        or row.judge_latency_ms is not None
        for row in rows
    )


def _judge_summary(rows: Sequence[QueryResult]) -> Dict[str, int]:
    scored = [row for row in rows if _judge_is_scored(row)]
    return {
        "scored_total": len(scored),
        "correct": sum(1 for row in scored if _judge_is_correct(row)),
        "unscored": sum(1 for row in rows if _judge_is_unscored(row)),
    }


def _display_is_correct(row: QueryResult, *, judge_enabled: bool) -> bool:
    if judge_enabled:
        return _judge_is_correct(row)
    return bool(row.correct)


def _build_judge_from_memory_config() -> Optional[Any]:
    try:
        from benchmark.shared.evaluation import JudgeConfig, LLMJudge
        from modules.memory.application.config import get_llm_selection, load_memory_config
    except Exception:
        return None

    try:
        cfg = load_memory_config()
        sel = get_llm_selection(cfg, "judge")
        provider = str(sel.get("provider") or "").strip().lower()
        model = str(sel.get("model") or "").strip()
        if not provider or not model:
            return None
        backend = provider
        if provider == "qwen":
            backend = "dashscope"
        if backend not in {"openai", "openrouter", "anthropic", "gemini", "dashscope"}:
            return None
        return LLMJudge(JudgeConfig(backend=backend, model=model))
    except Exception:
        return None


def _query_result_to_dict(row: QueryResult) -> Dict[str, Any]:
    return {
        "query_id": row.query.query_id,
        "category": row.query.category,
        "display_title": row.query.display_title,
        "question": row.query.question,
        "gold_answer": row.query.gold_answer,
        "answer": row.answer,
        "rule_correct": bool(row.correct),
        "judge_label": row.judge_label,
        "judge_correct": _judge_is_correct(row) if row.judge_label is not None else None,
        "judge_reasoning": row.judge_reasoning,
        "judge_latency_ms": row.judge_latency_ms,
        "judge_error": row.judge_error,
        "latency_ms": row.latency_ms,
        "retrieval_latency_ms": row.retrieval_latency_ms,
        "qa_latency_ms": row.qa_latency_ms,
        "remote_total_latency_ms": row.remote_total_latency_ms,
        "prompt_tokens": row.prompt_tokens,
        "completion_tokens": row.completion_tokens,
        "total_cost_usd": row.total_cost_usd,
        "matched_aliases": list(row.matched_aliases),
        "missing_required": list(row.missing_required),
        "commentary": row.commentary,
        "error": row.error,
        "evidence_details": list(row.evidence_details),
    }


def _load_pack(path: Path) -> Dict[str, Any]:
    data = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(data, dict):
        raise ValueError("showcase pack must be a JSON object")
    if not isinstance(data.get("sessions"), list) or not data["sessions"]:
        raise ValueError("showcase pack must include sessions")
    if not isinstance(data.get("queries"), list) or not data["queries"]:
        raise ValueError("showcase pack must include queries")
    return data


def _load_queries(pack: Dict[str, Any]) -> List[QuerySpec]:
    out: List[QuerySpec] = []
    for row in pack.get("queries") or []:
        if not isinstance(row, dict):
            continue
        out.append(
            QuerySpec(
                query_id=str(row.get("query_id") or "").strip(),
                category=str(row.get("category") or "General").strip(),
                display_title=str(row.get("display_title") or "").strip(),
                question=str(row.get("question") or "").strip(),
                gold_answer=str(row.get("gold_answer") or "").strip(),
                aliases_any=tuple(str(x).strip() for x in (row.get("aliases_any") or []) if str(x).strip()),
                require_all=tuple(str(x).strip() for x in (row.get("require_all") or []) if str(x).strip()),
                why_this_matters=str(row.get("why_this_matters") or "").strip(),
            )
        )
    return [q for q in out if q.query_id and q.question]


def _build_turns(pack: Dict[str, Any]) -> List[Dict[str, Any]]:
    turns: List[Dict[str, Any]] = []
    sessions = list(pack.get("sessions") or [])
    for sess_idx, session in enumerate(sessions, 1):
        if not isinstance(session, dict):
            continue
        session_key = str(session.get("session_id") or f"s{sess_idx}")
        date_time = str(session.get("date_time") or "").strip()
        base_dt = datetime.fromisoformat(date_time)
        for turn_idx, turn in enumerate(session.get("turns") or [], 1):
            if not isinstance(turn, dict):
                continue
            speaker = str(turn.get("speaker") or "Unknown").strip()
            text = str(turn.get("text") or "").strip()
            if not text:
                continue
            turn_ts_raw = str(turn.get("timestamp_iso") or turn.get("timestamp") or "").strip()
            if turn_ts_raw:
                ts = datetime.fromisoformat(turn_ts_raw).timestamp()
            else:
                ts = base_dt.timestamp() + (turn_idx - 1) * 60
            turns.append(
                {
                    "turn_id": f"{session_key}_t{turn_idx:03d}",
                    "dia_id": f"{session_key}:{turn_idx}",
                    "speaker": speaker,
                    "text": text,
                    "timestamp_iso": datetime.fromtimestamp(ts).isoformat(),
                    "session_idx": int(sess_idx),
                    "session_date_time": date_time,
                }
            )
    if not turns:
        raise ValueError("no turns built from showcase pack")
    return turns


def _score_answer(query: QuerySpec, answer: str) -> QueryScore:
    raw_answer = str(answer or "").strip().lower()
    abstain_markers = (
        "insufficient information",
        "not enough information",
        "无法确定",
        "无法判断",
        "信息不足",
        "不确定",
        "无法回答",
    )
    if any(marker in raw_answer for marker in abstain_markers):
        return QueryScore(False, tuple(), tuple(query.require_all))

    norm_answer = _normalize_text(answer)
    matched_aliases: List[str] = []
    missing_required: List[str] = []

    if query.aliases_any:
        for alias in query.aliases_any:
            norm_alias = _normalize_text(alias)
            if norm_alias and norm_alias in norm_answer:
                matched_aliases.append(alias)
        if not matched_aliases:
            return QueryScore(False, tuple(), tuple(query.require_all))

    if query.require_all:
        for required in query.require_all:
            norm_required = _normalize_text(required)
            if norm_required and norm_required not in norm_answer:
                missing_required.append(required)

    if not query.aliases_any and not query.require_all:
        gold = _normalize_text(query.gold_answer)
        if gold and gold not in norm_answer:
            return QueryScore(False, tuple(), tuple())

    return QueryScore(not missing_required, tuple(matched_aliases), tuple(missing_required))


def _build_commentary(query: QuerySpec, *, correct: bool) -> str:
    positive = {
        "Fact": "这题主要看基础记忆有没有稳定保留下来。",
        "Preference": "这题验证系统是否能记住当前生效的个人偏好。",
        "Temporal": "这题要求系统回答明确的时间或最终时间状态。",
        "Update": "这题验证系统有没有抓住更新后的事实，而不是停留在旧记忆里。",
        "Cross-Session": "这题需要跨会话整合线索，而不是只看最近一次对话。",
        "Multi-Hop": "这题需要把分散的两条记忆拼起来才能答完整。",
    }
    negative = {
        "Fact": "这题本该是最稳定的基础记忆，答错说明核心事实没有被稳稳取回。",
        "Preference": "这题没有稳定命中当前偏好，说明更新后的个人状态还会被旧信息干扰。",
        "Temporal": "这题没有把时间或最终状态答准，说明时间线索没有被完整利用。",
        "Update": "这题答错通常意味着系统被旧信息干扰，没抓住后来的更新内容。",
        "Cross-Session": "这题需要跨会话拼接线索，当前回答没有把分散信息整合起来。",
        "Multi-Hop": "这题需要把两条以上记忆组合起来，当前回答缺少这层连接。",
    }
    bank = positive if correct else negative
    return bank.get(query.category, "这题用来观察系统在真实记忆问答里的稳定性。")


def _story_background(pack: Dict[str, Any]) -> str:
    custom = str(pack.get("story_background") or "").strip()
    if custom:
        return custom
    return (
        "这份体验包模拟了一位叫 Mia 的用户从 2025 年 1 月到 8 月的 6 次对话。"
        "期间她的项目从 Flask 重写为 FastAPI、早餐从咖啡换成茉莉花茶、"
        "运动从瑜伽改成骑车、出差地从杭州变为苏州。"
        "以下是系统对这些变化的记忆与回答。"
    )


def _subject_name(pack: Dict[str, Any]) -> str:
    name = str(pack.get("subject_name") or "").strip()
    return name or "该角色"


def _display_title(query: QuerySpec) -> str:
    if query.display_title:
        return query.display_title
    return f"{query.category}：{query.query_id}"


def _format_evidence_lines(items: Sequence[Dict[str, Any]], *, limit: int = 3) -> List[str]:
    lines: List[str] = []
    for item in items[:limit]:
        if not isinstance(item, dict):
            continue
        text = str(item.get("text") or "").strip()
        if not text:
            continue
        ts = str(item.get("timestamp") or item.get("timestamp_iso") or "unknown").strip()
        source = str(item.get("source") or "event").strip()
        lines.append(f"- [{source}] {ts}: {text}")
    return lines or ["- (no evidence details returned)"]


def _guess_miss_reason(row: QueryResult) -> str:
    if row.error:
        return f"接口报错，未返回有效结果：{row.error}"
    answer_stripped = str(row.answer or "").strip().lower()
    if not answer_stripped:
        return "系统没有给出任何回答，说明检索阶段可能没有命中相关记忆。"
    if "insufficient information" in answer_stripped or "无法" in answer_stripped or "不确定" in answer_stripped:
        return "系统认为信息不足无法作答——可能是相关记忆未被检索到，或被无关内容淹没。"
    if row.missing_required:
        joined = "、".join(row.missing_required)
        return f"回答命中了部分信息，但缺少关键要点（{joined}），像是只取回了一半相关记忆。"
    if row.query.aliases_any and not row.matched_aliases:
        return "回答内容和预期答案不匹配，系统可能被相似但非最新状态的信息干扰了。"
    return "系统检索到了相关证据，但最终回答没有正确聚合成标准答案。"


_CATEGORY_CN: Dict[str, Tuple[str, str]] = {
    "Fact": ("基础事实", "记住说过的具体信息"),
    "Preference": ("偏好追踪", "记住当前生效的偏好"),
    "Temporal": ("时间推理", "回答「什么时候」的问题"),
    "Update": ("知识更新", "识别后来改变了的信息"),
    "Cross-Session": ("跨会话整合", "把不同次聊天的信息串起来"),
    "Multi-Hop": ("多跳定位", "把两条线索拼成一个完整答案"),
}


def _build_dialog_excerpts(pack: Dict[str, Any], *, max_sessions: int = 3, max_turns_per_session: int = 4) -> List[str]:
    """Extract representative dialog snippets from the pack for display."""
    sessions = list(pack.get("sessions") or [])
    if not sessions:
        return []
    # Pick first, a middle, and last session for contrast
    indices = [0]
    if len(sessions) >= 3:
        indices.append(len(sessions) // 2)
    if len(sessions) >= 2:
        indices.append(len(sessions) - 1)
    indices = sorted(set(indices))[:max_sessions]

    lines: List[str] = []
    for si in indices:
        session = sessions[si]
        dt = str(session.get("date_time") or "").strip()[:10]
        sid = str(session.get("session_id") or f"s{si+1}")
        turns = list(session.get("turns") or [])[:max_turns_per_session]
        label = f"**{dt} · 第 {si+1} 次对话**"
        lines.append(label)
        for t in turns:
            speaker = str(t.get("speaker") or "")
            text = str(t.get("text") or "")
            lines.append(f"> {speaker}: {text}")
        lines.append("")
    return lines


def _build_capability_profile(by_category: Dict[str, Dict[str, int]]) -> List[str]:
    """Generate a 3-line capability profile using traffic-light emoji."""
    items: List[Tuple[str, float, str, str]] = []
    for cat, bucket in sorted(by_category.items()):
        acc = (bucket["correct"] / bucket["total"]) if bucket["total"] else 0.0
        cn_name, cn_desc = _CATEGORY_CN.get(cat, (cat, ""))
        items.append((cn_name, acc, cn_desc, cat))

    items.sort(key=lambda x: -x[1])
    lines: List[str] = []
    for cn_name, acc, cn_desc, _ in items:
        if acc >= 0.8:
            icon = "🟢"
        elif acc >= 0.5:
            icon = "🟡"
        else:
            icon = "🔴"
        lines.append(f"- {icon} **{cn_name}**（{acc:.0%}）：{cn_desc}")
    return lines


def _render_report(
    *,
    pack: Dict[str, Any],
    report_generated_at: str,
    target_base_url: str,
    ingest_status: str,
    ingest_metrics: Dict[str, Any],
    retrieval_overrides: Dict[str, Any],
    rows: Sequence[QueryResult],
) -> str:
    correct = sum(1 for row in rows if row.correct)
    total = len(rows)
    judge_enabled = _judge_enabled(rows)
    judge_summary = _judge_summary(rows)
    judge_correct = int(judge_summary["correct"])
    judge_scored_total = int(judge_summary["scored_total"])
    judge_unscored_total = int(judge_summary["unscored"])
    display_correct = judge_correct if judge_enabled else correct
    display_total = judge_scored_total if judge_enabled else total
    display_accuracy = (display_correct / display_total) if display_total else 0.0
    latency = _latency_stats([_effective_retrieval_latency(row) for row in rows if row.error is None])

    by_category: Dict[str, Dict[str, int]] = defaultdict(lambda: {"correct": 0, "total": 0})
    judge_by_category: Dict[str, Dict[str, int]] = defaultdict(lambda: {"correct": 0, "total": 0})
    for row in rows:
        bucket = by_category[row.query.category]
        bucket["total"] += 1
        bucket["correct"] += int(row.correct)
        if judge_enabled and _judge_is_scored(row):
            judge_bucket = judge_by_category[row.query.category]
            judge_bucket["total"] += 1
            judge_bucket["correct"] += int(_judge_is_correct(row))

    featured_target = min(9, judge_correct if judge_enabled else correct)
    featured_rows = [row for row in rows if (_judge_is_correct(row) if judge_enabled else row.correct)][:featured_target]

    lines: List[str] = []

    # ── Title ──
    lines.append(f"# Memory Showcase: {pack.get('title') or pack.get('pack_id')}")
    lines.append("")
    if judge_enabled:
        lines.append("> 这是一份产品化体验报告。评分统一采用 LLM-as-Judge 结果。")
    else:
        lines.append("> 这是一份产品化体验报告。评分基于内置标准答案的确定性匹配，不依赖 LLM judge。")
    if judge_enabled:
        lines.append("> 报告里的问答答案与证据片段，均来自本次真实 Memory 服务的 `/retrieval` 返回；本地脚本只负责写入体验包、发起查询、做 Judge 评分与排版展示。")
    else:
        lines.append("> 报告里的问答答案与证据片段，均来自本次真实 Memory 服务的 `/retrieval` 返回；本地脚本只负责写入体验包、发起查询、做规则评分与排版展示。")
    if judge_enabled and judge_unscored_total:
        lines.append(f"> 本次有 {judge_unscored_total} 道题 Judge 评分失败，已标记为 `UNSCORED`，不计入 Judge 统计。")
    lines.append("")
    if retrieval_overrides:
        lines.append(f"> 本次检索注入参数：`{json.dumps(retrieval_overrides, ensure_ascii=False, sort_keys=True)}`")
        lines.append("")

    # ── 故事背景 ──
    lines.append("## 故事背景")
    lines.append("")
    lines.append(_story_background(pack))
    lines.append("")

    # ── 对话节选 ──
    excerpts = _build_dialog_excerpts(pack)
    if excerpts:
        lines.append("## 对话节选")
        lines.append("")
        total_turns = sum(len(s.get("turns") or []) for s in (pack.get("sessions") or []))
        total_sessions = len(pack.get("sessions") or [])
        lines.append(f"以下是从 {total_sessions} 次会话（共 {total_turns} 条消息）中摘选的片段，完整对话已全部写入系统。")
        lines.append("")
        lines.extend(excerpts)

    # ── 总览（精简版）──
    lines.append("## 总览")
    lines.append("")
    mean_ms = latency.get("mean_ms")
    latency_str = f"{mean_ms:.2f} ms" if mean_ms else "N/A"
    lines.append(
        f"系统处理了 {sum(len(s.get('turns') or []) for s in (pack.get('sessions') or []))} 条对话记录，"
        f"然后回答了 {total} 个关于 {_subject_name(pack)} 的问题。"
    )
    lines.append("")
    lines.append("| 指标 | 值 |")
    lines.append("| --- | --- |")
    if judge_enabled:
        if display_total:
            lines.append(f"| Judge 召回 | **{display_correct}/{display_total}**（{display_accuracy:.0%}）|")
        else:
            lines.append("| Judge 召回 | **N/A**（无可评分样本）|")
        if judge_unscored_total:
            lines.append(f"| Judge 未评分 | {judge_unscored_total}（Judge 评分失败，不计入统计）|")
    else:
        lines.append(f"| 正确率 | **{display_correct}/{display_total}**（{display_accuracy:.0%}）|")
    lines.append(f"| 平均检索延迟 | {latency_str} |")
    lines.append("")

    # ── 能力画像 ──
    lines.append("## 能力画像")
    lines.append("")
    lines.extend(_build_capability_profile(judge_by_category if judge_enabled else by_category))
    lines.append("")

    # ── 能力分项表格 ──
    lines.append("## 能力分项")
    lines.append("")
    lines.append("| 能力 | 说明 | 结果 |")
    lines.append("| --- | --- | ---: |")
    source = judge_by_category if judge_enabled else by_category
    for category in sorted(source.keys()):
        bucket = source[category]
        cat_acc = (bucket["correct"] / bucket["total"]) if bucket["total"] else 0.0
        cn_name, cn_desc = _CATEGORY_CN.get(category, (category, ""))
        lines.append(f"| {cn_name} | {cn_desc} | {bucket['correct']}/{bucket['total']}（{cat_acc:.0%}）|")
    lines.append("")

    # ── 问答展示（仅成功题）──
    lines.append("## 问答展示")
    lines.append("")
    if judge_enabled:
        lines.append(f"以下按顺序展示本次前 {len(featured_rows)} 道 Judge 判定成功题。未通过题目不在此展开，但已经计入总成功率。")
        if judge_unscored_total:
            lines.append(f"另有 {judge_unscored_total} 道题因 Judge 评分失败被标记为 `UNSCORED`，不计入本页成功率。")
    else:
        lines.append(f"以下按顺序展示本次前 {len(featured_rows)} 道成功题。未通过题目不在此展开，但已经计入总成功率。")
    lines.append("")
    for row in featured_rows:
        lines.append(f"### ✅ {_display_title(row.query)}")
        lines.append("")
        lines.append(f"> **Q**: {row.query.question}")
        answer_display = str(row.answer or "(empty)").strip() or "(empty)"
        lines.append("> **A**:")
        for part in answer_display.splitlines() or ["(empty)"]:
            lines.append(f"> {part}")
        lines.append("")
        lines.append(f"💡 为什么这题有价值：{row.query.why_this_matters}")
        lines.append(f"   {row.commentary}")
        if judge_enabled:
            lines.append("")
            lines.append(f"Judge 结论：`{row.judge_label or 'n/a'}`")
        lines.append("")
        retrieval_latency_ms = _effective_retrieval_latency(row)
        lines.append(f"补充信息：预期答案是 `{row.query.gold_answer}`，本次检索耗时约 `{retrieval_latency_ms:.0f}ms`。")
        lines.append("证据片段：")
        lines.extend(_format_evidence_lines(row.evidence_details))
        lines.append("")
    if total > display_correct:
        lines.append("详细失败排查、证据原文和 tokens / latency 信息请查看 `showcase_debug.md`。")
        lines.append("")

    # ── 下一步 ──
    lines.append("## 下一步")
    lines.append("")
    lines.append("1. **用你自己的数据试试**：准备一段真实聊天记录，按相同的 ingest → retrieval 流程写入。")
    lines.append("2. **查看开发者文档**：<https://www.omnimemory.ai/zh/docs>")
    lines.append("3. **查看 Showcase 入口说明**：`README.md`")
    lines.append("4. **集成到产品**：通过官网文档中的 SDK 指南接入你的应用。")
    lines.append("")
    return "\n".join(lines)


def _render_debug_report(
    *,
    pack: Dict[str, Any],
    report_generated_at: str,
    target_base_url: str,
    ingest_status: str,
    ingest_metrics: Dict[str, Any],
    retrieval_overrides: Dict[str, Any],
    rows: Sequence[QueryResult],
) -> str:
    """Render a detailed debug report with evidence, tokens, costs, and raw data."""
    lines: List[str] = []
    lines.append(f"# Showcase Debug Report: {pack.get('title') or pack.get('pack_id')}")
    lines.append("")
    lines.append("> 这是供内部开发者排查问题使用的调试报告。对外请使用 showcase_report.md。")
    lines.append("> 这里记录的答案、证据与耗时，均来自真实 Memory 服务本次运行返回；脚本不会在本地伪造回答。")
    lines.append("")

    # ── Technical summary ──
    lines.append("## Technical Summary")
    lines.append(f"- generated_at: `{report_generated_at}`")
    lines.append(f"- pack_id: `{pack.get('pack_id')}`")
    lines.append(f"- target_base_url: `{target_base_url}`")
    lines.append(f"- ingest_status: `{ingest_status}`")
    if retrieval_overrides:
        lines.append(f"- retrieval_overrides: `{json.dumps(retrieval_overrides, ensure_ascii=False, sort_keys=True)}`")

    correct = sum(1 for row in rows if row.correct)
    total = len(rows)
    judge_enabled = _judge_enabled(rows)
    judge_summary = _judge_summary(rows)
    judge_correct = int(judge_summary["correct"])
    judge_scored_total = int(judge_summary["scored_total"])
    judge_unscored_total = int(judge_summary["unscored"])
    judge_accuracy = (judge_correct / judge_scored_total) if judge_scored_total else 0.0
    retrieval_latency = _latency_stats([row.retrieval_latency_ms for row in rows if row.error is None and row.retrieval_latency_ms is not None])
    qa_latency = _latency_stats([row.qa_latency_ms for row in rows if row.error is None and row.qa_latency_ms is not None])
    remote_total_latency = _latency_stats(
        [row.remote_total_latency_ms for row in rows if row.error is None and row.remote_total_latency_ms is not None]
    )
    roundtrip_latency = _latency_stats([row.latency_ms for row in rows if row.error is None])
    judge_latency = _latency_stats([row.judge_latency_ms for row in rows if row.error is None and row.judge_latency_ms is not None])
    avg_prompt_tokens = _scalar_mean([row.prompt_tokens for row in rows])
    avg_completion_tokens = _scalar_mean([row.completion_tokens for row in rows])
    avg_total_cost = _scalar_mean([row.total_cost_usd for row in rows])

    lines.append(f"- queries: `{total}`")
    if judge_enabled:
        lines.append(f"- judge_correct: `{judge_correct}`")
        lines.append(f"- judge_scored_total: `{judge_scored_total}`")
        lines.append(f"- judge_unscored: `{judge_unscored_total}`")
        lines.append(f"- judge_accuracy: `{judge_accuracy:.1%}`" if judge_scored_total else "- judge_accuracy: `N/A`")
    else:
        accuracy = (correct / total) if total else 0.0
        lines.append(f"- correct: `{correct}`")
        lines.append(f"- accuracy: `{accuracy:.1%}`")
    if retrieval_latency.get("count"):
        lines.append(
            f"- retrieval_latency: `mean={retrieval_latency.get('mean_ms'):.0f}ms p50={retrieval_latency.get('p50_ms'):.0f}ms p95={retrieval_latency.get('p95_ms'):.0f}ms`"
        )
    if qa_latency.get("count"):
        lines.append(
            f"- qa_latency: `mean={qa_latency.get('mean_ms'):.0f}ms p50={qa_latency.get('p50_ms'):.0f}ms p95={qa_latency.get('p95_ms'):.0f}ms`"
        )
    if remote_total_latency.get("count"):
        lines.append(
            f"- remote_total_latency: `mean={remote_total_latency.get('mean_ms'):.0f}ms p50={remote_total_latency.get('p50_ms'):.0f}ms p95={remote_total_latency.get('p95_ms'):.0f}ms`"
        )
    if roundtrip_latency.get("count"):
        lines.append(
            f"- client_roundtrip_latency: `mean={roundtrip_latency.get('mean_ms'):.0f}ms p50={roundtrip_latency.get('p50_ms'):.0f}ms p95={roundtrip_latency.get('p95_ms'):.0f}ms`"
        )
    if judge_latency.get("count"):
        lines.append(
            f"- judge_latency: `mean={judge_latency.get('mean_ms'):.0f}ms p50={judge_latency.get('p50_ms'):.0f}ms p95={judge_latency.get('p95_ms'):.0f}ms`"
        )
    if avg_prompt_tokens is not None or avg_completion_tokens is not None:
        lines.append(
            f"- avg_tokens: `prompt={avg_prompt_tokens or 0:.1f} completion={avg_completion_tokens or 0:.1f}`"
        )
    if avg_total_cost is not None:
        lines.append(f"- avg_cost_usd: `${avg_total_cost:.6f}`")
    if ingest_metrics:
        kept = ingest_metrics.get("kept_turns")
        graph_written = ingest_metrics.get("graph_nodes_written")
        vector_written = ingest_metrics.get("vector_points_written")
        metrics_bits: List[str] = []
        if kept is not None:
            metrics_bits.append(f"kept_turns={kept}")
        if graph_written is not None:
            metrics_bits.append(f"graph_nodes_written={graph_written}")
        if vector_written is not None:
            metrics_bits.append(f"vector_points_written={vector_written}")
        if metrics_bits:
            lines.append(f"- ingest_metrics: `{', '.join(metrics_bits)}`")
    lines.append("")

    # ── Per-query details with evidence ──
    lines.append("## Per-Query Details")
    lines.append("")
    for idx, row in enumerate(rows, 1):
        status = "✅" if (_judge_is_correct(row) if judge_enabled else row.correct) else "❌"
        lines.append(f"### {status} [{idx:02d}] {row.query.query_id} · {row.query.category}")
        lines.append(f"- **Question**: {row.query.question}")
        lines.append(f"- **Answer**: {row.answer or '(empty)'}")
        lines.append(f"- **Expected**: {row.query.gold_answer}")
        if judge_enabled:
            lines.append(f"- **Judge Label**: {row.judge_label or ('UNSCORED' if row.judge_error else 'n/a')}")
            if row.judge_latency_ms is not None:
                lines.append(f"- **Judge latency**: {row.judge_latency_ms:.0f}ms")
            if row.judge_error:
                lines.append(f"- **Judge error**: {row.judge_error}")
            if row.judge_reasoning:
                lines.append(f"- **Judge reasoning**: {row.judge_reasoning}")
        else:
            lines.append(f"- **Correct**: {row.correct}")
        lines.append(f"- **Retrieval latency**: {_effective_retrieval_latency(row):.0f}ms")
        if row.qa_latency_ms is not None:
            lines.append(f"- **QA latency**: {row.qa_latency_ms:.0f}ms")
        if row.remote_total_latency_ms is not None:
            lines.append(f"- **Remote total latency**: {row.remote_total_latency_ms:.0f}ms")
        lines.append(f"- **Client round-trip latency**: {row.latency_ms:.0f}ms")
        if row.prompt_tokens is not None:
            lines.append(f"- **Prompt tokens**: {row.prompt_tokens:.0f}")
        if row.completion_tokens is not None:
            lines.append(f"- **Completion tokens**: {row.completion_tokens:.0f}")
        if row.total_cost_usd is not None:
            lines.append(f"- **Cost**: ${row.total_cost_usd:.6f}")
        if row.matched_aliases:
            lines.append(f"- **Matched aliases**: {', '.join(row.matched_aliases)}")
        if row.missing_required:
            lines.append(f"- **Missing required**: {', '.join(row.missing_required)}")
        if row.error:
            lines.append(f"- **Error**: {row.error}")
        lines.append(f"- **Commentary**: {row.commentary}")
        lines.append("- **Evidence**:")
        lines.extend(_format_evidence_lines(row.evidence_details, limit=5))
        lines.append("")
    return "\n".join(lines)


def _build_dialog_v2_request_overrides(args: argparse.Namespace) -> Dict[str, Any]:
    overrides: Dict[str, Any] = {}
    if getattr(args, "candidate_k", None) is not None:
        overrides["candidate_k"] = int(args.candidate_k)
    if getattr(args, "seed_topn", None) is not None:
        overrides["seed_topn"] = int(args.seed_topn)
    if getattr(args, "e_vec_oversample", None) is not None:
        overrides["e_vec_oversample"] = int(args.e_vec_oversample)
    if getattr(args, "graph_cap", None) is not None:
        overrides["graph_cap"] = int(args.graph_cap)
    if getattr(args, "rrf_k", None) is not None:
        overrides["rrf_k"] = int(args.rrf_k)

    weights: Dict[str, float] = {}
    for arg_name, key in (
        ("dialog_v2_event_vec", "event_vec"),
        ("dialog_v2_vec", "vec"),
        ("dialog_v2_knowledge", "knowledge"),
        ("dialog_v2_entity", "entity"),
        ("dialog_v2_time", "time"),
        ("dialog_v2_recency", "recency"),
        ("dialog_v2_signal", "signal"),
        ("dialog_v2_multi", "multi"),
    ):
        value = getattr(args, arg_name, None)
        if value is not None:
            weights[key] = float(value)
    if weights:
        overrides["dialog_v2_weights"] = weights
    return overrides


def _resolve_api_token_header(token: str, explicit_header: Optional[str]) -> str:
    if explicit_header:
        return str(explicit_header)
    if str(token or "").startswith("qbk_"):
        return "x-api-key"
    return DEFAULT_API_TOKEN_HEADER


class MemoryHttpClient:
    def __init__(self, *, base_url: str, api_token_header: str, api_token: str, tenant_id: str):
        self.base_url = str(base_url).rstrip("/")
        self.api_token_header = str(api_token_header)
        self.api_token = str(api_token)
        self.tenant_id = str(tenant_id or "")

    def _headers(self) -> Dict[str, str]:
        headers: Dict[str, str] = {"Content-Type": "application/json"}
        if self.api_token:
            headers[self.api_token_header] = self.api_token
        if self.tenant_id:
            headers["X-Tenant-ID"] = self.tenant_id
        return headers

    async def ingest_dialog(self, client: httpx.AsyncClient, body_obj: Dict[str, Any]) -> Dict[str, Any]:
        body = json.dumps(body_obj, ensure_ascii=False).encode("utf-8")
        response = await client.post(f"{self.base_url}/ingest", content=body, headers=self._headers())
        response.raise_for_status()
        return dict(response.json())

    async def ingest_job_status(self, client: httpx.AsyncClient, job_id: str) -> Dict[str, Any]:
        response = await client.get(f"{self.base_url}/ingest/jobs/{job_id}", headers=self._headers())
        response.raise_for_status()
        return dict(response.json())

    async def retrieval(self, client: httpx.AsyncClient, body_obj: Dict[str, Any]) -> Dict[str, Any]:
        body = json.dumps(body_obj, ensure_ascii=False).encode("utf-8")
        response = await client.post(f"{self.base_url}/retrieval", content=body, headers=self._headers())
        response.raise_for_status()
        return dict(response.json())


async def _poll_job(
    *,
    http_client: MemoryHttpClient,
    client: httpx.AsyncClient,
    job_id: str,
    timeout_seconds: float,
    poll_interval_seconds: float,
) -> Dict[str, Any]:
    deadline = time.time() + float(timeout_seconds)
    last: Dict[str, Any] = {}
    while time.time() < deadline:
        last = await http_client.ingest_job_status(client, job_id)
        status = str(last.get("status") or "").strip().upper()
        if status in {"COMPLETED", "FAILED", "STAGE2_FAILED", "STAGE3_FAILED"}:
            return last
        await asyncio.sleep(float(poll_interval_seconds))
    raise RuntimeError(f"ingest polling timed out for job_id={job_id}")


def _default_output_dir(pack_id: str) -> Path:
    ts = datetime.now().strftime("%Y%m%d_%H%M%S")
    return DEFAULT_OUTPUT_ROOT / f"showcase_{ts}_{pack_id}"


def _generate_default_tenant() -> str:
    ts = datetime.now().strftime("%Y%m%d_%H%M%S")
    return f"showcase_{ts}_{uuid.uuid4().hex[:8]}"


async def _run(args: argparse.Namespace) -> int:
    pack = _load_pack(Path(args.pack))
    queries = _load_queries(pack)
    turns = _build_turns(pack)
    output_dir = Path(args.output_dir) if args.output_dir else _default_output_dir(str(pack.get("pack_id") or "pack"))
    output_dir.mkdir(parents=True, exist_ok=True)
    report_path = output_dir / "showcase_report.md"
    state_path = output_dir / "showcase_state.json"
    results_path = output_dir / "showcase_results.jsonl"

    state_data: Dict[str, Any] = {}
    if str(getattr(args, "state_file", "") or "").strip():
        state_data = json.loads(Path(str(args.state_file)).read_text(encoding="utf-8"))

    session_id = str(
        (getattr(args, "session_id", "") or "").strip()
        or str(state_data.get("session_id") or "").strip()
        or f"showcase_{uuid.uuid4().hex[:10]}"
    )
    user_id = str(
        (getattr(args, "user_id", "") or "").strip()
        or str(state_data.get("user_id") or "").strip()
        or f"showcase_user_{uuid.uuid4().hex[:8]}"
    )
    user_tokens = [user_id]

    api_token_header = _resolve_api_token_header(args.api_token, getattr(args, "api_token_header", None))

    explicit_tenant = str(getattr(args, "tenant", "") or "").strip()
    state_tenant = str(state_data.get("tenant_id") or "").strip()
    env_tenant = str(ENV_TENANT_ID or "").strip()
    auto_tenant = ""
    if not bool(getattr(args, "skip_ingest", False)) and not explicit_tenant and not state_tenant and not env_tenant:
        auto_tenant = _generate_default_tenant()
    tenant_id = explicit_tenant or state_tenant or env_tenant or auto_tenant

    client_meta = {
        "memory_policy": "user",
        "user_id": user_id,
        "llm_mode": "platform",
        "overwrite_existing": True,
        "showcase_pack": str(pack.get("pack_id") or "showcase_pack_v1"),
    }

    http_client = MemoryHttpClient(
        base_url=str(args.base_url),
        api_token_header=api_token_header,
        api_token=str(args.api_token),
        tenant_id=tenant_id,
    )

    using_hardcoded_default_base_url = (
        str(args.base_url).strip() == HARD_CODED_DEFAULT_BASE_URL
        and not str(os.getenv("MEMORY_SHOWCASE_BASE_URL") or "").strip()
        and not str(os.getenv("MEMORY_API_BASE_URL") or "").strip()
    )

    print(f"-> Memory showcase target: {args.base_url}")
    if using_hardcoded_default_base_url:
        print(
            "-> WARNING: using built-in public default base URL. "
            "Pass --base-url or set MEMORY_SHOWCASE_BASE_URL / MEMORY_API_BASE_URL for local or private targets."
        )
    if tenant_id:
        tenant_note = " (auto-generated)" if auto_tenant and tenant_id == auto_tenant else ""
        print(f"-> Isolation tenant: {tenant_id}{tenant_note}")
    else:
        print("-> Isolation tenant: <empty> (token-mapped on server; use --tenant for local hard isolation)")
    print(f"-> Pack: {pack.get('pack_id')} ({len(turns)} turns / {len(queries)} questions)")
    print(f"-> Output: {report_path}")

    timeout = httpx.Timeout(
        connect=float(args.connect_timeout_seconds),
        read=float(args.timeout_seconds),
        write=float(args.write_timeout_seconds),
        pool=float(args.pool_timeout_seconds),
    )

    ingest_status = "UNKNOWN"
    ingest_metrics: Dict[str, Any] = {}
    rows: List[QueryResult] = []
    retrieval_overrides = _build_dialog_v2_request_overrides(args)
    judge = None
    judge_error: Optional[str] = None
    query_concurrency = max(1, int(getattr(args, "query_concurrency", 1) or 1))

    if bool(getattr(args, "llm_judge", False)):
        judge = _build_judge_from_memory_config()
        if judge is None:
            judge_error = "judge_init_failed"
            if bool(getattr(args, "judge_required", False)):
                raise RuntimeError(judge_error)
            print(f"-> LLM Judge disabled: {judge_error}")
        else:
            model = getattr(getattr(judge, "config", None), "model", "unknown")
            backend = getattr(getattr(judge, "config", None), "backend", "unknown")
            print(f"-> LLM Judge enabled: {backend}/{model}")

    async with httpx.AsyncClient(timeout=timeout, trust_env=False) as client:
        if bool(getattr(args, "skip_ingest", False)):
            if not session_id or not user_id:
                raise RuntimeError("skip-ingest requires session_id and user_id (or a --state-file).")
            ingest_status = "SKIPPED"
            ingest_metrics = dict(state_data.get("ingest_metrics") or {})
            print(f"-> Reusing existing showcase memory: session_id={session_id} user_id={user_id}")
        else:
            ingest_body = {
                "session_id": session_id,
                "commit_id": session_id,
                "user_tokens": user_tokens,
                "memory_domain": "dialog",
                "turns": turns,
                "client_meta": dict(client_meta),
                "llm_policy": "require",
            }
            print("-> Ingesting built-in showcase memory...")
            ingest_res = await http_client.ingest_dialog(client, ingest_body)
            job_id = str(ingest_res.get("job_id") or "").strip()
            if not job_id:
                raise RuntimeError(f"ingest response missing job_id: {ingest_res}")
            print(f"-> Ingest job created: {job_id}")
            final_job = await _poll_job(
                http_client=http_client,
                client=client,
                job_id=job_id,
                timeout_seconds=float(args.poll_timeout_seconds),
                poll_interval_seconds=float(args.poll_interval_seconds),
            )
            ingest_status = str(final_job.get("status") or "UNKNOWN")
            ingest_metrics = dict(final_job.get("metrics") or {})
            print(f"-> Ingest finished: {ingest_status}")

            if ingest_status != "COMPLETED":
                raise RuntimeError(f"showcase ingest failed: status={ingest_status} metrics={ingest_metrics}")

            state_path.write_text(
                json.dumps(
                    {
                        "pack_id": str(pack.get("pack_id") or "showcase_pack_v1"),
                        "session_id": session_id,
                        "user_id": user_id,
                        "user_tokens": list(user_tokens),
                        "tenant_id": tenant_id,
                        "base_url": str(args.base_url),
                        "ingest_status": ingest_status,
                        "ingest_metrics": ingest_metrics,
                    },
                    ensure_ascii=False,
                    indent=2,
                ),
                encoding="utf-8",
            )

        progress_lock = asyncio.Lock()

        async def _run_single_query(idx: int, query: QuerySpec) -> Tuple[int, QueryResult]:
            body_obj = {
                "query": query.question,
                "user_tokens": list(user_tokens),
                "memory_domain": "dialog",
                "strategy": str(args.strategy),
                "debug": True,
                "with_answer": True,
                "task": str(query.category).upper().replace("-", "_").replace(" ", "_"),
                "llm_policy": "require",
                "backend": "tkg",
                "tkg_explain": True,
                "client_meta": dict(client_meta),
                "run_id": session_id,
                "topk": int(args.topk),
            }
            if retrieval_overrides:
                body_obj.update(retrieval_overrides)
            started = time.perf_counter()
            try:
                response = await http_client.retrieval(client, body_obj)
                error = None
            except Exception as exc:
                response = {}
                error = f"{type(exc).__name__}: {str(exc)[:240]}"
            latency_ms = (time.perf_counter() - started) * 1000.0
            qa_latency_ms = _get_debug_plan_field(response, "qa_latency_ms")
            retrieval_latency_ms = _derive_retrieval_latency_ms(response)
            remote_total_latency_ms = _derive_remote_total_latency_ms(
                response,
                retrieval_latency_ms=retrieval_latency_ms,
                qa_latency_ms=qa_latency_ms,
            )
            answer = str(response.get("answer") or "")
            score = _score_answer(query, answer) if not error else QueryScore(False, tuple(), tuple())
            judge_label: Optional[str] = None
            judge_reasoning: Optional[str] = None
            judge_latency_ms: Optional[float] = None
            row_judge_error: Optional[str] = None
            if judge is not None and not error:
                try:
                    j0 = time.perf_counter()
                    judge_res = await asyncio.to_thread(
                        judge.evaluate_binary,
                        query.question,
                        answer,
                        query.gold_answer,
                    )
                    judge_latency_ms = (time.perf_counter() - j0) * 1000.0
                    judge_label = str(getattr(judge_res, "label", "") or "").strip().upper() or None
                    judge_reasoning = str(getattr(judge_res, "reasoning", "") or "").strip() or None
                except Exception as exc:
                    row_judge_error = f"{type(exc).__name__}: {str(exc)[:240]}"
                    if bool(getattr(args, "judge_required", False)):
                        raise RuntimeError(row_judge_error) from exc
            display_correct = bool(score.correct and not error)
            if judge_label is not None:
                display_correct = str(judge_label).strip().upper() == "CORRECT"
            commentary = _build_commentary(query, correct=display_correct)
            row = QueryResult(
                query=query,
                answer=(answer if not error else ""),
                correct=bool(score.correct and not error),
                latency_ms=float(latency_ms),
                retrieval_latency_ms=retrieval_latency_ms,
                qa_latency_ms=qa_latency_ms,
                remote_total_latency_ms=remote_total_latency_ms,
                prompt_tokens=_get_usage_field(response, ["total", "prompt_tokens"]),
                completion_tokens=_get_usage_field(response, ["total", "completion_tokens"]),
                total_cost_usd=_get_usage_field(response, ["total", "cost_usd"]),
                evidence_details=tuple(response.get("evidence_details") or []),
                commentary=commentary,
                matched_aliases=tuple(score.matched_aliases),
                missing_required=tuple(score.missing_required),
                error=error,
                judge_label=judge_label,
                judge_reasoning=judge_reasoning,
                judge_latency_ms=judge_latency_ms,
                judge_error=row_judge_error,
            )
            async with progress_lock:
                if judge is not None:
                    status = f"JUDGE={row.judge_label or 'n/a'}"
                else:
                    status = "CORRECT" if row.correct else "WRONG"
                latency_label = (
                    f"retrieval={row.retrieval_latency_ms:.0f}ms"
                    if row.retrieval_latency_ms is not None
                    else f"roundtrip={latency_ms:.0f}ms"
                )
                print(f"[{idx:02d}/{len(queries):02d}] {query.query_id} {status} {latency_label}")
            return idx, row

        if query_concurrency <= 1:
            for idx, query in enumerate(queries, 1):
                _, row = await _run_single_query(idx, query)
                rows.append(row)
        else:
            print(f"-> Query concurrency: {query_concurrency}")
            sem = asyncio.Semaphore(query_concurrency)

            async def _guarded(idx: int, query: QuerySpec) -> Tuple[int, QueryResult]:
                async with sem:
                    return await _run_single_query(idx, query)

            completed = await asyncio.gather(
                *[_guarded(idx, query) for idx, query in enumerate(queries, 1)]
            )
            for _, row in sorted(completed, key=lambda item: item[0]):
                rows.append(row)

    report = _render_report(
        pack=pack,
        report_generated_at=datetime.now().isoformat(),
        target_base_url=str(args.base_url),
        ingest_status=ingest_status,
        ingest_metrics=ingest_metrics,
        retrieval_overrides=retrieval_overrides,
        rows=rows,
    )
    report_path.write_text(report, encoding="utf-8")

    debug_report = _render_debug_report(
        pack=pack,
        report_generated_at=datetime.now().isoformat(),
        target_base_url=str(args.base_url),
        ingest_status=ingest_status,
        ingest_metrics=ingest_metrics,
        retrieval_overrides=retrieval_overrides,
        rows=rows,
    )
    debug_path = output_dir / "showcase_debug.md"
    debug_path.write_text(debug_report, encoding="utf-8")
    with results_path.open("w", encoding="utf-8") as fp:
        for row in rows:
            fp.write(json.dumps(_query_result_to_dict(row), ensure_ascii=False) + "\n")

    print(f"-> Report written: {report_path}")
    print(f"-> Debug report written: {debug_path}")
    print(f"-> Results written: {results_path}")
    if state_path.exists():
        print(f"-> Reuse state written: {state_path}")
    if judge is not None:
        judge_summary = _judge_summary(rows)
        scored_total = int(judge_summary["scored_total"])
        correct_total = int(judge_summary["correct"])
        unscored_total = int(judge_summary["unscored"])
        if scored_total:
            print(f"-> Showcase judge accuracy: {correct_total}/{scored_total}")
        else:
            print("-> Showcase judge accuracy: N/A (no scored judge samples)")
        if unscored_total:
            print(f"-> Showcase judge unscored: {unscored_total}")
    else:
        print(f"-> Showcase accuracy: {sum(1 for row in rows if row.correct)}/{len(rows)}")
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Run the built-in Memory showcase with a single API token.",
    )
    parser.add_argument("--api-token", required=True, help="Memory API token.")
    parser.add_argument(
        "--output-dir",
        default="",
        help="Optional output directory. Default: auto-select a writable showcase output root.",
    )
    parser.add_argument("--skip-ingest", action="store_true", help=argparse.SUPPRESS)
    parser.add_argument("--state-file", default="", help=argparse.SUPPRESS)
    parser.add_argument("--session-id", default="", help=argparse.SUPPRESS)
    parser.add_argument("--user-id", default="", help=argparse.SUPPRESS)
    parser.add_argument("--llm-judge", action="store_true", help=argparse.SUPPRESS)
    parser.add_argument("--judge-required", action="store_true", help=argparse.SUPPRESS)
    parser.add_argument("--query-concurrency", type=int, default=1, help=argparse.SUPPRESS)
    parser.add_argument(
        "--pack",
        default=str(DEFAULT_PACK_PATH),
        help=argparse.SUPPRESS,
    )
    parser.add_argument(
        "--base-url",
        default=str(DEFAULT_BASE_URL),
        help=(
            "Memory API base URL. Defaults to MEMORY_SHOWCASE_BASE_URL / "
            "MEMORY_API_BASE_URL / built-in public demo endpoint."
        ),
    )
    parser.add_argument(
        "--tenant",
        default="",
        help="Optional tenant id for hard isolation. If omitted on a fresh run, the script auto-generates a unique tenant.",
    )
    parser.add_argument(
        "--api-token-header",
        default="",
        help=argparse.SUPPRESS,
    )
    parser.add_argument(
        "--topk",
        default=15,
        type=int,
        help=argparse.SUPPRESS,
    )
    parser.add_argument(
        "--strategy",
        default="dialog_v2",
        choices=["dialog_v1", "dialog_v2"],
        help=argparse.SUPPRESS,
    )
    parser.add_argument("--candidate-k", type=int, default=None, help=argparse.SUPPRESS)
    parser.add_argument("--seed-topn", type=int, default=None, help=argparse.SUPPRESS)
    parser.add_argument("--e-vec-oversample", type=int, default=None, help=argparse.SUPPRESS)
    parser.add_argument("--graph-cap", type=int, default=None, help=argparse.SUPPRESS)
    parser.add_argument("--rrf-k", type=int, default=None, help=argparse.SUPPRESS)
    parser.add_argument("--dialog-v2-event-vec", type=float, default=None, help=argparse.SUPPRESS)
    parser.add_argument("--dialog-v2-vec", type=float, default=None, help=argparse.SUPPRESS)
    parser.add_argument("--dialog-v2-knowledge", type=float, default=None, help=argparse.SUPPRESS)
    parser.add_argument("--dialog-v2-entity", type=float, default=None, help=argparse.SUPPRESS)
    parser.add_argument("--dialog-v2-time", type=float, default=None, help=argparse.SUPPRESS)
    parser.add_argument("--dialog-v2-recency", type=float, default=None, help=argparse.SUPPRESS)
    parser.add_argument("--dialog-v2-signal", type=float, default=None, help=argparse.SUPPRESS)
    parser.add_argument("--dialog-v2-multi", type=float, default=None, help=argparse.SUPPRESS)
    parser.add_argument(
        "--timeout-seconds",
        default=180.0,
        type=float,
        help=argparse.SUPPRESS,
    )
    parser.add_argument(
        "--connect-timeout-seconds",
        default=10.0,
        type=float,
        help=argparse.SUPPRESS,
    )
    parser.add_argument(
        "--write-timeout-seconds",
        default=60.0,
        type=float,
        help=argparse.SUPPRESS,
    )
    parser.add_argument(
        "--pool-timeout-seconds",
        default=10.0,
        type=float,
        help=argparse.SUPPRESS,
    )
    parser.add_argument(
        "--poll-timeout-seconds",
        default=1800.0,
        type=float,
        help=argparse.SUPPRESS,
    )
    parser.add_argument(
        "--poll-interval-seconds",
        default=5.0,
        type=float,
        help=argparse.SUPPRESS,
    )
    args = parser.parse_args()
    return asyncio.run(_run(args))


if __name__ == "__main__":
    raise SystemExit(main())
