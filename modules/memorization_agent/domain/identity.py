from __future__ import annotations

from typing import Iterable, List, Sequence, Tuple

import numpy as np
from sklearn.cluster import DBSCAN
from sklearn.metrics.pairwise import cosine_similarity

from modules.memorization_agent.domain.models import GraphEntity, GraphEvidence, GraphPendingEquiv


def _prepare_matrix(vectors: Iterable[Sequence[float]]) -> np.ndarray:
    arrs: list[np.ndarray] = []
    dim: int | None = None
    for vec in vectors:
        try:
            arr = np.array(vec, dtype=np.float32).ravel()
        except Exception:
            continue
        if arr.size == 0:
            continue
        if dim is None:
            dim = int(arr.size)
        if arr.size != dim:
            continue
        arrs.append(arr.reshape(1, dim))
    if not arrs:
        return np.zeros((0, 0), dtype=np.float32)
    return np.vstack(arrs)


def cluster_semantic_nodes(nodes: Sequence[GraphEvidence], threshold: float = 0.9) -> List[int]:
    """Cluster semantic/evidence nodes using cosine similarity.

    The implementation mirrors the legacy VideoGraph `_cluster_semantic_nodes`
    logic but is moved into the domain layer to keep ops/videograph.py lean.
    """

    embeddings = [ev.embedding or () for ev in nodes]
    matrix = _prepare_matrix(embeddings)
    if matrix.size == 0:
        return [i for i, _ in enumerate(nodes)]

    similarities = cosine_similarity(matrix)
    distances = 1 - similarities
    distances[distances < 0] = 0
    model = DBSCAN(eps=(1 - threshold), min_samples=1, metric="precomputed")
    labels = model.fit_predict(distances)
    return labels.tolist()


def build_entities(
    evidences: Sequence[GraphEvidence],
    *,
    threshold: float = 0.9,
    pending_pairs: Sequence[Tuple[str, str, float]] | None = None,
) -> Tuple[List[GraphEntity], List[GraphPendingEquiv]]:
    """Cluster evidences into immutable entities and derive pending equivalences."""

    if not evidences:
        return [], []

    labels = cluster_semantic_nodes(evidences, threshold=threshold)
    clusters: dict[int, list[int]] = {}
    for idx, lab in enumerate(labels):
        clusters.setdefault(lab, []).append(idx)

    entities: list[GraphEntity] = []
    for cluster_id, idxs in clusters.items():
        ev_ids = tuple(evidences[i].id for i in idxs)
        label = None
        name = None
        try:
            texts = [evidences[i].text for i in idxs if evidences[i].text]
            if texts:
                label = texts[0]
                name = texts[0]
        except Exception:
            pass
        ent = GraphEntity(
            id=f"entity_{cluster_id}",
            type="UNKNOWN",
            evidence_ids=ev_ids,
            label=label,
            name=name,
        )
        entities.append(ent)

    pending_equivs: list[GraphPendingEquiv] = []
    for pair in pending_pairs or []:
        src, candidate, conf = pair
        pending_equivs.append(
            GraphPendingEquiv(
                id=f"pending_{src}_{candidate}",
                entity_id=src,
                candidate_id=candidate,
                confidence=float(conf),
            )
        )

    return entities, pending_equivs


__all__ = ["cluster_semantic_nodes", "build_entities"]
