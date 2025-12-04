from __future__ import annotations

from typing import Iterable, List, Mapping, Sequence, Tuple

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


def _propose_cross_modal_pending(
    evidences: Sequence[GraphEvidence],
    evidence_to_entity: Mapping[str, str],
    *,
    max_time_diff: float = 1.5,
) -> List[GraphPendingEquiv]:
    """Heuristic cross-modality pending equivalence (voice ↔ face)."""

    voice_evs = [ev for ev in evidences if (ev.modality == "audio" or ev.subtype == "voice")]
    face_evs = [ev for ev in evidences if ev.subtype == "face"]
    proposals: list[GraphPendingEquiv] = []

    for voice in voice_evs:
        for face in face_evs:
            if voice.segment_id is None or face.segment_id is None:
                continue
            if voice.segment_id != face.segment_id:
                continue
            # Prefer explicit speaker/cluster ids when present
            speaker_id = voice.extras.get("speaker_id") if isinstance(voice.extras, Mapping) else None
            cluster_id = face.extras.get("cluster_id") if isinstance(face.extras, Mapping) else None
            if speaker_id is not None and cluster_id is not None and speaker_id != cluster_id:
                continue
            if voice.offset_in_segment is not None and face.offset_in_segment is not None:
                if abs(float(voice.offset_in_segment) - float(face.offset_in_segment)) > max_time_diff:
                    continue
            voice_ent = evidence_to_entity.get(voice.id)
            face_ent = evidence_to_entity.get(face.id)
            if not voice_ent or not face_ent:
                continue
            pid = f"pending_{voice_ent}_to_{face_ent}"
            conf = min(float(voice.confidence), float(face.confidence)) if voice.confidence and face.confidence else None
            proposals.append(
                GraphPendingEquiv(
                    id=pid,
                    entity_id=voice_ent,
                    candidate_id=face_ent,
                    evidence_id=voice.id,
                    confidence=conf,
                )
            )

    return proposals


def build_entities(
    evidences: Sequence[GraphEvidence],
    *,
    threshold: float = 0.9,
    pending_pairs: Sequence[Tuple[str, str, float]] | None = None,
    infer_cross_modal_pending: bool = True,
    max_time_diff: float = 1.5,
) -> Tuple[List[GraphEntity], List[GraphPendingEquiv]]:
    """Cluster evidences into immutable entities and derive pending equivalences."""

    if not evidences:
        return [], []

    labels = cluster_semantic_nodes(evidences, threshold=threshold)
    clusters: dict[int, list[int]] = {}
    for idx, lab in enumerate(labels):
        clusters.setdefault(lab, []).append(idx)

    entities: list[GraphEntity] = []
    evidence_to_entity: dict[str, str] = {}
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
        for evid in ev_ids:
            evidence_to_entity[evid] = ent.id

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

    if infer_cross_modal_pending:
        pending_equivs.extend(
            _propose_cross_modal_pending(
                evidences,
                evidence_to_entity,
                max_time_diff=max_time_diff,
            )
        )

    return entities, pending_equivs


__all__ = ["cluster_semantic_nodes", "build_entities"]
