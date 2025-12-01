from __future__ import annotations

from typing import Any, Dict
import os
from pathlib import Path
import yaml

try:
    from dotenv import load_dotenv  # type: ignore

    _ROOT_ENV = Path(__file__).resolve().parents[3] / ".env"
    _MOD_ENV = Path(__file__).resolve().parents[1] / "config" / ".env"
    if _ROOT_ENV.exists():
        load_dotenv(_ROOT_ENV, override=False)
    if _MOD_ENV.exists():
        load_dotenv(_MOD_ENV, override=False)
except Exception:
    pass


DEFAULT_CONFIG_PATH = os.path.abspath(
    os.path.join(os.path.dirname(__file__), "..", "config", "memory.config.yaml")
)

# ---- Hard safety limits for search/graph expansion（v0.6 防护层）----
# 通过环境变量可在部署时调整上限；调用方不能绕过这些硬限制。
SEARCH_TOPK_HARD_LIMIT: int = int(os.getenv("MEMORY_SEARCH_TOPK_HARD_LIMIT", "200"))
GRAPH_MAX_HOPS_HARD_LIMIT: int = int(os.getenv("MEMORY_GRAPH_MAX_HOPS_HARD_LIMIT", "4"))
GRAPH_NEIGHBOR_CAP_HARD_LIMIT: int = int(os.getenv("MEMORY_GRAPH_NEIGHBOR_CAP_HARD_LIMIT", "64"))


def load_memory_config(path: str | None = None) -> Dict[str, Any]:
    p = path or DEFAULT_CONFIG_PATH
    if not os.path.exists(p):
        return {}
    try:
        with open(p, "r", encoding="utf-8") as f:
            raw = f.read()
        # 环境变量展开，例如 ${VAR}
        raw = os.path.expandvars(raw)
        data = yaml.safe_load(raw) or {}
        return data if isinstance(data, dict) else {}
    except Exception:
        return {}


def get_search_weights(cfg: Dict[str, Any]) -> Dict[str, float]:
    try:
        weights = cfg.get("memory", {}).get("search", {}).get("rerank", {})
        return {
            "alpha_vector": float(weights.get("alpha_vector", 0.6)),
            "beta_bm25": float(weights.get("beta_bm25", 0.2)),
            "gamma_graph": float(weights.get("gamma_graph", 0.15)),
            "delta_recency": float(weights.get("delta_recency", 0.05)),
            "user_boost": float(weights.get("user_boost", 0.20)),
            "domain_boost": float(weights.get("domain_boost", 0.10)),
            "session_boost": float(weights.get("session_boost", 0.10)),
        }
    except Exception:
        return {
            "alpha_vector": 0.6,
            "beta_bm25": 0.2,
            "gamma_graph": 0.15,
            "delta_recency": 0.05,
            "user_boost": 0.20,
            "domain_boost": 0.10,
            "session_boost": 0.10,
        }


def get_graph_settings(cfg: Dict[str, Any]) -> Dict[str, Any]:
    """Extract graph expansion defaults from config.

    Returns keys: expand(bool), max_hops(int), rel_whitelist(list[str]), neighbor_cap_per_seed(int)
    """
    try:
        g = cfg.get("memory", {}).get("search", {}).get("graph", {})
        expand = bool(g.get("expand", True))
        # clamp hops 和邻居 cap 到安全上限，防止 YAML 配置被误设过大
        raw_max_hops = int(g.get("max_hops", 1))
        max_hops = max(0, min(raw_max_hops, GRAPH_MAX_HOPS_HARD_LIMIT))
        rel_whitelist = list(g.get("rel_whitelist", []) or [])
        raw_cap = int(g.get("neighbor_cap_per_seed", 5))
        cap = max(0, min(raw_cap, GRAPH_NEIGHBOR_CAP_HARD_LIMIT))
        hop1 = float(g.get("hop1_boost", 1.0))
        hop2 = float(g.get("hop2_boost", 0.5))
        r_user = bool(g.get("restrict_to_user", True))
        r_dom = bool(g.get("restrict_to_domain", True))
        allow_cross_user = bool(g.get("allow_cross_user", False))
        allow_cross_domain = bool(g.get("allow_cross_domain", False))
        return {
            "expand": expand,
            "max_hops": max_hops,
            "rel_whitelist": rel_whitelist,
            "neighbor_cap_per_seed": cap,
            "hop1_boost": hop1,
            "hop2_boost": hop2,
            "restrict_to_user": r_user,
            "restrict_to_domain": r_dom,
            "allow_cross_user": allow_cross_user,
            "allow_cross_domain": allow_cross_domain,
        }
    except Exception:
        return {
            "expand": True,
            "max_hops": 1,
            "rel_whitelist": [],
            "neighbor_cap_per_seed": 5,
            "hop1_boost": 1.0,
            "hop2_boost": 0.5,
            "restrict_to_user": True,
            "restrict_to_domain": True,
            "allow_cross_user": False,
            "allow_cross_domain": False,
        }


def get_ann_settings(cfg: Dict[str, Any]) -> Dict[str, Any]:
    """Extract ANN default settings, including default modalities.

    YAML keys under memory.search.ann:
      - default_modalities: [text,image,audio] | omitted
      - default_all_modalities: bool (if true and default_modalities omitted, use all)
    """
    try:
        ann = cfg.get("memory", {}).get("search", {}).get("ann", {})
        dm = ann.get("default_modalities")
        if dm is not None:
            try:
                dm = list(dm)
            except Exception:
                dm = None
        all_flag = bool(ann.get("default_all_modalities", False))
        return {"default_modalities": dm, "default_all_modalities": all_flag}
    except Exception:
        return {"default_modalities": None, "default_all_modalities": False}

def get_llm_multimodal_mapping(cfg: Dict[str, Any]) -> str:
    """Return the multimodal mapping strategy for LLM messages.

    Allowed values (suggested):
      - generic_image_url (default): map media → OpenAI-style content parts {type:text/image_url}
      - none: do not map; send messages as-is
    """
    try:
        m = cfg.get("memory", {}).get("llm", {}).get("multimodal", {})
        strategy = str(m.get("mapping_strategy", "generic_image_url")).strip().lower()
        if strategy in ("generic_image_url", "none"):
            return strategy
        return "generic_image_url"
    except Exception:
        return "generic_image_url"

def get_llm_selection(cfg: Dict[str, Any], kind: str = "text") -> Dict[str, str]:
    """Return LLM selection for given kind: 'text' | 'multimodal'.

    Expected YAML:
      memory.llm.text: { provider: openai, model: gpt-4o-mini }
      memory.llm.multimodal: { provider: openai, model: gpt-4o }

    Provider names follow LiteLLM conventions where possible. Env keys (API keys/base) should
    be provided via .env. For openrouter, model should be the upstream name and we will prefix
    with 'openrouter/' automatically.
    """
    try:
        node = cfg.get("memory", {}).get("llm", {}).get(kind, {})
        provider = str(node.get("provider", "")).strip().lower()
        model = str(node.get("model", "")).strip()
        return {"provider": provider, "model": model}
    except Exception:
        return {"provider": "", "model": ""}
