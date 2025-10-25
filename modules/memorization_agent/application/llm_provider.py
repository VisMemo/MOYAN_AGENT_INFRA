from __future__ import annotations

"""
LLM 语义增强的注入式接口。

设计目标：
- Memorization Agent 不直接依赖具体的 llm_adapter，而是通过 Provider 注入；
- 默认 Provider 可桥接到 modules.memory.application.llm_adapter（LiteLLM），也可以替换为其他实现；
- 在测试中可注入一个 FakeProvider，便于稳定验证。
"""

from typing import List, Dict, Any, Optional, Protocol
import re


class LLMProvider(Protocol):
    def generate_semantic_memories(self, ctx: Dict[str, Any]) -> List[str]:
        """根据上下文（frames/faces/voices/片段文本等）生成高层语义结论列表。

        返回值：若无法生成（或禁用），返回空列表。
        """
        ...


class DefaultLLMProvider:
    """默认 Provider：桥接到 memory 模块的 llm_adapter。

    说明：
    - 这里不绑定具体多模态提示，仅示意注入式调用；
    - 实际提示词与多模态输入构造可在后续阶段完善（迁移 m3-agent 的 prompts 思想）；
    - 如果环境没有配置 LLM，返回空列表（不影响主流程）。
    """

    def __init__(self) -> None:
        try:
            from modules.memory.application.llm_adapter import build_llm_from_config  # type: ignore

            self._adapter = build_llm_from_config("multimodal")
        except Exception:
            self._adapter = None

    def generate_semantic_memories(self, ctx: Dict[str, Any]) -> List[str]:
        if self._adapter is None:
            return []
        # 极简占位：将部分上下文打包为文本，走一次 JSON 响应格式的生成。
        # 后续将迁移 m3 的多模态视频上下文构造与提示词。
        frames = ctx.get("slice", {}).get("frames") or []
        faces = list((ctx.get("vision", {}) or {}).keys())
        prompt = (
            "Extract 1-3 high-level semantic facts about the video portion. "
            "Return JSON {\"facts\":[...]} without explanations."
        )
        user = {
            "role": "user",
            "content": f"frames={len(frames)}; faces_keys={faces[:5]}"
        }
        try:
            raw = self._adapter.generate([{"role": "system", "content": prompt}, user], response_format={"type": "json_object"})
            import json

            data = json.loads(raw)
            facts = data.get("facts")
            if isinstance(facts, list):
                return [str(x) for x in facts if str(x).strip()]
        except Exception:
            return []
        return []


class _AdapterProtocol(Protocol):
    def generate(self, messages: List[Dict[str, Any]], response_format: Optional[Dict[str, Any]] = None) -> str: ...


class M3StyleLLMProvider:
    """迁移自 m3-agent 思想的语义增强 Provider（多模态上下文 → LLM → JSON 事实）。

    设计：
    - 构造紧凑的文本上下文（基于 VideoGraph 的节点与关系摘要；如无 vg，退化使用 frames/vision/audio 简要信息）；
    - 使用严格 JSON 输出格式：{"facts": ["..."]}；
    - 允许注入自定义 adapter（用于测试或替换实现）。
    """

    def __init__(self, adapter: Optional[_AdapterProtocol] = None) -> None:
        if adapter is not None:
            self._adapter = adapter
        else:
            try:
                from modules.memory.application.llm_adapter import build_llm_from_config  # type: ignore

                self._adapter = build_llm_from_config("multimodal")
            except Exception:
                self._adapter = None

    def _summarize_vg(self, vg: Any, limit: int = 5) -> str:
        try:
            nodes = getattr(vg, "nodes", {}) or {}
            faces = [nid for nid, n in nodes.items() if getattr(n, "type", None) == "img"]
            voices = [nid for nid, n in nodes.items() if getattr(n, "type", None) == "voice"]
            episodic = [nid for nid, n in nodes.items() if getattr(n, "type", None) == "episodic"]
            semantic = [nid for nid, n in nodes.items() if getattr(n, "type", None) == "semantic"]
            def _take(lst):
                return ",".join([str(x) for x in lst[:limit]])
            return (
                f"faces=[{_take(faces)}]; voices=[{_take(voices)}]; "
                f"episodic=[{_take(episodic)}]; semantic=[{_take(semantic)}]"
            )
        except Exception:
            return ""

    def _sample_texts(self, vg: Any, node_type: str, limit: int = 5, max_len: int = 120) -> List[str]:
        """从 VG 中抽取若干 episodic/semantic 文本样本，附加简要位置信息。

        输出短句，形式如："[episodic t=123] Person enters room"。
        若无时间戳/clip 信息，仅输出文本。
        """
        out: List[str] = []
        items: List[tuple] = []  # (ts_sort, nid_tie_breaker, sample)
        try:
            nodes = getattr(vg, "nodes", {}) or {}
            for nid, n in nodes.items():
                if getattr(n, "type", None) != node_type:
                    continue
                md = getattr(n, "metadata", {}) or {}
                texts = md.get("contents") or []
                if not isinstance(texts, list) or not texts:
                    continue
                text = str(texts[0]).strip()
                text = self._denoise_text(text, max_len=max_len)
                if not text:
                    continue
                ts = md.get("timestamp")
                clip = md.get("clip_id")
                # 构造更明确的位置信息标识（clip 与时间戳）
                if ts is not None and clip is not None:
                    prefix = f"[{node_type} clip={clip} t={ts}] "
                elif ts is not None:
                    prefix = f"[{node_type} t={ts}] "
                elif clip is not None:
                    prefix = f"[{node_type} clip={clip}] "
                else:
                    prefix = f"[{node_type}] "
                sample = (prefix + text) if text else text
                # 排序键：优先时间戳从小到大，无时间戳的放末尾；
                # 同为无时间戳时用 nid 作为稳定的次级排序，保证输出稳定。
                ts_sort = ts if isinstance(ts, (int, float)) else float("inf")
                try:
                    nid_sort = int(nid)
                except Exception:
                    nid_sort = 0
                items.append((ts_sort, nid_sort, sample))
        except Exception:
            return out
        # 排序并截断
        items.sort(key=lambda x: (x[0], x[1]))
        for _, __, s in items[:limit]:
            out.append(s)
        return out

    def generate_semantic_memories(self, ctx: Dict[str, Any]) -> List[str]:
        if self._adapter is None:
            return []
        vg = ctx.get("vg")
        frames = ctx.get("slice", {}).get("frames") or []
        asr_count = 0
        try:
            aud = ctx.get("audio", {}) or {}
            # 仅统计数量做简要提示
            for arr in (aud.get("id2audios", {}) or {}).values():
                asr_count += len(arr or [])
        except Exception:
            pass

        vg_summary = self._summarize_vg(vg) if vg is not None else ""
        prompt = (
            "You are a video understanding assistant. Given the following condensed context, "
            "extract 1-5 high-level facts about the video. Facts should be short, unambiguous, and useful for memory. "
            "Return strict JSON: {\"facts\":[...]} only."
        )
        user = {
            "role": "user",
            "content": f"frames={len(frames)}; asr_segments≈{asr_count}; vg_summary: {vg_summary}",
        }
        try:
            raw = self._adapter.generate([{"role": "system", "content": prompt}, user], response_format={"type": "json_object"})
            import json

            data = json.loads(raw)
            facts = data.get("facts")
            if isinstance(facts, list):
                return [str(x) for x in facts if str(x).strip()]
        except Exception:
            return []
        return []

    def _validate_structured(self, data: Dict[str, Any], allowed_tags: Optional[List[str]] = None, *, min_conf: float = 0.0) -> Dict[str, Any]:
        """严格校验与规范化 LLM 返回的结构化结果。

        要求：
        - episodic/semantic: list[str]，长度限制，去空白。
        - equivalence: list[[tag, character]]，其中 tag ∈ {face_\d+, voice_\d+}（大小写均可），character 为非空字符串。
        - 截断长度，防止过长输出导致写入膨胀。
        """
        episodic = data.get("episodic") or []
        semantic = data.get("semantic") or []
        equivalence = data.get("equivalence") or []

        def _norm_list_str(xs: Any, max_len: int) -> List[str]:
            out: List[str] = []
            if isinstance(xs, list):
                for x in xs:
                    if isinstance(x, str):
                        s = x.strip()
                        if s:
                            out.append(s)
                        if len(out) >= max_len:
                            break
            return out

        epi = _norm_list_str(episodic, 8)
        sem = _norm_list_str(semantic, 12)

        tag_pat = re.compile(r"^(face|voice)_(\d+)$", re.IGNORECASE)
        eq: List[List[str]] = []
        if isinstance(equivalence, list):
            for p in equivalence:
                tag = None
                ch = None
                conf = 1.0
                if isinstance(p, list) and len(p) == 2:
                    a, b = str(p[0]).strip(), str(p[1]).strip()
                    if not a or not b:
                        continue
                    a_is_tag = tag_pat.match(a) is not None
                    b_is_tag = tag_pat.match(b) is not None
                    if a_is_tag and not b_is_tag:
                        tag, ch = a, b
                    elif b_is_tag and not a_is_tag:
                        tag, ch = b, a
                    else:
                        continue
                elif isinstance(p, dict):
                    if p.get("tag") and p.get("character"):
                        tag = str(p.get("tag")).strip()
                        ch = str(p.get("character")).strip()
                    elif isinstance(p.get("pair"), list) and len(p.get("pair")) == 2:
                        a, b = str(p["pair"][0]).strip(), str(p["pair"][1]).strip()
                        a_is_tag = tag_pat.match(a) is not None
                        b_is_tag = tag_pat.match(b) is not None
                        if a_is_tag and not b_is_tag:
                            tag, ch = a, b
                        elif b_is_tag and not a_is_tag:
                            tag, ch = b, a
                    if isinstance(p.get("score"), (int, float)):
                        conf = float(p.get("score"))
                    elif isinstance(p.get("conf"), (int, float)):
                        conf = float(p.get("conf"))
                if not tag or not ch:
                    continue
                tag = tag.lower()
                if allowed_tags is not None and tag not in set(allowed_tags):
                    continue
                try:
                    if conf < float(min_conf):
                        continue
                except Exception:
                    pass
                eq.append([tag, ch])
                if len(eq) >= 16:
                    break

        return {"episodic": epi, "semantic": sem, "equivalence": eq}

    def _collect_allowed_tags(self, vg: Any, limit: int = 50) -> List[str]:
        try:
            nodes = getattr(vg, "nodes", {}) or {}
            tags: List[str] = []
            for nid, n in nodes.items():
                t = getattr(n, "type", None)
                if t == "img":
                    tags.append(f"face_{nid}")
                elif t == "voice":
                    tags.append(f"voice_{nid}")
                if len(tags) >= limit:
                    break
            return tags
        except Exception:
            return []

    def _collect_allowed_tags_and_stats(self, vg: Any, limit: int = 50) -> tuple[List[str], Dict[str, int]]:
        """返回 (tags, stats)；stats[tag] = count（基于节点 embeddings 长度的粗略出现次数）。"""
        try:
            nodes = getattr(vg, "nodes", {}) or {}
            stats: Dict[str, int] = {}
            for nid, n in nodes.items():
                t = getattr(n, "type", None)
                tag = None
                if t == "img":
                    tag = f"face_{nid}"
                elif t == "voice":
                    tag = f"voice_{nid}"
                if tag is None:
                    continue
                emb = getattr(n, "embeddings", None) or []
                cnt = len(emb) if isinstance(emb, list) else 1
                stats[tag] = cnt if cnt > 0 else 1
            # 取前 limit 个（按 count 降序，再按 tag 升序）
            ordered = sorted(stats.items(), key=lambda kv: (-kv[1], kv[0]))[:limit]
            tags = [k for k, _ in ordered]
            stats2 = {k: v for k, v in ordered}
            return tags, stats2
        except Exception:
            return [], {}

    def _build_tag_summaries(self, vg: Any, tags: List[str]) -> Dict[str, Any]:
        """为每个 tag 生成轻量摘要：count 与 clip 分布（Top-2）。"""
        result: Dict[str, Any] = {}
        try:
            nodes = getattr(vg, "nodes", {}) or {}
            for tag in tags:
                # tag 形如 face_<id> 或 voice_<id>
                try:
                    nid = int(tag.split("_", 1)[1])
                except Exception:
                    continue
                n = nodes.get(nid)
                if n is None:
                    continue
                emb = getattr(n, "embeddings", None) or []
                count = len(emb) if isinstance(emb, list) else 1
                md = getattr(n, "metadata", {}) or {}
                clip = md.get("clip_id")
                # 这里没有全轨迹统计的上下文，仅从该节点抽取单个 clip，如果将来节点合并可扩展为计数 map
                clips = {}
                if clip is not None:
                    clips[str(clip)] = count if count > 0 else 1
                result[tag] = {"count": count, "clips": clips}
        except Exception:
            return result
        return result

    def _denoise_text(self, text: str, max_len: int = 120) -> str:
        """去噪与截断：
        - 折叠空白（空格/换行/制表）为单空格；
        - 去掉多余标点连串（最多保留 3 个）；
        - 截断到 max_len（加省略号）。
        """
        try:
            s = str(text)
            # 折叠各种空白
            s = re.sub(r"\s+", " ", s).strip()
            # 限制标点连串长度
            s = re.sub(r"([!?,。；；，、\.])\1{3,}", r"\1\1\1", s)
            if len(s) > max_len:
                s = s[: max_len - 1].rstrip() + "…"
            return s
        except Exception:
            return str(text)[:max_len]

    def generate_structured(self, ctx: Dict[str, Any]) -> Dict[str, Any]:
        """返回结构化输出：{"episodic": [], "semantic": [], "equivalence": [["face_1","character_A"], ...]}"""
        if self._adapter is None:
            return {"episodic": [], "semantic": [], "equivalence": []}
        vg = ctx.get("vg")
        frames = ctx.get("slice", {}).get("frames") or []
        vg_summary = self._summarize_vg(vg) if vg is not None else ""
        allowed_tags_opt: Optional[List[str]] = None
        tag_stats: Dict[str, int] = {}
        tag_summaries: Dict[str, Any] = {}
        if vg is not None:
            tags, stats = self._collect_allowed_tags_and_stats(vg)
            allowed_tags_opt, tag_stats = tags, stats
            tag_summaries = self._build_tag_summaries(vg, tags)
        # 采样文本（少量）帮助模型对齐上下文
        # 读取可选参数：每类样本注入条数、样本文本长度上限
        llm_opts = (ctx.get("routing_ctx", {}) or {}).get("llm_semantic", {}) or {}
        max_per_type = int(llm_opts.get("max_samples_per_type", 3))
        max_text_len = int(llm_opts.get("max_text_len", 120))
        include_samples = bool(llm_opts.get("include_samples", True))
        include_tag_summaries = bool(llm_opts.get("include_tag_summaries", True))
        include_allowed_tags = bool(llm_opts.get("include_allowed_tags", True))
        epi_out: List[str] = []
        sem_out: List[str] = []
        if include_samples and vg is not None:
            epi_samples = self._sample_texts(vg, "episodic", limit=5, max_len=max_text_len)
            sem_samples = self._sample_texts(vg, "semantic", limit=5, max_len=max_text_len)
            epi_out = epi_samples[: max(0, max_per_type)]
            sem_out = sem_samples[: max(0, max_per_type)]
        # 读取提示配置档
        profile = str(llm_opts.get("prompt_profile", "strict_json")).lower()
        if profile == "equivalence_focus":
            prompt = (
                "Profile: equivalence_focus. You are a video understanding assistant. Focus on high-precision equivalence mapping.\n"
                "Produce strict JSON with keys: episodic, semantic, equivalence. Keep episodic/semantic concise; prioritize precision for equivalence.\n"
                "- equivalence (<= 16): pairs linking 'face_<id>' or 'voice_<id>' to a character; skip if unsure.\n"
                "Use allowed_tags (if any) only; do not invent. Output MUST be a single JSON object."
            )
        elif profile == "rich_context":
            prompt = (
                "Profile: rich_context. You are a video understanding assistant. Given condensed context, "
                "produce strict JSON with keys: episodic, semantic, equivalence.\n"
                "Provide richer contextualization when forming semantic facts, but keep outputs concise.\n"
                "- episodic (<= 8): ordered atomic captions.\n"
                "- semantic (<= 12): lasting facts.\n"
                "- equivalence (<= 16): pairs linking 'face_<id>' or 'voice_<id>' to a character.\n"
                "Write fluent Chinese sentences; avoid template phrases like 'contains ...'. Prefer subject–verb–object with scene/time hints.\n"
                "Use allowed_tags (if any) only; do not invent. Output MUST be a single JSON object."
            )
        else:
            prompt = (
                "Profile: strict_json. You are a video understanding assistant. Given condensed context, produce strict JSON with keys: "
                "episodic, semantic, equivalence.\n"
                "- episodic: ordered short captions describing what happens in the clip (<= 8 items).\n"
                "- semantic: lasting facts useful for future reasoning (<= 12 items).\n"
                "- equivalence: pairs linking a tag to a character, where tag is 'face_<id>' or 'voice_<id>', e.g., ['face_3','Alice'] (<= 16 pairs).\n"
                "Write fluent Chinese sentences; avoid template phrases like 'contains ...'. Prefer subject–verb–object with scene/time hints.\n"
                "Use only the allowed tags listed (if any); do not invent new tags. Use tag_summaries to ground equivalence choices.\n"
                "Rules: Do not invent new tags or characters. Prefer precision over recall for equivalence (skip if unsure).\n"
                "Output MUST be a single JSON object with only the specified keys."
            )
        # 组装用户内容为 content parts：
        # - 首个文本分片：明确指令（原 system 提示词）
        # - 第二个文本分片：上下文（帧数/样本/标签等）
        # - 后续分片：图片 image_url（data URL）
        def _build_user_with_prompt(prompt_text: str, attach_frames_override: Optional[int] = None) -> Dict[str, Any]:
            parts: List[Dict[str, Any]] = []
            parts.append({"type": "text", "text": prompt_text})
            ctx_text_segs: List[str] = []
            ctx_text_segs.append(f"frames={len(frames)}; vg_summary: {vg_summary}")
            if include_allowed_tags:
                ctx_text_segs.append(f"allowed_tags={allowed_tags_opt or []}; tag_stats={tag_stats}")
            if include_samples:
                ctx_text_segs.append(f"episodic_samples={epi_out}; semantic_samples={sem_out}")
            if include_tag_summaries:
                ctx_text_segs.append(f"tag_summaries={tag_summaries}")
            parts.append({"type": "text", "text": "; ".join(ctx_text_segs)})
            # 附件帧（作为 image_url 分片）
            try:
                import os as _os
                _attach = attach_frames_override
                if _attach is None:
                    _attach = int(llm_opts.get("attach_frames")) if isinstance(llm_opts.get("attach_frames"), int) else int(_os.getenv("MEMA_ATTACH_FRAMES", "2"))
                if _attach < 0:
                    _attach = 2
                if isinstance(frames, list) and int(_attach) > 0:
                    for b64 in frames[: int(_attach)]:
                        parts.append({"type": "image_url", "image_url": {"url": f"data:image/jpeg;base64,{b64}"}})
            except Exception:
                pass
            return {"role": "user", "content": parts}

        user = _build_user_with_prompt(prompt)
        def _strip_box_and_extract_json(text: str) -> Dict[str, Any] | None:
            try:
                s = text
                if isinstance(s, str):
                    if "<|begin_of_box|>" in s and "<|end_of_box|>" in s:
                        s = s.split("<|begin_of_box|>", 1)[-1].split("<|end_of_box|>", 1)[0]
                import json as _json
                return _json.loads(s)
            except Exception:
                try:
                    import re as _re, json as _json
                    m = _re.search(r"\{[\s\S]*\}", str(text))
                    if m:
                        return _json.loads(m.group(0))
                except Exception:
                    return None
            return None

        def _coerce_structured(data: Dict[str, Any]) -> Dict[str, Any]:
            """容错：将多种返回结构归一到 {episodic, semantic, equivalence}。

            兼容场景：
            - {"caption": "..."} 或 {"captions": [..]} → semantic
            - {"facts": [..]} → semantic
            - {"semantic": "..."} → [semantic]
            - 无法识别时返回空结构
            """
            try:
                if not isinstance(data, dict):
                    return {"episodic": [], "semantic": [], "equivalence": []}
                epi = data.get("episodic")
                sem = data.get("semantic")
                eq = data.get("equivalence")
                # 兼容 "facts" / "caption(s)"
                if sem is None and isinstance(data.get("facts"), list):
                    sem = data.get("facts")
                if sem is None and isinstance(data.get("caption"), str):
                    sem = [data.get("caption")]
                if sem is None and isinstance(data.get("captions"), list):
                    sem = data.get("captions")
                # 归一化类型
                if isinstance(epi, str):
                    epi = [epi]
                if not isinstance(epi, list):
                    epi = []
                if isinstance(sem, str):
                    sem = [sem]
                if not isinstance(sem, list):
                    sem = []
                if not isinstance(eq, list):
                    eq = []
                # 去空白并截断
                epi = [self._denoise_text(str(x)) for x in epi if str(x).strip()]
                sem = [self._denoise_text(str(x)) for x in sem if str(x).strip()]
                return {"episodic": epi, "semantic": sem, "equivalence": eq}
            except Exception:
                return {"episodic": [], "semantic": [], "equivalence": []}

        def _call_with_media(attach: bool, user_msg: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
            # 采用单一 user 消息承载完整指令与上下文 + 媒体分片，兼容忽略 system 的提供商
            u = dict(user_msg or user)
            # First try without response_format (more compatible), then fallback to json_object
            last_raw: Optional[str] = None
            raw = self._adapter.generate([u], response_format=None)
            last_raw = raw if isinstance(raw, str) else None
            data = _strip_box_and_extract_json(raw) if isinstance(raw, str) else None
            if not isinstance(data, dict):
                raw2 = self._adapter.generate([u], response_format={"type": "json_object"})
                last_raw = raw2 if isinstance(raw2, str) else last_raw
                data = _strip_box_and_extract_json(raw2) if isinstance(raw2, str) else None
            # 支持 v2：允许出现 version/schema_version 字段，内容键保持不变
            if isinstance(data, dict):
                # 等价对置信阈（默认 0）
                min_conf = 0.0
                try:
                    if isinstance(llm_opts.get("equivalence_min_conf"), (int, float)):
                        min_conf = float(llm_opts.get("equivalence_min_conf"))
                except Exception:
                    min_conf = 0.0
                # 先做宽松归一化，再做严格校验
                coerced = _coerce_structured(data)
                return self._validate_structured(coerced, allowed_tags=allowed_tags_opt, min_conf=min_conf)
            # 若两次解析均失败，但最后一次原始文本非空，视作 caption 进行兜底
            if isinstance(last_raw, str) and last_raw.strip():
                coerced = _coerce_structured({"caption": last_raw.strip()})
                min_conf = 0.0
                try:
                    if isinstance(llm_opts.get("equivalence_min_conf"), (int, float)):
                        min_conf = float(llm_opts.get("equivalence_min_conf"))
                except Exception:
                    min_conf = 0.0
                return self._validate_structured(coerced, allowed_tags=allowed_tags_opt, min_conf=min_conf)
            return {"episodic": [], "semantic": [], "equivalence": []}

        # 首次尝试携带媒体；若失败或结果过少/无效，进行二次极简提示回退
        try:
            res = _call_with_media(True)
        except Exception as e1:
            try:
                print(f"[LLM semantic] adapter error with media: {e1}")
            except Exception:
                pass
            res = {"episodic": [], "semantic": [], "equivalence": []}

        def _looks_invalid(sem: List[str]) -> bool:
            if not sem:
                return True
            # 典型“明白了/好的/Let's/ Got it”类回应，视作无效
            s0 = (sem[0] or "").strip().lower()
            bad_tokens = ["got it", "let's", "明白", "好的", "我将", "我们来", "首先", "接下来"]
            return any(t in s0 for t in bad_tokens)

        if _looks_invalid(res.get("semantic", [])) or len(res.get("semantic", [])) < 2:
            # 构造极简严格 JSON 提示（facts），仅附 1-2 帧，减少跑题
            prompt_simple = (
                "只输出严格 JSON，键为 facts（中文短句，1-5 条）。\n"
                "示例: {\"facts\":[\"客厅内两人坐在黑色沙发上。\",\"房间有电视与冰箱。\"]}。\n"
                "不要输出任何解释或额外文本。"
            )
            u2 = _build_user_with_prompt(prompt_simple, attach_frames_override=2)
            try:
                res2 = _call_with_media(True, user_msg=u2)
            except Exception:
                res2 = {"episodic": [], "semantic": [], "equivalence": []}
            # 如果二次得到 facts（被归并为 semantic），采用二次结果
            if len(res2.get("semantic", [])) >= max(2, len(res.get("semantic", []))):
                return res2
        return res
