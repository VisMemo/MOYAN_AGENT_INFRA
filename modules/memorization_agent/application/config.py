from __future__ import annotations

"""
Config loader for Memorization Agent.

Responsibilities:
- Load YAML config (memorization.config.yaml) with env expansion
- Provide a single source of truth for processing_config (JSON)

Notes:
- processing_config is unified to modules/memorization_agent/config/processing_config.json
  You may override with env MEMA_PROCESSING_CONFIG.
- For backward compatibility, if a legacy configs/processing_config.json is found and
  MEMA_PROCESSING_CONFIG is unset, we will still prefer the module-local config and ignore
  the legacy one. This keeps behavior stable and avoids drift.
"""

from typing import Any, Dict, List
import os
import yaml
import json
import warnings

os.environ.setdefault("ALBUMENTATIONS_DISABLE_VERSION_CHECK", "1")
os.environ.setdefault("ORT_LOGGING_LEVEL", "ERROR")
os.environ.setdefault("INSIGHTFACE_SUPPRESS_VERBOSE", "1")

# Silence Albumentations online version check warnings
try:
    warnings.filterwarnings("ignore", category=UserWarning, module=r"albumentations.*")
except Exception:
    pass

os.environ.setdefault("ALBUMENTATIONS_DISABLE_VERSION_CHECK", "1")
os.environ.setdefault("ORT_LOGGING_LEVEL", "ERROR")
os.environ.setdefault("INSIGHTFACE_SUPPRESS_VERBOSE", "1")

_PROC_CFG_CACHE: Dict[str, Any] | None = None


DEFAULT_CONFIG_PATH = os.path.abspath(
    os.path.join(os.path.dirname(__file__), "..", "config", "memorization.config.yaml")
)


def load_memorization_config(path: str | None = None) -> Dict[str, Any]:
    p = path or DEFAULT_CONFIG_PATH
    if not os.path.exists(p):
        return {}
    try:
        with open(p, "r", encoding="utf-8") as f:
            raw = f.read()
        raw = os.path.expandvars(raw)
        data = yaml.safe_load(raw) or {}
        if not isinstance(data, dict):
            return {}
        # basic defaults
        data.setdefault("pipeline", {})
        data.setdefault("routing", {})
        data.setdefault("memory", {})
        return data
    except Exception:
        return {}


def build_routing_ctx(cfg: Dict[str, Any], video_path: str) -> Dict[str, Any]:
    """Derive routing context from loaded config and video path.

    - user_id: from routing.default_user or rules.user_id_append (first matched)
    - memory_domain: from rules.memory_domain (first matched) else 'general'
    - run_id: basename of video_path
    - enable_diarization: pipeline.enable_diarization
    - memory_mode/base_url: from memory
    - fps: optional (fallback 5)
    - LLM semantic controls: from pipeline.llm_semantic
    """
    routing = cfg.get("routing", {}) or {}
    rules: List[Dict[str, Any]] = routing.get("rules", []) or []
    path_norm = os.path.abspath(video_path)

    memory_domain = "general"
    user_ids: List[str] = list(routing.get("default_user", []) or [])
    for r in rules:
        prefix = str(r.get("if_path_prefix", ""))
        if prefix and path_norm.startswith(os.path.abspath(prefix)):
            if r.get("memory_domain"):
                memory_domain = str(r.get("memory_domain"))
            if r.get("user_id_append"):
                for u in (r.get("user_id_append") or []):
                    if str(u) not in user_ids:
                        user_ids.append(str(u))
            break

    pipeline = cfg.get("pipeline", {}) or {}
    memory = cfg.get("memory", {}) or {}
    llm_sem = (pipeline.get("llm_semantic") or {}) if isinstance(pipeline.get("llm_semantic"), dict) else {}
    merge_policy = (pipeline.get("merge_policy") or {}) if isinstance(pipeline.get("merge_policy"), dict) else {}

    fps_val = pipeline.get("fps", 5)
    try:
        fps_float = float(fps_val)
        if fps_float <= 0:
            fps_float = 5.0
    except Exception:
        fps_float = 5.0

    # ASR/local 模式配置
    asr_cfg = (pipeline.get("asr") or {}) if isinstance(pipeline.get("asr"), dict) else {}
    asr_mode = str(asr_cfg.get("mode", "local")).lower()
    asr_model = str(asr_cfg.get("model_size", "small")).lower()  # tiny|base|small|medium|large
    asr_device = str(asr_cfg.get("device", "auto")).lower()     # auto|cpu|cuda|mps
    asr_seg_s = float(asr_cfg.get("max_segment_s", 15))

    ctx: Dict[str, Any] = {
        "user_id": user_ids or ["subject_1"],
        "memory_domain": memory_domain,
        "run_id": os.path.basename(video_path),
        "enable_diarization": bool(pipeline.get("enable_diarization", False)),
        "memory_mode": str(memory.get("mode", "local")),
        "memory_base_url": memory.get("base_url"),
        "fps": fps_float,
        "asr": {
            "mode": asr_mode,
            "model_size": asr_model,
            "device": asr_device,
            "max_segment_s": asr_seg_s,
        },
    }
    if memory.get("dedup_enabled") is not None:
        try:
            ctx["memory_dedup_enabled"] = bool(memory.get("dedup_enabled"))
        except Exception:
            ctx["memory_dedup_enabled"] = True
    # LLM semantic
    if isinstance(llm_sem, dict):
        ctx["enable_llm_semantic"] = bool(llm_sem.get("enable", False))
        provider_name = llm_sem.get("provider", "default")
        ctx["llm_provider_name"] = str(provider_name) if provider_name is not None else "default"
        # 诊断日志
        try:
            print(f"[Config] llm_sem keys: {list(llm_sem.keys())}")
            print(f"[Config] llm_sem.get('provider'): {llm_sem.get('provider')}")
            print(f"[Config] ctx['llm_provider_name']: {ctx.get('llm_provider_name')}")
        except Exception:
            pass
        # pass-through fine controls for provider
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
            "batch",  # 添加批处理配置的传递
        }
        ctx["llm_semantic"] = {k: v for k, v in llm_sem.items() if k in allowed_llm_keys}
    if isinstance(merge_policy, dict):
        ctx["merge_policy"] = {
            k: v
            for k, v in merge_policy.items()
            if k in ("auto_apply_update", "auto_apply_reinforce", "mode")  # mode: rule | llm | hybrid
        }
    objects_cfg = pipeline.get("objects") if isinstance(pipeline.get("objects"), dict) else {}
    scene_cfg = pipeline.get("scene") if isinstance(pipeline.get("scene"), dict) else {}
    # semantic附加控制（如双语复制）
    semantic_cfg = pipeline.get("semantic") if isinstance(pipeline.get("semantic"), dict) else {}
    ctx["enable_object"] = bool(pipeline.get("enable_object", False))
    ctx["enable_scene"] = bool(pipeline.get("enable_scene", False))
    if objects_cfg:
        ctx["objects"] = dict(objects_cfg)
    if scene_cfg:
        ctx["scene"] = dict(scene_cfg)
    if semantic_cfg:
        ctx["semantic"] = dict(semantic_cfg)
    return ctx


def get_processing_config() -> Dict[str, Any]:
    """Return processing_config as a dict (single source of truth).

    Priority:
    1) Env MEMA_PROCESSING_CONFIG if set
    2) modules/memorization_agent/config/processing_config.json (module-local)
    (Legacy path configs/processing_config.json is intentionally ignored to avoid drift.)
    """
    global _PROC_CFG_CACHE
    if _PROC_CFG_CACHE is not None:
        return _PROC_CFG_CACHE
    # Env override
    env_path = os.getenv("MEMA_PROCESSING_CONFIG")
    candidates: List[str] = []
    if env_path:
        candidates.append(env_path)
    # module-local default
    module_default = os.path.abspath(
        os.path.join(os.path.dirname(__file__), "..", "config", "processing_config.json")
    )
    candidates.append(module_default)
    # Try in order
    for p in candidates:
        try:
            if p and os.path.exists(p):
                with open(p, "r", encoding="utf-8") as f:
                    _PROC_CFG_CACHE = json.load(f) or {}
                return _PROC_CFG_CACHE
        except Exception:
            continue
    _PROC_CFG_CACHE = {}
    return _PROC_CFG_CACHE
