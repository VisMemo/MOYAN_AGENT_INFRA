from __future__ import annotations

import logging
import os
import uuid
from dataclasses import dataclass, field
from typing import Any, Dict, List, Mapping

from modules.memorization_agent.application.memory_config import resolve_memory_api_url
_logger = logging.getLogger(__name__)

_TRUE_VALUES = {"1", "true", "yes", "on"}
_FALSE_VALUES = {"0", "false", "no", "off"}


def _parse_bool(raw: Any, *, default: bool = False) -> bool:
    if raw is None:
        return default
    if isinstance(raw, bool):
        return raw
    if isinstance(raw, (int, float)):
        try:
            return float(raw) != 0.0
        except Exception:
            return default
    if isinstance(raw, str):
        s = raw.strip().lower()
        if s in _TRUE_VALUES:
            return True
        if s in _FALSE_VALUES:
            return False
        _logger.warning(
            "memorization.routing.parse_bool.unknown",
            extra={"raw_value": raw, "fallback": default},
        )
        return default
    return bool(raw)


def _env_bool(name: str) -> bool | None:
    raw = os.getenv(name)
    if raw is None:
        return None
    s = raw.strip().lower()
    if s in _TRUE_VALUES:
        return True
    if s in _FALSE_VALUES:
        return False
    _logger.warning(
        "memorization.routing.env_bool.unknown",
        extra={"env": name, "raw_value": raw},
    )
    return None


def _normalize_user_ids(values: List[str] | None) -> List[str]:
    seen = set()
    result: List[str] = []
    for val in values or []:
        s = str(val)
        if s not in seen:
            seen.add(s)
            result.append(s)
    return result or ["subject_1"]


def _parse_fps(raw: Any) -> float:
    try:
        fps_float = float(raw)
        if fps_float <= 0:
            _logger.warning(
                "memorization.routing._parse_fps.invalid_positive_value",
                extra={"raw_value": raw, "parsed": fps_float, "fallback": 5.0},
            )
            return 5.0
        return fps_float
    except (ValueError, TypeError) as e:
        _logger.warning(
            "memorization.routing._parse_fps.conversion_failed",
            extra={"raw_value": raw, "error_type": type(e).__name__, "fallback": 5.0},
        )
        return 5.0


def _derive_base_payload(cfg: Dict[str, Any], video_path: str) -> Dict[str, Any]:
    routing = cfg.get("routing", {}) or {}
    rules: List[Dict[str, Any]] = routing.get("rules", []) or []
    path_norm = os.path.abspath(video_path)

    memory_domain = "general"
    user_ids: List[str] = list(routing.get("default_user", []) or [])
    for rule in rules:
        prefix = str(rule.get("if_path_prefix", ""))
        if prefix and path_norm.startswith(os.path.abspath(prefix)):
            if rule.get("memory_domain"):
                memory_domain = str(rule.get("memory_domain"))
            if rule.get("user_id_append"):
                for uid in (rule.get("user_id_append") or []):
                    if str(uid) not in user_ids:
                        user_ids.append(str(uid))
            break

    pipeline = cfg.get("pipeline", {}) or {}
    memory = cfg.get("memory", {}) or {}
    llm_sem = (
        pipeline.get("llm_semantic")
        if isinstance(pipeline.get("llm_semantic"), dict)
        else {}
    )
    merge_policy = (
        pipeline.get("merge_policy")
        if isinstance(pipeline.get("merge_policy"), dict)
        else {}
    )

    asr_cfg = (pipeline.get("asr") or {}) if isinstance(pipeline.get("asr"), dict) else {}
    asr_mode = str(asr_cfg.get("mode", "local")).lower()
    asr_model = str(asr_cfg.get("model_size", "small")).lower()
    asr_device = str(asr_cfg.get("device", "auto")).lower()
    asr_seg_s = float(asr_cfg.get("max_segment_s", 15))

    env_diarization = _env_bool("MEMA_PIPELINE_ENABLE_DIARIZATION")
    enable_diarization = (
        bool(env_diarization)
        if env_diarization is not None
        else _parse_bool(pipeline.get("enable_diarization", False), default=False)
    )

    mem_mode = os.getenv("MEMA_MEMORY_MODE") or memory.get("mode", "local")
    mem_api_url = resolve_memory_api_url(cfg)
    mem_base_url = os.getenv("MEMA_MEMORY_BASE_URL") or memory.get("base_url") or mem_api_url

    payload: Dict[str, Any] = {
        "user_id": _normalize_user_ids(user_ids),
        "memory_domain": memory_domain,
        "run_id": os.path.basename(video_path),
        "enable_diarization": enable_diarization,
        "memory_mode": str(mem_mode),
        "memory_base_url": mem_base_url,
        "fps": _parse_fps(pipeline.get("fps", 5)),
        "asr": {
            "mode": asr_mode,
            "model_size": asr_model,
            "device": asr_device,
            "max_segment_s": asr_seg_s,
        },
    }
    if mem_api_url:
        payload["memory_api_url"] = mem_api_url

    if memory.get("dedup_enabled") is not None:
        try:
            payload["memory_dedup_enabled"] = _parse_bool(memory.get("dedup_enabled"), default=True)
        except (ValueError, TypeError) as e:
            _logger.warning(
                "memorization.routing._derive_base_payload.dedup_enabled_conversion_failed",
                extra={"raw_value": memory.get("dedup_enabled"), "error_type": type(e).__name__, "fallback": True},
            )
            payload["memory_dedup_enabled"] = True

    if isinstance(llm_sem, dict):
        env_llm_sem = _env_bool("MEMA_PIPELINE_LLM_SEMANTIC_ENABLE")
        payload["enable_llm_semantic"] = (
            bool(env_llm_sem) if env_llm_sem is not None else _parse_bool(llm_sem.get("enable", False), default=False)
        )
        provider_name = llm_sem.get("provider", "default")
        payload["llm_provider_name"] = (
            str(provider_name) if provider_name is not None else "default"
        )
        allowed_llm_keys = {
            "max_samples_per_type",
            "max_text_len",
            "attach_frames",
            "include_tag_summaries",
            "include_samples",
            "include_allowed_tags",
            "prompt_profile",
            "equivalence_min_conf",
            "fallback_from_tags",
            "batch",
        }
        payload["llm_semantic"] = {k: v for k, v in llm_sem.items() if k in allowed_llm_keys}

    if isinstance(merge_policy, dict):
        payload["merge_policy"] = {
            k: v
            for k, v in merge_policy.items()
            if k in ("auto_apply_update", "auto_apply_reinforce", "mode", "auto_apply_backfill")
        }

    objects_cfg = pipeline.get("objects") if isinstance(pipeline.get("objects"), dict) else {}
    scene_cfg = pipeline.get("scene") if isinstance(pipeline.get("scene"), dict) else {}
    semantic_cfg = pipeline.get("semantic") if isinstance(pipeline.get("semantic"), dict) else {}
    identity_cfg = pipeline.get("identity") if isinstance(pipeline.get("identity"), dict) else {}
    env_enable_object = _env_bool("MEMA_PIPELINE_ENABLE_OBJECT")
    env_enable_scene = _env_bool("MEMA_PIPELINE_ENABLE_SCENE")
    payload["enable_object"] = (
        bool(env_enable_object)
        if env_enable_object is not None
        else _parse_bool(pipeline.get("enable_object", False), default=False)
    )
    payload["enable_scene"] = (
        bool(env_enable_scene)
        if env_enable_scene is not None
        else _parse_bool(pipeline.get("enable_scene", False), default=False)
    )
    if objects_cfg:
        payload["objects"] = dict(objects_cfg)
    if scene_cfg:
        payload["scene"] = dict(scene_cfg)
    if semantic_cfg:
        payload["semantic"] = dict(semantic_cfg)
    if identity_cfg:
        payload["identity"] = dict(identity_cfg)
    return payload


@dataclass(frozen=True)
class RoutingContext:
    tenant_id: str
    user_ids: List[str]
    memory_domain: str
    run_id: str
    trace_id: str
    payload: Dict[str, Any] = field(default_factory=dict)

    def to_headers(self) -> Dict[str, str]:
        return build_routing_headers(
            {
                "tenant_id": self.tenant_id,
                "run_id": self.run_id,
                "user_id": self.user_ids,
            }
        )

    def as_dict(self) -> Dict[str, Any]:
        data = dict(self.payload)
        data.update(
            {
                "tenant_id": self.tenant_id,
                "user_id": list(self.user_ids),
                "memory_domain": self.memory_domain,
                "run_id": self.run_id,
                "trace_id": self.trace_id,
                "routing_headers": self.to_headers(),
            }
        )
        return data


def build_routing_headers(routing_ctx: Mapping[str, Any] | None) -> Dict[str, str]:
    if routing_ctx is None:
        return {}
    tenant_id = str(routing_ctx.get("tenant_id") or "default")
    run_id = str(routing_ctx.get("run_id") or "")
    user_ids_raw = routing_ctx.get("user_id") or routing_ctx.get("user_ids") or []
    user_ids = _normalize_user_ids(user_ids_raw if isinstance(user_ids_raw, list) else [user_ids_raw])
    return {
        "X-Tenant-ID": tenant_id,
        "X-Run-ID": run_id,
        "X-User-ID": ",".join(user_ids),
    }


def build_routing_context(
    cfg: Dict[str, Any],
    video_path: str,
    *,
    run_id: str | None = None,
    trace_id: str | None = None,
    tenant_id: str | None = None,
) -> RoutingContext:
    base_payload = _derive_base_payload(cfg, video_path)
    resolved_tenant = tenant_id or cfg.get("tenant_id") or cfg.get("routing", {}).get("tenant_id") or "default"
    resolved_run_id = run_id or base_payload.get("run_id") or os.path.basename(video_path)
    resolved_trace_id = trace_id or f"{resolved_run_id}::{uuid.uuid4().hex}"
    resolved_user_ids = _normalize_user_ids(base_payload.get("user_id"))
    resolved_memory_domain = str(base_payload.get("memory_domain") or "general")

    enriched_payload = dict(base_payload)
    enriched_payload.update(
        {
            "tenant_id": resolved_tenant,
            "user_id": resolved_user_ids,
            "memory_domain": resolved_memory_domain,
            "run_id": resolved_run_id,
            "trace_id": resolved_trace_id,
        }
    )
    enriched_payload["routing_headers"] = build_routing_headers(
        {
            "tenant_id": resolved_tenant,
            "run_id": resolved_run_id,
            "user_id": resolved_user_ids,
        }
    )

    return RoutingContext(
        tenant_id=str(resolved_tenant),
        user_ids=resolved_user_ids,
        memory_domain=resolved_memory_domain,
        run_id=str(resolved_run_id),
        trace_id=str(resolved_trace_id),
        payload=enriched_payload,
    )
