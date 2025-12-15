from __future__ import annotations

from typing import Any, Dict, List, Tuple


def _collect_unknown(parent_key: str, data: Dict[str, Any], allowed: set[str]) -> List[str]:
    errs: List[str] = []
    for k in data.keys():
        if k not in allowed:
            errs.append(f"unknown_key: {parent_key}.{k}" if parent_key else f"unknown_key: {k}")
    return errs


def validate_config_dict(cfg: Dict[str, Any]) -> Tuple[bool, List[str]]:
    errs: List[str] = []

    # top-level
    top_allowed = {"watcher", "routing", "pipeline", "memory"}
    if not isinstance(cfg, dict):
        return False, ["config_root_not_object"]
    errs += _collect_unknown("", cfg, top_allowed)

    # watcher
    w = cfg.get("watcher", {}) or {}
    if not isinstance(w, dict):
        errs.append("watcher_not_object")
    else:
        w_allowed = {"paths", "patterns", "ignore", "stability_window_sec", "dedup_cache_size", "state_file", "state_save_interval_sec"}
        errs += _collect_unknown("watcher", w, w_allowed)
        if "paths" in w and not isinstance(w.get("paths"), list):
            errs.append("type_mismatch: watcher.paths must be list")

    # routing
    r = cfg.get("routing", {}) or {}
    if not isinstance(r, dict):
        errs.append("routing_not_object")
    else:
        r_allowed = {"rules", "default_user"}
        errs += _collect_unknown("routing", r, r_allowed)
        if "default_user" in r and not isinstance(r.get("default_user"), (list, tuple)):
            errs.append("type_mismatch: routing.default_user must be list")
        rules = r.get("rules") or []
        if rules and not isinstance(rules, list):
            errs.append("type_mismatch: routing.rules must be list")
        for i, rr in enumerate(rules or []):
            if not isinstance(rr, dict):
                errs.append(f"type_mismatch: routing.rules[{i}] must be object")
                continue
            rr_allowed = {"if_path_prefix", "memory_domain", "user_id_append"}
            errs += _collect_unknown(f"routing.rules[{i}]", rr, rr_allowed)

    # pipeline
    p = cfg.get("pipeline", {}) or {}
    if not isinstance(p, dict):
        errs.append("pipeline_not_object")
        p = {}
    p_allowed = {
        "concurrency", "parallel_videos", "max_retries", "backoff_base_ms", "backoff_max_ms",
        "queue_maxsize", "rate_limit_per_sec", "step_timeout_ms", "cache_dir", "artifacts_dir",
        "co_occurs", "enable_ocr", "enable_object", "enable_scene", "enable_diarization",
        "llm_semantic", "merge_policy", "sampling_log", "fps", "summary_sample",
        # legacy/compat: profile.prod.yaml
        "semantic",
    }
    errs += _collect_unknown("pipeline", p, p_allowed)
    # numeric types
    num_fields = [
        "concurrency", "parallel_videos", "max_retries", "backoff_base_ms", "backoff_max_ms",
        "queue_maxsize", "step_timeout_ms"
    ]
    for k in num_fields:
        if k in p and not isinstance(p.get(k), int):
            errs.append(f"type_mismatch: pipeline.{k} must be int")
    if "fps" in p:
        if not isinstance(p.get("fps"), (int, float)):
            errs.append("type_mismatch: pipeline.fps must be number")
        else:
            try:
                if float(p.get("fps")) <= 0:
                    errs.append("invalid_value: pipeline.fps must be > 0")
            except Exception:
                errs.append("type_mismatch: pipeline.fps must be number")
    if "rate_limit_per_sec" in p and not isinstance(p.get("rate_limit_per_sec"), (int, float)):
        errs.append("type_mismatch: pipeline.rate_limit_per_sec must be number")
    # co_occurs
    co = p.get("co_occurs", {}) or {}
    if co and not isinstance(co, dict):
        errs.append("type_mismatch: pipeline.co_occurs must be object")
    else:
        co_allowed = {"time_window_s", "entity_overlap_only", "max_pairs_per_clip"}
        errs += _collect_unknown("pipeline.co_occurs", co, co_allowed)
        if "time_window_s" in co and not isinstance(co.get("time_window_s"), (int, float)):
            errs.append("type_mismatch: pipeline.co_occurs.time_window_s must be number")
        if "entity_overlap_only" in co and not isinstance(co.get("entity_overlap_only"), bool):
            errs.append("type_mismatch: pipeline.co_occurs.entity_overlap_only must be bool")
        if "max_pairs_per_clip" in co and not isinstance(co.get("max_pairs_per_clip"), int):
            errs.append("type_mismatch: pipeline.co_occurs.max_pairs_per_clip must be int")

    # llm_semantic
    l = p.get("llm_semantic", {}) or {}
    if l and not isinstance(l, dict):
        errs.append("type_mismatch: pipeline.llm_semantic must be object")
    else:
        l_allowed = {
            "enable",
            "provider",
            "max_samples_per_type",
            "max_text_len",
            "attach_frames",
            "include_tag_summaries",
            "include_samples",
            "include_allowed_tags",
            "prompt_profile",
            "equivalence_min_conf",
            # legacy/compat: profile.prod.yaml
            "fallback_from_tags",
        }
        errs += _collect_unknown("pipeline.llm_semantic", l, l_allowed)
        if "enable" in l and not isinstance(l.get("enable"), bool):
            errs.append("type_mismatch: pipeline.llm_semantic.enable must be bool")
        if "provider" in l and not isinstance(l.get("provider"), str):
            errs.append("type_mismatch: pipeline.llm_semantic.provider must be string")
        for k in ("max_samples_per_type", "max_text_len"):
            if k in l and not isinstance(l.get(k), int):
                errs.append(f"type_mismatch: pipeline.llm_semantic.{k} must be int")
        if "attach_frames" in l and not isinstance(l.get("attach_frames"), int):
            errs.append("type_mismatch: pipeline.llm_semantic.attach_frames must be int")
        for b in ("include_tag_summaries", "include_samples", "include_allowed_tags"):
            if b in l and not isinstance(l.get(b), bool):
                errs.append(f"type_mismatch: pipeline.llm_semantic.{b} must be bool")
        if "prompt_profile" in l and not isinstance(l.get("prompt_profile"), str):
            errs.append("type_mismatch: pipeline.llm_semantic.prompt_profile must be string")
        if "equivalence_min_conf" in l and not isinstance(l.get("equivalence_min_conf"), (int, float)):
            errs.append("type_mismatch: pipeline.llm_semantic.equivalence_min_conf must be number")

    # semantic (legacy/compat)
    sem = p.get("semantic", {}) or {}
    if sem and not isinstance(sem, dict):
        errs.append("type_mismatch: pipeline.semantic must be object")
    else:
        sem_allowed = {"bilingual_duplicate", "fallback_from_tags"}
        errs += _collect_unknown("pipeline.semantic", sem, sem_allowed)
        for key in ("bilingual_duplicate", "fallback_from_tags"):
            if key in sem and not isinstance(sem.get(key), bool):
                errs.append(f"type_mismatch: pipeline.semantic.{key} must be bool")

    # merge_policy
    mp = p.get("merge_policy", {}) or {}
    if mp and not isinstance(mp, dict):
        errs.append("type_mismatch: pipeline.merge_policy must be object")
    else:
        mp_allowed = {"auto_apply_update", "auto_apply_reinforce", "mode"}
        errs += _collect_unknown("pipeline.merge_policy", mp, mp_allowed)
        for k in ("auto_apply_update", "auto_apply_reinforce"):
            if k in mp and not isinstance(mp.get(k), bool):
                errs.append(f"type_mismatch: pipeline.merge_policy.{k} must be bool")
        if "mode" in mp:
            if not isinstance(mp.get("mode"), str):
                errs.append("type_mismatch: pipeline.merge_policy.mode must be string")
            elif mp.get("mode") not in {"rule", "llm", "hybrid"}:
                errs.append("invalid_value: pipeline.merge_policy.mode must be one of ['rule','llm','hybrid']")

    # sampling_log
    sl = p.get("sampling_log", {}) or {}
    if sl and not isinstance(sl, dict):
        errs.append("type_mismatch: pipeline.sampling_log must be object")
    else:
        sl_allowed = {"enabled", "path", "sample_rate", "max_bytes", "masking"}
        errs += _collect_unknown("pipeline.sampling_log", sl, sl_allowed)
        if "enabled" in sl and not isinstance(sl.get("enabled"), bool):
            errs.append("type_mismatch: pipeline.sampling_log.enabled must be bool")
        if "sample_rate" in sl and not isinstance(sl.get("sample_rate"), (int, float)):
            errs.append("type_mismatch: pipeline.sampling_log.sample_rate must be number")
        if "max_bytes" in sl and not isinstance(sl.get("max_bytes"), int):
            errs.append("type_mismatch: pipeline.sampling_log.max_bytes must be int")
        mk = sl.get("masking", {}) or {}
        if mk and not isinstance(mk, dict):
            errs.append("type_mismatch: pipeline.sampling_log.masking must be object")
        else:
            mk_allowed = {"mask_face_tags", "mask_voice_tags", "mask_text", "max_len"}
            errs += _collect_unknown("pipeline.sampling_log.masking", mk, mk_allowed)
            for b in ("mask_face_tags", "mask_voice_tags", "mask_text"):
                if b in mk and not isinstance(mk.get(b), bool):
                    errs.append(f"type_mismatch: pipeline.sampling_log.masking.{b} must be bool")
            if "max_len" in mk and not isinstance(mk.get("max_len"), int):
                errs.append("type_mismatch: pipeline.sampling_log.masking.max_len must be int")

    # memory
    m = cfg.get("memory", {}) or {}
    if not isinstance(m, dict):
        errs.append("memory_not_object")
    else:
        m_allowed = {"mode", "base_url", "batch", "dedup_enabled"}
        errs += _collect_unknown("memory", m, m_allowed)
        mode = m.get("mode", "local")
        if not isinstance(mode, str) or mode not in ("local", "http"):
            errs.append("invalid_value: memory.mode must be 'local' or 'http'")
        if mode == "http" and not m.get("base_url"):
            errs.append("missing_required: memory.base_url for http mode")
        if "dedup_enabled" in m and not isinstance(m.get("dedup_enabled"), bool):
            errs.append("type_mismatch: memory.dedup_enabled must be bool")
        batch = m.get("batch", {}) or {}
        if batch and not isinstance(batch, dict):
            errs.append("type_mismatch: memory.batch must be object")
        else:
            b_allowed = {"enabled", "max_items"}
            errs += _collect_unknown("memory.batch", batch, b_allowed)
            if "enabled" in batch and not isinstance(batch.get("enabled"), bool):
                errs.append("type_mismatch: memory.batch.enabled must be bool")
            if "max_items" in batch and not isinstance(batch.get("max_items"), int):
                errs.append("type_mismatch: memory.batch.max_items must be int")

    return len(errs) == 0, errs


def validate_config_file(path: str) -> Tuple[bool, List[str]]:
    import os, yaml
    if not os.path.exists(path):
        return False, [f"config_not_found: {path}"]
    try:
        with open(path, "r", encoding="utf-8") as f:
            raw = f.read()
        import os as _os
        raw = _os.path.expandvars(raw)
        cfg = yaml.safe_load(raw) or {}
    except Exception as e:
        return False, [f"yaml_load_error: {e}"]
    return validate_config_dict(cfg)
