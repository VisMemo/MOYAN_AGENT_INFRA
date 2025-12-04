from __future__ import annotations

from typing import Any, Dict, Iterable, List

from modules.memory import Edge


def build_located_in_edges(
    *,
    nodes: Iterable[tuple[int, Any]],
    location_to_entry_id: Dict[str, str],
    node_id_to_entry_id: Dict[int, str],
) -> List[Edge]:
    edges: list[Edge] = []
    for nid, node in nodes:
        md = dict(getattr(node, "metadata", {}) or {})
        for key in ("room", "scene"):
            val = md.get(key)
            if val is None:
                continue
            loc_key = f"{key}:{val}"
            loc_eid = location_to_entry_id.get(loc_key)
            if not loc_eid:
                continue
            src_eid = node_id_to_entry_id.get(int(nid))
            if not src_eid:
                continue
            edges.append(Edge(src_id=src_eid, dst_id=loc_eid, rel_type="located_in", weight=1.0))
    return edges


def build_executed_edges(
    *,
    nodes: Iterable[tuple[int, Any]],
    device_to_entry_id: Dict[str, str],
    node_id_to_entry_id: Dict[int, str],
) -> List[Edge]:
    edges: list[Edge] = []
    for nid, node in nodes:
        try:
            md = dict(getattr(node, "metadata", {}) or {})
            device = md.get("device")
            if device is None:
                continue
            dev_key = f"device:{device}"
            dev_eid = device_to_entry_id.get(dev_key)
            if not dev_eid:
                continue
            src_eid = node_id_to_entry_id.get(int(nid))
            if not src_eid:
                continue
            edges.append(Edge(src_id=src_eid, dst_id=dev_eid, rel_type="executed", weight=1.0))
        except Exception:
            continue
    return edges


__all__ = ["build_located_in_edges", "build_executed_edges"]
