from __future__ import annotations

from dataclasses import dataclass
from typing import List, Tuple


@dataclass(frozen=True)
class AblationSpec:
    name: str
    title: str
    hypothesis: str
    disabled_routes: Tuple[str, ...] = ()
    disabled_backlinks: Tuple[str, ...] = ()
    disabled_signals: Tuple[str, ...] = ()
    source_native_only: bool = False
    reranker_enabled: bool = True

    def cli_flags(self, *, reranker_pool_size: int) -> List[str]:
        flags: List[str] = []
        if self.disabled_routes:
            flags.extend(["--dialog-v2-test-disabled-routes", ",".join(self.disabled_routes)])
        if self.disabled_backlinks:
            flags.extend(["--dialog-v2-test-disabled-backlinks", ",".join(self.disabled_backlinks)])
        if self.disabled_signals:
            flags.extend(["--dialog-v2-test-disabled-signals", ",".join(self.disabled_signals)])
        if self.source_native_only:
            flags.append("--dialog-v2-test-source-native-only")
        if self.reranker_enabled:
            flags.extend(
                [
                    "--dialog-v2-reranker-enabled",
                    "--dialog-v2-reranker-engine",
                    "native",
                    "--dialog-v2-reranker-stage",
                    "preselect",
                    "--dialog-v2-reranker-score-mode",
                    "rerank_only",
                    "--dialog-v2-reranker-pool-size",
                    str(int(reranker_pool_size)),
                ]
            )
        return flags


def default_ablation_specs() -> List[AblationSpec]:
    return [
        AblationSpec(
            name="baseline_rerank_only",
            title="Baseline",
            hypothesis="Full dialog_v2_test retrieval with rerank_only serves as the control arm.",
        ),
        AblationSpec(
            name="no_event_route",
            title="No Event Route",
            hypothesis="Strictly removes event seed, event backlink, and event-derived graph signal while keeping the other routes active.",
            disabled_routes=("event",),
            disabled_backlinks=("event",),
            disabled_signals=("event", "graph_signal"),
            source_native_only=True,
        ),
        AblationSpec(
            name="no_evidence_route",
            title="No Evidence Route",
            hypothesis="Strictly removes utterance semantic retrieval and evidence-derived graph signal while keeping event/fact structure active.",
            disabled_routes=("evidence",),
            disabled_signals=("evidence", "graph_signal"),
        ),
        AblationSpec(
            name="no_time_route",
            title="No Time Route",
            hypothesis="Strictly removes time route, recency, and timestamp leakage from rerank/QA/final evidence.",
            disabled_routes=("time",),
            disabled_signals=("time", "timestamp", "recency", "graph_signal"),
        ),
        AblationSpec(
            name="plain_semantic_rag",
            title="Plain Semantic RAG",
            hypothesis="Keeps only utterance semantic retrieval in source-native mode, disables structural routes/backlinks, and turns off reranker.",
            disabled_routes=("event", "knowledge", "entity", "time"),
            disabled_backlinks=("event",),
            disabled_signals=("event", "time", "timestamp", "recency", "graph_signal"),
            source_native_only=True,
            reranker_enabled=False,
        ),
    ]


def spec_by_name(name: str) -> AblationSpec:
    normalized = str(name or "").strip()
    for spec in default_ablation_specs():
        if spec.name == normalized:
            return spec
    raise KeyError(f"unknown ablation spec: {name}")
