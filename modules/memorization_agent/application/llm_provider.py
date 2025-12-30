from __future__ import annotations

"""
LLM 语义增强的注入式接口。

设计目标：
- Memorization Agent 不直接依赖具体的 llm_adapter，而是通过 Provider 注入；
- 默认 Provider 可桥接到 modules.memory.application.llm_adapter（LiteLLM），也可以替换为其他实现；
- 在测试中可注入一个 FakeProvider，便于稳定验证。
"""

from typing import List, Dict, Any, Optional, Protocol, Tuple
import base64
import os
import re
import time
import asyncio
import concurrent.futures
import logging

# #region agent log
def _debug_log(location: str, message: str, data: dict, hypothesis_id: str = ""):
    """Write NDJSON debug log to file."""
    import json
    import time as _time
    log_path = "/home/boshenzh/Projects/MOYAN_AGENT_INFRA/.cursor/debug.log"
    entry = {
        "timestamp": int(_time.time() * 1000),
        "location": location,
        "message": message,
        "data": data,
        "hypothesisId": hypothesis_id,
        "sessionId": "debug-session"
    }
    try:
        with open(log_path, "a") as f:
            f.write(json.dumps(entry, ensure_ascii=False) + "\n")
    except Exception:
        pass
# #endregion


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
    - 实际提示词与多���态输入构造可在后续阶段完善（迁移 m3-agent 的 prompts 思想）；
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

    def __init__(self, adapter: Optional[_AdapterProtocol] = None, ctx: Dict[str, Any] | None = None) -> None:
        if adapter is not None:
            self._adapter = adapter
        else:
            try:
                from modules.memory.application.llm_adapter import build_llm_from_config  # type: ignore

                self._adapter = build_llm_from_config("multimodal")
            except Exception:
                self._adapter = None
        self._cache: Dict[Tuple[str, int, int], List[str]] = {}
        # 从配置读取并发数，支持routing_ctx覆盖
        from modules.memorization_agent.application.config import load_memorization_config
        cfg = load_memorization_config()
        llm_cfg = cfg.get("llm_semantic", {}) or {}
        routing_ctx = (ctx or {}).get("routing_ctx", {}) if ctx else {}

        # 优先级：routing_ctx > llm_cfg > 默认值（15）
        # 注意：不能使用or操作符，因为0是有效值
        if "max_concurrent" in routing_ctx:
            concurrent_cfg = routing_ctx["max_concurrent"]
        elif "max_concurrent" in llm_cfg:
            concurrent_cfg = llm_cfg["max_concurrent"]
        else:
            concurrent_cfg = 15

        try:
            self.max_concurrent = int(concurrent_cfg)
        except Exception:
            self.max_concurrent = 15  # 配置解析失败，使用默认值
        self._logger = logging.getLogger(__name__)

    def _cleanup_old_gemini_files(self, max_age_hours: int = 24) -> None:
        """清理24小时前上传的Gemini文件，避免配额耗尽。

        Gemini Files API限制：
        - 每个项目最多20GB存储
        - 文件自动保留7天
        - 定期清理避免配额耗尽
        """
        try:
            from google import genai
            client = genai.Client()
            for f in client.files.list():
                age = time.time() - f.create_time.timestamp()
                if age > max_age_hours * 3600:
                    try:
                        client.files.delete(name=f.name)
                        self._logger.info(f"Deleted old Gemini file: {f.name}")
                    except Exception as e:
                        self._logger.warning(f"Failed to delete file {f.name}: {e}")
        except Exception as e:
            self._logger.warning(f"Failed to cleanup Gemini files: {e}")
            pass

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

    @staticmethod
    def _to_data_url(val: Any) -> Optional[str]:
        """转换图片为data URL（优先使用HTTP URL或Gemini file upload）
        
        性能优化策略：
        1. 检查是否为HTTP URL（直接返回）
        2. 尝试Gemini Files API上传（返回file引用）
        3. Fallback: Base64 data URL（兼容性）
        """
        if not isinstance(val, str) or not val:
            return None

        def _shrink_jpeg_bytes(raw: bytes) -> Optional[str]:
            """Best-effort: decode -> resize -> jpeg encode -> base64, to keep VLM requests small."""
            try:
                import base64 as _b64
                import cv2  # type: ignore
                import numpy as _np  # type: ignore

                max_edge = int(os.getenv("MEMA_LLM_MAX_IMAGE_EDGE", "512"))
                quality = int(os.getenv("MEMA_LLM_JPEG_QUALITY", "65"))
                max_edge = max(64, min(2048, max_edge))
                quality = max(30, min(95, quality))

                arr = _np.frombuffer(raw, dtype=_np.uint8)
                img = cv2.imdecode(arr, cv2.IMREAD_COLOR)
                if img is None:
                    return None
                h, w = img.shape[:2]
                edge = max(h, w)
                if edge > max_edge:
                    scale = max_edge / float(edge)
                    nh = max(1, int(round(h * scale)))
                    nw = max(1, int(round(w * scale)))
                    img = cv2.resize(img, (nw, nh), interpolation=cv2.INTER_AREA)
                ok, buf = cv2.imencode(".jpg", img, [int(cv2.IMWRITE_JPEG_QUALITY), int(quality)])
                if not ok:
                    return None
                b64 = _b64.b64encode(buf.tobytes()).decode("utf-8")
                return f"data:image/jpeg;base64,{b64}"
            except Exception:
                return None
        
        # 策略1: 已经是HTTP URL，直接使用
        if val.startswith("http://") or val.startswith("https://"):
            return val
        
        # 策略2: 已经是data URL，直接返回
        if val.startswith("data:image"):
            return val
        
        # 策略3: 尝试使用Gemini Files API上传（性能最优）
        if os.path.exists(val):
            try:
                # 检查adapter是否支持file upload（google_genai专有）
                adapter_kind = getattr(getattr(M3StyleLLMProvider, '_adapter', None), 'kind', None)
                if adapter_kind == 'google_genai':
                    try:
                        from google import genai
                        client = genai.Client()

                        # 安全加固：清理旧文件，避免配额耗尽
                        self._cleanup_old_gemini_files(max_age_hours=24)

                        # 上传文件并获取引用（异步，Gemini缓存7天）
                        uploaded_file = client.files.upload(file=val)
                        # 返回特殊标记，让下游识别为file引用而非URL
                        return f"gemini-file://{uploaded_file.name}"
                    except Exception as upload_err:
                        # Upload失败，fallback到bytes方式
                        try:
                            print(f"[Perf] Gemini file upload failed: {upload_err}, using from_bytes")
                        except Exception:
                            pass
            except Exception:
                pass
            
            # 策略4: Fallback - 读取字节但避免Base64编码（保留原始bytes）
            # 这需要adapter支持types.Part.from_bytes()
            try:
                with open(val, "rb") as fh:
                    raw = fh.read()
                if raw:
                    # 返回特殊标记，让下游构造Part.from_bytes
                    # 格式: "bytes://<base64_for_transport>"
                    encoded = base64.b64encode(raw).decode("ascii")
                    return f"bytes://{encoded}"
            except Exception:
                pass
        
        # 策略5: Base64 data URL（先尝试压缩，避免请求体过大导致 OpenRouter 400/截断）
        try:
            base64.b64decode(val, validate=True)
            if len(val) > 32:
                raw = base64.b64decode(val)
                shrunk = _shrink_jpeg_bytes(raw)
                if shrunk:
                    return shrunk
                return f"data:image/jpeg;base64,{val}"
        except Exception:
            pass
        
        return None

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
        cache_key = (vg_summary, len(frames), asr_count)
        cached = self._cache.get(cache_key)
        if cached is not None:
            return list(cached)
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
            raw = self._adapter.generate(
                [{"role": "system", "content": prompt}, user],
                response_format={"type": "json_object"},
            )
            facts = self._extract_facts(raw)
            if facts:
                self._cache[cache_key] = facts
                return facts
        except Exception as e:
            # 显式记录 LLM 语义增强失败，但保持降级返回 []
            try:
                self._logger.error(
                    "llm.semantic.error",
                    extra={
                        "event": "llm.semantic.error",
                        "entity": "llm",
                        "verb": "generate",
                        "status": "error",
                        "reason": str(e),
                    },
                    exc_info=True,
                )
                # 也尝试带额外字段的 root 日志（若失败将继续输出纯文本记录）
                import logging as _rootlog
                try:
                    _rootlog.error(
                        "llm.semantic.error",
                        extra={
                            "event": "llm.semantic.error",
                            "entity": "llm",
                            "verb": "generate",
                            "status": "error",
                            "reason": str(e),
                        },
                        exc_info=True,
                    )
                except Exception:
                    pass
            except Exception:
                pass
            # 确保至少有一条根日志（不携带 extra，避免 caplog 捕获失败）
            try:
                import logging as _rootlog
                _rootlog.error("llm.semantic.error")
            except Exception:
                pass
            return []

    def _extract_facts(self, raw: str) -> List[str]:
        if not raw:
            return []
        raw_str = str(raw).strip()
        import json
        # Attempt direct JSON parse
        data_candidates = []
        try:
            data_candidates.append(json.loads(raw_str))
        except Exception:
            pass
        if not data_candidates:
            start = raw_str.find('{')
            end = raw_str.rfind('}')
            if start != -1 and end != -1 and end > start:
                try:
                    data_candidates.append(json.loads(raw_str[start:end+1]))
                except Exception:
                    pass
        facts: List[str] = []
        for data in data_candidates:
            facts = self._facts_from_json(data)
            if facts:
                return facts
        # If we cannot parse JSON, treat content as plain text
        if not raw_str:
            return []
        cleaned_lines: List[str] = []
        for line in raw_str.splitlines():
            line = line.strip().strip('•*-').strip()
            if not line:
                continue
            cleaned_lines.append(line)
        return cleaned_lines[:5]

    def _facts_from_json(self, data: Any) -> List[str]:
        def _norm(xs: Any) -> List[str]:
            return [str(x).strip() for x in xs if str(x).strip()] if isinstance(xs, list) else []

        if isinstance(data, dict):
            if isinstance(data.get('facts'), list):
                facts = _norm(data.get('facts'))
                if facts:
                    return facts
            choices = data.get('choices')
            if isinstance(choices, list):
                for choice in choices:
                    message = choice.get('message') or {}
                    text = message.get('content') or message.get('reasoning_content') or ''
                    facts = self._extract_facts(text)
                    if facts:
                        return facts
            if 'output_text' in data:
                return self._extract_facts(str(data.get('output_text')))
        if isinstance(data, list):
            return _norm(data)
        return []

    def _validate_structured(
        self,
        data: Dict[str, Any],
        allowed_tags: Optional[List[str]] = None,
        *,
        min_conf: float = 0.0,
    ) -> Dict[str, Any]:
        """严格校验与规范化 LLM 返回的结构化结果。

        要求：
        - episodic/semantic: list[str]，长度限制，去空白。
        - equivalence: list[[tag, character]]，其中 tag ∈ {face_\\d+, voice_\\d+}（大小写均可），character 为非空字符串。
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
                        # Drop obviously-useless facts (e.g. numeric-only "123")
                        if s and not s.isdigit():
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
        """返��� (tags, stats)；stats[tag] = count（基于节点 embeddings 长度的粗略出现次数）。"""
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
        # 最早诊断点：确认方法被调用
        try:
            print(f"[LLM semantic] generate_structured() CALLED, adapter={self._adapter is not None}")
        except Exception:
            pass
        if self._adapter is None:
            try:
                print(f"[LLM semantic] adapter is None, returning empty")
            except Exception:
                pass
            return {"episodic": [], "semantic": [], "equivalence": []}
        vg = ctx.get("vg")
        frames = ctx.get("slice", {}).get("frames") or []
        evidences = ctx.get("evidences") or []
        asr_memories = ctx.get("asr_memories") or []

        # --- Build overlay frames with face bbox/ids (best effort) ---
        def _decode_img(img_val: Any) -> Optional[Any]:
            try:
                import base64 as _b64
                import cv2  # type: ignore
                import numpy as _np  # type: ignore
                if isinstance(img_val, str):
                    data = img_val
                    if data.startswith("bytes://"):
                        data = data.replace("bytes://", "")
                    if "base64," in data:
                        data = data.split("base64,", 1)[1]
                    buf = _b64.b64decode(data)
                    arr = _np.frombuffer(buf, dtype=_np.uint8)
                    img = cv2.imdecode(arr, cv2.IMREAD_COLOR)
                    return img
                return None
            except Exception:
                return None

        def _encode_img(img: Any) -> Optional[str]:
            try:
                import base64 as _b64
                import cv2  # type: ignore
                max_edge = int(os.getenv("MEMA_LLM_MAX_IMAGE_EDGE", "512"))
                quality = int(os.getenv("MEMA_LLM_JPEG_QUALITY", "65"))
                max_edge = max(64, min(2048, max_edge))
                quality = max(30, min(95, quality))

                try:
                    h, w = img.shape[:2]
                    edge = max(h, w)
                    if edge > max_edge:
                        scale = max_edge / float(edge)
                        nh = max(1, int(round(h * scale)))
                        nw = max(1, int(round(w * scale)))
                        img = cv2.resize(img, (nw, nh), interpolation=cv2.INTER_AREA)
                except Exception:
                    pass

                ok, buf = cv2.imencode(".jpg", img, [int(cv2.IMWRITE_JPEG_QUALITY), int(quality)])
                if not ok:
                    return None
                return _b64.b64encode(buf.tobytes()).decode("utf-8")
            except Exception:
                return None

        def _overlay_frames(frames_in: List[Any]) -> List[str]:
            try:
                import cv2  # type: ignore
            except Exception:
                return []
            face_by_fid: Dict[int, List[Dict[str, Any]]] = {}
            for ev in evidences:
                if not isinstance(ev, dict):
                    continue
                if str(ev.get("subtype", "")).lower() != "face":
                    continue
                extras = ev.get("extras") or {}
                fid = extras.get("frame_id") or ev.get("frame_id")
                if fid is None:
                    continue
                try:
                    fid_int = int(fid)
                except Exception:
                    continue
                face_by_fid.setdefault(fid_int, []).append(ev)

            out: List[str] = []
            for idx, img_val in enumerate(frames_in):
                img = _decode_img(img_val)
                if img is None:
                    continue
                faces = face_by_fid.get(idx, []) or face_by_fid.get(idx + 1, [])  # small guard
                for f in faces:
                    extras = f.get("extras") or {}
                    bbox_raw = f.get("bbox") or extras.get("bbox")
                    try:
                        if isinstance(bbox_raw, str):
                            import json as _json
                            bbox = _json.loads(bbox_raw)
                        else:
                            bbox = bbox_raw
                        x1, y1, x2, y2 = map(int, bbox)
                    except Exception:
                        continue
                    label = extras.get("cluster_id") or f.get("id") or "face"
                    color = (0, 200, 255)
                    cv2.rectangle(img, (x1, y1), (x2, y2), color, 2)
                    cv2.putText(img, str(label), (x1, max(0, y1 - 5)), cv2.FONT_HERSHEY_SIMPLEX, 0.6, color, 2, cv2.LINE_AA)
                b64 = _encode_img(img)
                if b64:
                    out.append(f"bytes://{b64}")
            return out

        overlay_frames = _overlay_frames(frames) if frames else []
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
        # 读取提示配置档与批处理配置
        profile = str(llm_opts.get("prompt_profile", "strict_json")).lower()
        batch_cfg = (llm_opts.get("batch") or {}) if isinstance(llm_opts.get("batch"), dict) else {}
        # Check if config explicitly sets batch mode (vs using default)
        config_mode_explicit = "mode" in batch_cfg
        batch_mode = str(batch_cfg.get("mode", "multi")).lower()  # single | multi
        images_per_batch = int(batch_cfg.get("images_per_batch", 12))
        batches = int(batch_cfg.get("batches", 10))
        overlap_ratio = float(batch_cfg.get("overlap_ratio", 0.0))
        # Hard safety cap for multimodal request size (especially for OpenRouter VLMs).
        adapter_kind = getattr(self._adapter, "kind", None)
        default_cap = 12
        if str(adapter_kind).lower() in ("openrouter_http", "openrouter"):
            # Free-tier VLMs are strict: keep requests tiny by default.
            # But use higher cap (8) when batch mode is explicitly configured
            default_cap = 8 if config_mode_explicit else 1
            # Only auto-downgrade to single if config doesn't explicitly set mode AND env var not set
            if not config_mode_explicit and os.getenv("MEMA_LLM_BATCH_MODE") is None:
                batch_mode = "single"
        try:
            max_images = int(os.getenv("MEMA_LLM_MAX_IMAGES_PER_REQUEST", str(default_cap)))
        except Exception:
            max_images = default_cap
        max_images = max(0, max_images)
        if images_per_batch > max_images:
            try:
                print(f"[LLM semantic] clamping images_per_batch {images_per_batch} -> {max_images} (adapter_kind={adapter_kind})")
            except Exception:
                pass
            images_per_batch = max_images
        # Allow explicit override of batch mode for debugging.
        try:
            env_mode = os.getenv("MEMA_LLM_BATCH_MODE")
            if env_mode:
                batch_mode = str(env_mode).lower()
        except Exception:
            pass
        min_equiv_conf = 0.0
        try:
            if isinstance(llm_opts.get("equivalence_min_conf"), (int, float)):
                min_equiv_conf = float(llm_opts.get("equivalence_min_conf"))
        except Exception:
            min_equiv_conf = 0.0
        # 从外部提示词模板加载（支持自定义和多语言）
        from modules.memorization_agent.application.prompt_loader import PromptLoader
        prompt_loader = PromptLoader()
        prompt = prompt_loader.load_prompt(profile)
        # 附加 ASR 文本 + 说话人/ID 信息，帮助 VLM 对齐语音-人脸
        def _norm_voice_tag(val: Any) -> Optional[str]:
            if val is None:
                return None
            s = str(val).strip()
            if not s:
                return None
            if s.startswith("voice_"):
                return s
            if s.isdigit():
                return f"voice_{s}"
            return s

        voice_to_faces: Dict[str, List[str]] = {}
        voice_to_char: Dict[str, str] = {}
        voice_tags: set[str] = set()
        try:
            char_map = getattr(vg, "character_mappings", None)
            if isinstance(char_map, dict):
                for char_id, tags in char_map.items():
                    if not isinstance(tags, (list, tuple)):
                        continue
                    faces = [str(t) for t in tags if str(t).startswith("face_")]
                    voices_raw = [t for t in tags if str(t).startswith("voice_") or str(t).isdigit()]
                    voices = [_norm_voice_tag(v) for v in voices_raw]
                    voices = [v for v in voices if v]
                    if not voices:
                        continue
                    faces = sorted(set(faces))
                    for v in voices:
                        voice_tags.add(v)
                        if faces:
                            voice_to_faces.setdefault(v, []).extend(faces)
                        if char_id and v not in voice_to_char:
                            voice_to_char[v] = str(char_id)
        except Exception:
            pass
        counts = ctx.get("voice_face_counts")
        if isinstance(counts, dict):
            for vid, row in counts.items():
                try:
                    vtag = _norm_voice_tag(vid)
                    if not vtag:
                        continue
                    best_face = None
                    best_cnt = -1
                    for fid, cnt in (row or {}).items():
                        c = int(cnt)
                        if c > best_cnt:
                            best_cnt = c
                            best_face = int(fid)
                    if best_face is None or best_cnt <= 0:
                        continue
                    face_tag = f"face_{int(best_face)}"
                    voice_tags.add(vtag)
                    voice_to_faces.setdefault(vtag, [])
                    if face_tag not in voice_to_faces[vtag]:
                        voice_to_faces[vtag].append(face_tag)
                except Exception:
                    continue
        for vtag, faces in list(voice_to_faces.items()):
            voice_to_faces[vtag] = sorted(set(faces))

        try:
            from modules.memorization_agent.application.services.speaker_tracks import infer_speaker_track_id
        except Exception:
            infer_speaker_track_id = None  # type: ignore

        if asr_memories:
            for a in asr_memories:
                try:
                    spk = infer_speaker_track_id(a) if infer_speaker_track_id is not None else (
                        a.get("speaker") or a.get("speaker_id") or a.get("voice_id")
                    )
                    vtag = _norm_voice_tag(spk)
                    if vtag:
                        voice_tags.add(vtag)
                except Exception:
                    continue

        def _voice_sort_key(tag: str) -> Tuple[int, int | str]:
            m = re.match(r"voice_(\d+)", tag)
            if m:
                return (0, int(m.group(1)))
            return (1, tag)

        alias_map: Dict[str, str] = {}
        sorted_voice_tags = sorted(voice_tags, key=_voice_sort_key)
        for idx, tag in enumerate(sorted_voice_tags, start=1):
            alias_map[tag] = f"person{idx}"

        speaker_map_lines: List[str] = []
        for tag in sorted_voice_tags:
            alias = alias_map[tag]
            details: List[str] = []
            faces = voice_to_faces.get(tag)
            if faces:
                details.append(", ".join(faces))
            char_id = voice_to_char.get(tag)
            if char_id:
                details.append(f"character={char_id}")
            if details:
                speaker_map_lines.append(f"{alias} = {tag} ({'; '.join(details)})")
            else:
                speaker_map_lines.append(f"{alias} = {tag}")
        if speaker_map_lines:
            ctx["speaker_face_map"] = list(speaker_map_lines)
            prompt = prompt + "\n\n[Speaker Map]\n" + "\n".join(speaker_map_lines[:12])

        def _fmt_ts(sec: Optional[float]) -> str:
            if sec is None:
                return "??:??"
            try:
                s = int(round(float(sec)))
            except Exception:
                return "??:??"
            if s < 0:
                s = 0
            return f"{s // 60:02d}:{s % 60:02d}"

        def _fmt_range(start: Optional[float], end: Optional[float]) -> str:
            if start is None and end is None:
                return "??:??-??:??"
            if start is None:
                start = end
            if end is None:
                end = start
            return f"{_fmt_ts(start)}-{_fmt_ts(end)}"

        if asr_memories:
            lines = []
            for a in asr_memories:
                try:
                    spk = infer_speaker_track_id(a) if infer_speaker_track_id is not None else (
                        a.get("speaker") or a.get("speaker_id") or a.get("voice_id")
                    )
                    vtag = _norm_voice_tag(spk)
                    alias = alias_map.get(vtag) if vtag else None
                    alias = alias or (vtag if vtag else "person_unknown")
                    txt = a.get("text")
                    if not txt:
                        continue
                    start = a.get("start")
                    end = a.get("end")
                    if start is None:
                        start = a.get("timestamp")
                    if end is None:
                        end = start
                    lines.append(f"[{alias}][{_fmt_range(start, end)}]: {txt}")
                except Exception:
                    continue
            if lines:
                prompt = prompt + "\n\n[ASR transcripts]\n" + "\n".join(lines[:12])
        # 组装用户内容为 content parts：
        # - 首个文本分片：明确指令（原 system 提示词）
        # - 第二个文本分片：上下文（帧数/样本/标签等）
        # - 后续分片：图片 image_url（data URL）
        def _build_user_with_prompt(prompt_text: str, attach_frames_override: Optional[int] = None, *, frames_override: Optional[List[Any]] = None) -> Dict[str, Any]:
            parts: List[Dict[str, Any]] = []
            parts.append({"type": "text", "text": prompt_text})
            # Context reduction: 若附带图片，则尽量减少元信息，避免模型被帧数/ID牵着走
            ctx_text_segs: List[str] = []
            try:
                import os as _os
                _attach = attach_frames_override
                if _attach is None:
                    _attach = int(llm_opts.get("attach_frames")) if isinstance(llm_opts.get("attach_frames"), int) else int(_os.getenv("MEMA_ATTACH_FRAMES", "2"))
            except Exception:
                _attach = 2

            attach_n = max(0, int(_attach or 0))
            # Keep request size bounded. When frames_override is provided (batch mode), attach_n equals len(frames_override).
            if max_images >= 0 and attach_n > max_images:
                attach_n = max_images

            if attach_n <= 0:
                # 无图时提供最小但必要的上下文
                ctx_text_segs.append(f"vg_summary: {vg_summary}")
                if include_allowed_tags:
                    ctx_text_segs.append(f"allowed_tags={allowed_tags_opt or []}; tag_stats={tag_stats}")
                if include_samples:
                    ctx_text_segs.append(f"episodic_samples={epi_out}; semantic_samples={sem_out}")
                if include_tag_summaries:
                    ctx_text_segs.append(f"tag_summaries={tag_summaries}")
            else:
                # 有图时：不再注入 frames=数量 / vg_summary / tag_summaries，避免输出元信息
                if include_allowed_tags:
                    ctx_text_segs.append(f"allowed_tags={allowed_tags_opt or []}")
            if ctx_text_segs:
                parts.append({"type": "text", "text": "; ".join(ctx_text_segs)})

            # 附件图片：优先使用帧（便于时间映射）；不足再补缩略图 URL
            try:
                added = 0
                attach_indices: List[int] = []
                # 若提供 frames_override，则直接使用该帧列表，避免读取/修改共享 ctx
                if isinstance(frames_override, list) and len(frames_override) > 0:
                    for img_val in frames_override[:attach_n]:
                        url = self._to_data_url(img_val) or None
                        if not url:
                            continue
                        if url.startswith("gemini-file://"):
                            from google import genai
                            client = genai.Client()
                            file_ref = client.files.get(name=url.replace("gemini-file://", ""))
                            parts.append(file_ref)
                            added += 1
                        elif url.startswith("bytes://"):
                            b64_data = url.replace("bytes://", "")
                            if str(adapter_kind).lower() == "google_genai":
                                try:
                                    raw_bytes = base64.b64decode(b64_data)
                                    from google.genai import types

                                    parts.append(types.Part.from_bytes(data=raw_bytes, mime_type="image/jpeg"))
                                    added += 1
                                except Exception:
                                    parts.append({"type": "image_url", "image_url": {"url": f"data:image/jpeg;base64,{b64_data}"}})
                                    added += 1
                            else:
                                # OpenAI-compatible endpoints (OpenRouter/SGLang/...) expect image_url parts.
                                parts.append({"type": "image_url", "image_url": {"url": f"data:image/jpeg;base64,{b64_data}"}})
                                added += 1
                        else:
                            parts.append({"type": "image_url", "image_url": {"url": url}})
                            added += 1
                elif attach_n > 0 and isinstance(frames, list) and len(frames) > 0:
                    # 均匀采样 attach_n 张帧，覆盖段内/全局时间上下文
                    n = len(frames)
                    step = n / float(attach_n)
                    attach_indices = [min(n - 1, int(i * step + step / 2.0)) for i in range(attach_n)]
                    for idx in attach_indices:
                        img_val = frames[idx]
                        url = self._to_data_url(img_val) or None
                        if url:
                            # 支持多种图片格式
                            if url.startswith("gemini-file://"):
                                # Gemini Files API引用（性能最优）
                                file_name = url.replace("gemini-file://", "")
                                try:
                                    from google import genai
                                    client = genai.Client()
                                    file_ref = client.files.get(name=file_name)
                                    parts.append(file_ref)  # 直接添加file对象
                                    added += 1
                                except Exception as e:
                                    try:
                                        print(f"[Perf] Failed to get Gemini file: {e}")
                                    except Exception:
                                        pass
                            elif url.startswith("bytes://"):
                                # 原始字节（避免Base64膨胀）
                                b64_data = url.replace("bytes://", "")
                                if str(adapter_kind).lower() == "google_genai":
                                    try:
                                        raw_bytes = base64.b64decode(b64_data)
                                        # 使用types.Part.from_bytes（需要google.genai）
                                        from google.genai import types

                                        parts.append(types.Part.from_bytes(data=raw_bytes, mime_type="image/jpeg"))
                                        added += 1
                                    except Exception as e:
                                        # Fallback: 使用传统data URL
                                        try:
                                            print(f"[Perf] from_bytes failed: {e}, using data URL")
                                        except Exception:
                                            pass
                                        parts.append({"type": "image_url", "image_url": {"url": f"data:image/jpeg;base64,{b64_data}"}})
                                        added += 1
                                else:
                                    parts.append({"type": "image_url", "image_url": {"url": f"data:image/jpeg;base64,{b64_data}"}})
                                    added += 1
                            else:
                                # 传统HTTP URL或data URL
                                parts.append({"type": "image_url", "image_url": {"url": url}})
                                added += 1
                # 保存附图索引供时间映射使用（仅在非并发单一路径下写 ctx）
                if frames_override is None:
                    try:
                        ctx["semantic_attach_indices"] = attach_indices
                    except Exception:
                        pass
                if added < attach_n:
                    thumbs: List[str] = []
                    try:
                        seg_thumbs = (ctx.get("segment_thumbnails") or {})
                        for _, urls in (seg_thumbs.items() if isinstance(seg_thumbs, dict) else []):
                            for u in (urls or []):
                                if isinstance(u, str) and u.startswith("http"):
                                    thumbs.append(u)
                    except Exception:
                        thumbs = []
                    for u in thumbs[: (attach_n - added)]:
                        parts.append({"type": "image_url", "image_url": {"url": u}})
                        added += 1
            except Exception:
                pass
            return {"role": "user", "content": parts}

        def _build_mapping_text(idx_list: List[int]) -> str:
            fps = float((ctx.get("slice") or {}).get("sample_fps") or 0.0)
            segs = getattr(ctx.get("vg"), "segments", None)
            # 映射以 img1..imgN 顺序输出
            parts = []
            for k, fid in enumerate(idx_list, start=1):
                ts = (fid / fps) if fps > 0 else None
                # 计算 clip_id（优先用 ctx.slice.segments）
                clip_id = None
                for s in ((ctx.get("slice") or {}).get("segments") or []):
                    try:
                        fs = int(s.get("frame_start", -1)); fe = int(s.get("frame_end", -1))
                        if fs >= 0 and fe >= 0 and fs <= fid <= fe:
                            clip_id = int(s.get("index", 0)); break
                    except Exception:
                        continue
                parts.append(f"img{k}=(fid={fid}, ts={ts if ts is not None else 'null'}s, clip={clip_id if clip_id is not None else 'null'})")
            return "; ".join(parts)

        def _parse_time_anchors(timeline_events: List[Dict[str, Any]], idx_list: List[int]) -> List[Dict[str, Any]]:
            """从LLM返回的timeline事件中解析时间锚点信息

            Args:
                timeline_events: LLM返回的semantic_timeline列表
                idx_list: 本批次对应的帧索引列表

            Returns:
                增强时间锚点信息的事件列表
            """
            fps = float((ctx.get("slice") or {}).get("sample_fps") or 0.0)

            for event in timeline_events:
                if not isinstance(event, dict):
                    continue

                images = event.get("images", [])
                if not isinstance(images, list):
                    continue

                # 计算时间锚点：基于images引用的帧索引
                anchor_times = []
                anchor_frame_ids = []

                for img_ref in images:
                    if not isinstance(img_ref, str):
                        continue

                    # 解析img1, img2等引用
                    try:
                        if img_ref.startswith("img") and img_ref[3:].isdigit():
                            img_idx = int(img_ref[3:]) - 1  # 转换为0-based索引
                            if 0 <= img_idx < len(idx_list):
                                frame_id = idx_list[img_idx]
                                anchor_frame_ids.append(frame_id)

                                # 计算时间戳
                                if fps > 0:
                                    timestamp = frame_id / fps
                                    anchor_times.append(timestamp)
                    except (ValueError, IndexError):
                        continue

                # 添加时间锚点信息到事件中
                if anchor_times:
                    event["anchor_times"] = anchor_times
                    event["anchor_frame_ids"] = anchor_frame_ids
                    # 使用第一个锚点作为主时间锚点
                    event["primary_time"] = min(anchor_times)
                    event["primary_frame_id"] = anchor_frame_ids[anchor_times.index(min(anchor_times))]

            return timeline_events

        # 增强的解析函数，支持多种响应格式
        def _enhanced_parse_llm_response(raw_text: str) -> Dict[str, Any]:
            """增强的LLM响应解析，支持多种格式和错误处理"""
            # 1. 先尝试JSON解析（带多种格式支持）
            import re as _re, json as _json
            try:
                # 移除可能的markdown代码块
                if "```json" in raw_text and "```" in raw_text:
                    match = _re.search(r"```(?:json)?\s*?\n?([\s\S]*?)\n?```", raw_text)
                    if match:
                        raw_text = match.group(1).strip()

                # 提取JSON对象
                if '{' in raw_text and '}' in raw_text:
                    match = _re.search(r"\{[\s\S]*\}", raw_text)
                    if match:
                        parsed = _json.loads(match.group(0))
                        return parsed

                # 尝试直接解析
                return _json.loads(raw_text)
            except Exception:
                pass

            # 2. 尝试OpenAI兼容格式解析
            try:
                import json as _json
                # 假设是OpenAI格式
                if not raw_text.strip():
                    return {}
                data = _json.loads(raw_text)
                if isinstance(data, dict):
                    return data
            except Exception:
                pass

            # 3. 如果都失败，返回空字典
            return {}

        # 解析器：增强版，支持 fenced JSON / 原文 JSON / Markdown 表 / 标签行
        def _enhanced_parse_llm_response(text: str) -> Dict[str, Any] | None:
            if not isinstance(text, str) or not text.strip():
                return None
            s = str(text).strip()
            import re as _re, json as _json
            
            try:
                # 策略1: 处理Markdown fenced code block (```json\n{...}\n```)
                # Gemini经常用这种格式包裹JSON
                if "```" in s:
                    # 提取```json 或 ``` 包裹的内容
                    fenced_match = _re.search(r"```(?:json)?\s*\n?([\s\S]*?)\n?```", s)
                    if fenced_match:
                        inner = fenced_match.group(1).strip()
                        try:
                            return _json.loads(inner)
                        except Exception:
                            # 如果fenced内容不是有效JSON，尝试从中提取JSON对象
                            json_match = _re.search(r"\{[\s\S]*\}", inner)
                            if json_match:
                                try:
                                    return _json.loads(json_match.group(0))
                                except Exception:
                                    pass
                
                # 策略2: 处理特殊包裹标记 (<|begin_of_box|>...<|end_of_box|>)
                if "<|begin_of_box|>" in s and "<|end_of_box|>" in s:
                    boxed = s.split("<|begin_of_box|>", 1)[-1].split("<|end_of_box|>", 1)[0].strip()
                    try:
                        return _json.loads(boxed)
                    except Exception:
                        pass
                
                # 策略3: 直接尝试解析整个文本为JSON
                try:
                    return _json.loads(s)
                except Exception:
                    pass
                
                # 策略4: 正则提取第一个完整的JSON对象 {...}
                json_match = _re.search(r"\{[\s\S]*\}", s)
                if json_match:
                    try:
                        return _json.loads(json_match.group(0))
                    except Exception:
                        pass
                # Markdown 表格解析为 timeline
                lines = [ln.strip() for ln in s.splitlines() if ln.strip()]
                if any(l.startswith("|") and l.endswith("|") for l in lines):
                    # 取第一条表头
                    hdr_idx = next((i for i,l in enumerate(lines) if l.startswith("|") and l.endswith("|")), -1)
                    if hdr_idx >= 0 and hdr_idx + 2 < len(lines):
                        header = [c.strip().lower() for c in lines[hdr_idx].strip("|").split("|")]
                        body = []
                        for l in lines[hdr_idx+2:]:
                            if not (l.startswith("|") and l.endswith("|")):
                                break
                            cells = [c.strip() for c in l.strip("|").split("|")]
                            row = {header[i] if i < len(header) else f"col{i}": cells[i] for i in range(min(len(header), len(cells)))}
                            body.append(row)
                        tl = []
                        for r in body:
                            txt = r.get("text") or r.get("事件") or r.get("描述")
                            if not txt:
                                continue
                            item: Dict[str, Any] = {"text": str(txt)}
                            imgs = r.get("images") or r.get("imgs")
                            if imgs:
                                item["images"] = [t.strip() for t in str(imgs).split(",") if t.strip()]
                            # 时间字段
                            ts_start = r.get("ts_start") or r.get("start")
                            ts_end = r.get("ts_end") or r.get("end")
                            ts_point = r.get("timestamp") or r.get("ts")
                            try:
                                if ts_start is not None and ts_end is not None:
                                    item["start"] = float(str(ts_start).replace("s",""))
                                    item["end"] = float(str(ts_end).replace("s",""))
                                elif ts_point is not None:
                                    item["timestamp"] = float(str(ts_point).replace("s",""))
                            except Exception:
                                pass
                            tl.append(item)
                        if tl:
                            return {"semantic_timeline": tl}
                # 标签行解析：EVENT | key=val | key=val
                evs = []
                for l in lines:
                    if (l.startswith("EVENT") or l.startswith("E:")) and ("text=" in l or "t=" in l or "images=" in l):
                        parts = [p.strip() for p in l.split("|")]
                        kv = {}
                        for p in parts[1:]:
                            if "=" in p:
                                k,v = p.split("=",1)
                                kv[k.strip().lower()] = v.strip()
                        if kv.get("text"):
                            item: Dict[str, Any] = {"text": kv["text"]}
                            if "images" in kv:
                                item["images"] = [t.strip() for t in kv["images"].split(",") if t.strip()]
                            if "t" in kv:
                                t = kv["t"].lower()
                                if "-" in t:
                                    a,b = t.split("-",1)
                                    try:
                                        item["start"] = float(a); item["end"] = float(b)
                                    except Exception:
                                        pass
                                else:
                                    try:
                                        item["timestamp"] = float(t)
                                    except Exception:
                                        pass
                            evs.append(item)
                if evs:
                    return {"semantic_timeline": evs}
            except Exception:
                return None
            return None

        # 批处理路径
        import math as _math
        total = len(frames)
        # 关键诊断：记录批处理决策依据
        try:
            print(f"[LLM semantic] Batch decision: mode={batch_mode}, total_frames={total}, images_per_batch={images_per_batch}")
            print(f"[LLM semantic] Will use {'BATCH' if (batch_mode == 'multi' and total > images_per_batch) else 'SINGLE'} path")
        except Exception:
            pass
        if batch_mode == "multi" and total > images_per_batch:
            win_count = max(1, int(batches))
            win_size = max(1, int(_math.ceil(total / float(win_count))))
            results: List[Dict[str, Any]] = []
            attach_indices_batches: List[List[int]] = []

            # 第1步：预构建所有batch参数（主线程、安全）
            for bi in range(win_count):
                start = bi * win_size
                end = min(total, (bi + 1) * win_size)
                if start >= end:
                    continue
                # 均匀采样本窗内的若干帧
                n = end - start
                k = max(1, min(images_per_batch, n))
                step = n / float(k)
                idx_list = [start + min(n - 1, int(i * step + step / 2.0)) for i in range(k)]
                attach_indices_batches.append(idx_list)

            # 第2步：并发执行所有批次（使用ThreadPoolExecutor，最大15并发）
            results_dict: Dict[int, Dict[str, Any]] = {}

            def _process_single_batch(bi: int, idx_list: List[int]) -> Dict[str, Any]:
                """单批次处理函数（无状态、纯函数，避免对ctx的并发访问）"""
                # #region agent log
                import time as _time_module  # use alias to avoid shadowing by later 'import time'
                _debug_log(f"llm_provider.py:{bi}", f"batch_{bi}_START", {"batch_index": bi, "frame_count": len(idx_list)}, "A")
                batch_start_time = _time_module.time()
                # #endregion
                # 构造 per-batch 用户消息（使用 frames_override，避免对 ctx 并发写）
                user_mapping = _build_mapping_text(idx_list)
                frames_subset = []
                for i in idx_list:
                    if overlay_frames and i < len(overlay_frames):
                        frames_subset.append(overlay_frames[i])
                    else:
                        frames_subset.append(frames[i])
                u = _build_user_with_prompt(prompt, attach_frames_override=len(idx_list), frames_override=frames_subset)
                # 注入映射文本到消息
                u2 = {"role": "user", "content": list(u.get("content") or []) + [{"type": "text", "text": f"images_map: {user_mapping}"}]}

                # 重试机制配置
                max_retries = 3
                batch_success = False
                data = {}
                attempt = 0

                while attempt < max_retries:
                    # 错误计数和观测性变量
                    batch_parse_fails = 0
                    is_503_error = False

                    try:
                        # #region agent log
                        _debug_log(f"llm_provider.py:{bi}", f"batch_{bi}_LLM_CALL_START", {"batch_index": bi, "attempt": attempt + 1}, "A")
                        llm_call_start = _time_module.time()
                        # #endregion
                        # 第一阶段：无response_format调用（兼容性更好）
                        raw = self._adapter.generate([u2], response_format=None)
                        # #region agent log
                        llm_call_elapsed = _time_module.time() - llm_call_start
                        _debug_log(f"llm_provider.py:{bi}", f"batch_{bi}_LLM_CALL_END", {"batch_index": bi, "attempt": attempt + 1, "elapsed_sec": round(llm_call_elapsed, 2), "raw_len": len(raw) if raw else 0}, "A")
                        # #endregion
                        data = _enhanced_parse_llm_response(raw) if isinstance(raw, str) else None

                        # 记录第一阶段结果
                        phase1_success = isinstance(data, dict) and data.get("semantic_timeline")

                        # 如果第一阶段失败，第二阶段：使用JSON格式约束
                        if not phase1_success:
                            try:
                                raw2 = self._adapter.generate([u2], response_format={"type": "json_object"})
                                data = _enhanced_parse_llm_response(raw2) if isinstance(raw2, str) else None
                                batch_parse_fails += 1  # 记录第二阶段调用
                            except Exception as e2:
                                # 记录第二阶段调用失败
                                batch_parse_fails += 1
                                # 检查是否是503错误
                                if "503" in str(e2) or "UNAVAILABLE" in str(e2):
                                    is_503_error = True
                                try:
                                    print(f"[LLM semantic] batch {bi} phase2 error: {e2}")
                                except Exception:
                                    pass

                        # 最终数据校验
                        if not isinstance(data, dict):
                            data = {}
                            batch_parse_fails += 1
                        elif not data.get("semantic_timeline"):
                            batch_parse_fails += 1
                        else:
                            batch_success = True

                        # 成功则退出重试循环
                        if batch_success:
                            break

                    except Exception as batch_error:
                        batch_parse_fails += 1
                        data = {}
                        # 检查是否是503错误
                        if "503" in str(batch_error) or "UNAVAILABLE" in str(batch_error):
                            is_503_error = True
                        # #region agent log
                        _debug_log(f"llm_provider.py:{bi}", f"batch_{bi}_ERROR", {"batch_index": bi, "attempt": attempt + 1, "error": str(batch_error)[:200], "is_503": is_503_error}, "B")
                        # #endregion
                        try:
                            print(f"[LLM semantic] batch {bi} attempt {attempt + 1}/{max_retries} error: {batch_error}")
                        except Exception:
                            pass

                    # 如果不是最后一次尝试，等待后重试
                    if attempt < max_retries - 1:
                        try:
                            import time
                            # 对于503错误使用指数退避
                            if is_503_error:
                                delay = min(2 ** attempt, 10)  # 2^attempt秒，最大10秒
                            else:
                                delay = 1.0  # 其他错误快速重试
                            # #region agent log
                            _debug_log(f"llm_provider.py:{bi}", f"batch_{bi}_RETRY_WAIT", {"batch_index": bi, "attempt": attempt + 1, "delay_sec": delay}, "B")
                            # #endregion
                            time.sleep(delay)
                        except Exception:
                            pass

                    attempt += 1

                # 保存批次的详细结果（包含观测性数据）
                timeline_events = data.get("semantic_timeline") or data.get("events") or []
                raw_equivalence = data.get("equivalence") or []
                normalized_equivalence: List[List[str]] = []
                try:
                    normalized_equivalence = self._validate_structured(
                        {"equivalence": raw_equivalence},
                        allowed_tags=allowed_tags_opt,
                        min_conf=min_equiv_conf,
                    ).get("equivalence", [])
                except Exception:
                    normalized_equivalence = []
                result_entry = {
                    "batch_index": bi,
                    "batch_size": len(idx_list),
                    "semantic_timeline": timeline_events,
                    "equivalence": normalized_equivalence,
                    "equivalence_raw": raw_equivalence,
                    "raw": data,
                    "success": batch_success,
                    "parse_attempts": 1 if batch_success else (2 if batch_parse_fails > 0 else 0),
                    "error_count": batch_parse_fails,
                    "retries_used": attempt + 1 if batch_success else max_retries,  # 记录重试次数
                }

                # 调试输出：记录每批次的解析结果
                try:
                    retries_info = f", retries={attempt + 1}" if attempt > 0 else ""
                    print(f"[LLM semantic] batch {bi}/{win_count}: parsed {len(timeline_events)} events, success={batch_success}, errors={batch_parse_fails}{retries_info}")
                    if timeline_events and len(timeline_events) <= 3:
                        # 输出前几个事件样本
                        for idx, evt in enumerate(timeline_events[:3]):
                            evt_text = evt.get("text", "") if isinstance(evt, dict) else str(evt)
                            print(f"  - event{idx}: {evt_text[:60]}")
                except Exception:
                    pass

                # #region agent log
                total_elapsed = _time_module.time() - batch_start_time
                _debug_log(f"llm_provider.py:{bi}", f"batch_{bi}_COMPLETE", {"batch_index": bi, "success": batch_success, "events": len(timeline_events), "total_elapsed_sec": round(total_elapsed, 2)}, "A")
                # #endregion
                return result_entry

            # 使用线程池执行并发任务
            # #region agent log
            _debug_log("llm_provider.py:threadpool", "THREADPOOL_START", {"total_batches": len(attach_indices_batches), "max_workers": self.max_concurrent}, "D")
            pool_start_time = time.time()
            # #endregion
            with concurrent.futures.ThreadPoolExecutor(max_workers=self.max_concurrent) as pool:
                # 提交所有任务
                futures = {pool.submit(_process_single_batch, bi, idx_list): bi
                          for bi, idx_list in enumerate(attach_indices_batches)}
                # #region agent log
                _debug_log("llm_provider.py:threadpool", "ALL_FUTURES_SUBMITTED", {"future_count": len(futures)}, "D")
                # #endregion

                # 收集结果
                collected_count = 0
                for future in concurrent.futures.as_completed(futures):
                    bi = futures[future]
                    collected_count += 1
                    # #region agent log
                    _debug_log("llm_provider.py:threadpool", f"FUTURE_COLLECTED_{bi}", {"batch_index": bi, "collected_so_far": collected_count, "remaining": len(futures) - collected_count}, "D")
                    # #endregion
                    try:
                        result = future.result()
                        results_dict[bi] = result
                    except Exception as e:
                        # 处理任务执行异常
                        # #region agent log
                        _debug_log("llm_provider.py:threadpool", f"FUTURE_ERROR_{bi}", {"batch_index": bi, "error": str(e)[:300]}, "C")
                        # #endregion
                        results_dict[bi] = {
                            "batch_index": bi,
                            "batch_size": 0,
                            "semantic_timeline": [],
                            "equivalence": [],
                            "equivalence_raw": [],
                            "raw": {},
                            "success": False,
                            "parse_attempts": 0,
                            "error_count": 1
                        }
                        try:
                            print(f"[LLM semantic] batch {bi} future error: {e}")
                        except Exception:
                            pass
            # #region agent log
            pool_elapsed = time.time() - pool_start_time
            _debug_log("llm_provider.py:threadpool", "THREADPOOL_COMPLETE", {"total_collected": collected_count, "elapsed_sec": round(pool_elapsed, 2)}, "D")
            # #endregion

            # 第3步：按batch_index排序重组结果（主线程，确保顺序稳定）
            results = [results_dict[i] for i in sorted(results_dict)]
            # 保存调试信息和统计数据
            dbg = ctx.get("semantic_llm_debug") or {}
            if isinstance(dbg, dict):
                # 计算统计数据
                successful_batches = sum(1 for r in results if r.get("success", False))
                total_parse_attempts = sum(r.get("parse_attempts", 0) for r in results)
                total_errors = sum(r.get("error_count", 0) for r in results)
                total_events = sum(len(r.get("semantic_timeline", [])) for r in results)
                total_equivalences = sum(len(r.get("equivalence", [])) for r in results)

                dbg.update({
                    "mode_detail": "batched_multi",
                    "raw_batches": results,
                    # 统计数据
                    "batch_stats": {
                        "total_batches": len(results),
                        "successful_batches": successful_batches,
                        "success_rate": successful_batches / len(results) if results else 0.0,
                        "total_parse_attempts": total_parse_attempts,
                        "total_errors": total_errors,
                        "total_events_generated": total_events,
                        "total_equivalences_generated": total_equivalences,
                        "avg_events_per_batch": total_events / len(results) if results else 0.0,
                        "avg_equivalences_per_batch": total_equivalences / len(results) if results else 0.0
                    },
                    # 配置信息
                    "batch_config": {
                        "mode": batch_mode,
                        "images_per_batch": images_per_batch,
                        "batches": batches,
                        "total_frames": total,
                        "overlap_ratio": overlap_ratio
                    }
                })
                ctx["semantic_llm_debug"] = dbg
            # 保存 attach 索引供下游映射
            ctx["semantic_attach_indices_batches"] = attach_indices_batches
            # 汇总输出（统一结构）
            eq_sum: List[Any] = []
            events_sum: List[Any] = []
            for ri, r in enumerate(results):
                eq_sum.extend(r.get("equivalence") or [])

                # 聚合时间线事件（时间锚点在 step_semantic_enhance 中统一恢复）
                batch_events = r.get("semantic_timeline") or r.get("events") or []
                events_sum.extend(batch_events)
            return {"episodic": [], "semantic": [], "equivalence": eq_sum, "semantic_timeline": events_sum}

        # 单次路径（原有）
        try:
            print(f"[LLM semantic] Using SINGLE path (non-batch mode)")
        except Exception:
            pass
        # 单批：优先使用已标注帧，避免再解码
        frames_override = overlay_frames if overlay_frames else None
        # Single path should respect `llm_semantic.attach_frames` (or env default) rather than
        # reusing `images_per_batch` (which is batch-mode specific).
        user = _build_user_with_prompt(prompt, frames_override=frames_override)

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
                facts_list = list(data.get("facts") or []) if isinstance(data.get("facts"), list) else []
                if sem is None and facts_list:
                    sem = facts_list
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
                if isinstance(sem, list) and not sem and facts_list:
                    sem = facts_list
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
            data = _enhanced_parse_llm_response(raw) if isinstance(raw, str) else None
            if not isinstance(data, dict):
                raw2 = self._adapter.generate([u], response_format={"type": "json_object"})
                last_raw = raw2 if isinstance(raw2, str) else last_raw
                data = _enhanced_parse_llm_response(raw2) if isinstance(raw2, str) else None

                # DEBUG DUMP
                try:
                    import json
                    import time
                    import os
                    debug_dir = "/home/boshenzh/.gemini/antigravity/brain/19b346b3-6b9e-46f8-a654-15a92a329021/vlm_viz"
                    os.makedirs(debug_dir, exist_ok=True)
                    dump_path = f"{debug_dir}/interaction_single_{int(time.time())}.json"
                    debug_data = {
                        "prompt": u.get("content"),
                        "response": data,
                        "raw_response": raw2 if isinstance(raw2, str) else str(raw2)
                    }
                    with open(dump_path, "w") as f:
                        json.dump(debug_data, f, indent=2)
                    print(f"[VLM Viz] Dumped interaction to {dump_path}")
                except Exception as e:
                    print(f"[VLM Viz] Failed to dump interaction: {e}")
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
                validated = self._validate_structured(coerced, allowed_tags=allowed_tags_opt, min_conf=min_conf)
                try:
                    # 附带原始解析结果，便于下游提取 semantic_timeline/events
                    if isinstance(validated, dict):
                        validated["_raw"] = data
                except Exception:
                    pass
                return validated
            # 若两次解析均失败，但最后一次原始文本非空，视作 caption 进行兜底
            if isinstance(last_raw, str) and last_raw.strip():
                coerced = _coerce_structured({"caption": last_raw.strip()})
                min_conf = 0.0
                try:
                    if isinstance(llm_opts.get("equivalence_min_conf"), (int, float)):
                        min_conf = float(llm_opts.get("equivalence_min_conf"))
                except Exception:
                    min_conf = 0.0
                validated = self._validate_structured(coerced, allowed_tags=allowed_tags_opt, min_conf=min_conf)
                try:
                    if isinstance(validated, dict):
                        validated["_raw"] = {"facts": [last_raw.strip()]}
                except Exception:
                    pass
                return validated
            return {"episodic": [], "semantic": [], "equivalence": []}

        # 首次尝试携带媒体；若失败或结果过少/无效，进行二次极简提示回退
        try:
            res = _call_with_media(True)
            try:
                print(f"[LLM semantic] Single path result: episodic={len(res.get('episodic',[]))}, semantic={len(res.get('semantic',[]))}, equivalence={len(res.get('equivalence',[]))}")
            except Exception:
                pass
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

        def _contains_metadata(sem: List[str]) -> bool:
            if not sem:
                return True
            meta_tokens = ("frame", "frames", "asr", "语音段", "人脸", "face_", "voice_", "id2", "段", "索引")
            def _meta_score(s: str) -> int:
                sl = s.lower()
                score = 0
                for tok in meta_tokens:
                    if tok in sl:
                        score += 1
                return score
            total = len(sem)
            meta = sum(1 for s in sem if _meta_score(s) >= 1)
            return meta >= max(1, total - 1)

        if _looks_invalid(res.get("semantic", [])) or len(res.get("semantic", [])) < 2 or _contains_metadata(res.get("semantic", [])):
            # 构造极简严格 JSON 提示（facts），仅附 1-2 帧，减少跑题
            prompt_simple = (
                "只输出严格 JSON，键为 facts（中文短句，1-5 条）。描述画面中的场景、人物、动作或物体组合，禁止提及帧数、ASR 数量或 ID 列表。\n"
                "示例: {\"facts\":[\"客厅内两人坐在黑色沙发上交谈。\",\"桌面上放着打开的笔记本电脑。\"]}。\n"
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
