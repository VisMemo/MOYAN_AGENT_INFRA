from __future__ import annotations

from typing import List, Any, Dict
import requests
import hashlib

from modules.memory.contracts.memory_models import MemoryEntry
from modules.memory.application.metrics import inc, observe_payload_items, observe_vector_size
from modules.memory.application.embedding_adapter import (
    build_embedding_from_settings,
    build_image_embedding_from_settings,
    build_audio_embedding_from_settings,
)


class QdrantStore:
    """Minimal REST-based Qdrant facade（文本集合 MVP）。

    预期 settings：
    {
      "host": "127.0.0.1", "port": 6333, "api_key": "...",
      "collections": {"text": "memory_text", "image": "memory_image", "audio": "memory_audio"}
    }
    """

    def __init__(self, settings: Dict[str, Any] | None = None) -> None:
        self.settings = settings or {}
        host = self.settings.get("host", "127.0.0.1")
        port = int(self.settings.get("port", 6333))
        self.base = f"http://{host}:{port}"
        self.api_key = self.settings.get("api_key")
        self.collections = self.settings.get(
            "collections", {"text": "memory_text", "image": "memory_image", "audio": "memory_audio"}
        )
        self.session = requests.Session()
        if self.api_key:
            self.session.headers.update({"api-key": self.api_key})
        # Build embedding functions (text + multi-modal slots)
        emb_cfg = self.settings.get("embedding", {}) or {}
        # text
        self.embed_text = build_embedding_from_settings(emb_cfg if isinstance(emb_cfg, dict) else {})
        # image/audio 子配置可用 embedding.image / embedding.audio
        img_cfg = emb_cfg.get("image") if isinstance(emb_cfg, dict) else None
        aud_cfg = emb_cfg.get("audio") if isinstance(emb_cfg, dict) else None
        self.embed_image = build_image_embedding_from_settings(img_cfg)
        self.embed_audio = build_audio_embedding_from_settings(aud_cfg)
        # Reliability settings
        rel = (self.settings.get("reliability") or {}) if isinstance(self.settings.get("reliability"), dict) else {}
        self._retry_attempts = int(rel.get("retries", {}).get("max_attempts", 2))
        self._backoff_base_ms = int(rel.get("retries", {}).get("backoff_base_ms", 100))
        self._backoff_max_ms = int(rel.get("retries", {}).get("backoff_max_ms", 1000))
        self._cb_failure_threshold = int(rel.get("circuit_breaker", {}).get("failure_threshold", 5))
        self._cb_cooldown_s = int(rel.get("circuit_breaker", {}).get("cooldown_seconds", 30))
        self._cb_fail_count = 0
        self._cb_open_until = 0.0

    def _build_filter(self, filters: Dict[str, Any]) -> Dict[str, Any] | None:
        def _or(key: str, values: list) -> Dict[str, Any]:
            # Qdrant does not support minimum_should_match; return only a should-group
            return {"should": [{"key": key, "match": {"value": v}} for v in values]}

        must: list[Dict[str, Any]] = []
        should: list[Dict[str, Any]] = []

        # modality (AND across dimensions, OR within dimension)
        mods = filters.get("modality")
        if isinstance(mods, list) and mods:
            if len(mods) == 1:
                must.append({"key": "modality", "match": {"value": mods[0]}})
            else:
                # flatten OR modalities into top-level should
                should.extend([{"key": "modality", "match": {"value": m}} for m in mods])

        # memory_type (kind)
        mtypes = filters.get("memory_type")
        if isinstance(mtypes, list) and mtypes:
            if len(mtypes) == 1:
                must.append({"key": "kind", "match": {"value": mtypes[0]}})
            else:
                should.extend([{"key": "kind", "match": {"value": t}} for t in mtypes])

        # source (metadata.source)
        srcs = filters.get("source")
        if isinstance(srcs, list) and srcs:
            if len(srcs) == 1:
                must.append({"key": "metadata.source", "match": {"value": srcs[0]}})
            else:
                should.extend([{"key": "metadata.source", "match": {"value": s}} for s in srcs])

        # user_id (array) with match mode any/all; we store in metadata.user_id
        user_ids = filters.get("user_id")
        if isinstance(user_ids, list) and user_ids:
            mode = str(filters.get("user_match") or "any").lower()
            if mode == "all":
                # require all user ids to be present
                for uid in user_ids:
                    must.append({"key": "metadata.user_id", "match": {"value": uid}})
            else:
                # any: OR across user ids
                should.extend([{"key": "metadata.user_id", "match": {"value": uid}} for uid in user_ids])
        # memory_domain exact
        dom = filters.get("memory_domain")
        if dom is not None:
            must.append({"key": "metadata.memory_domain", "match": {"value": dom}})
        # run_id exact
        rid = filters.get("run_id")
        if rid is not None:
            must.append({"key": "metadata.run_id", "match": {"value": rid}})
        # character_id (OR across provided ids)
        chars = filters.get("character_id")
        if isinstance(chars, list) and chars:
            if len(chars) == 1:
                must.append({"key": "metadata.character_id", "match": {"value": chars[0]}})
            else:
                should.extend([{"key": "metadata.character_id", "match": {"value": c}} for c in chars])
        elif isinstance(chars, str):
            must.append({"key": "metadata.character_id", "match": {"value": chars}})

        # clip_id
        clip_id = filters.get("clip_id")
        if clip_id is not None:
            must.append({"key": "metadata.clip_id", "match": {"value": clip_id}})

        # time_range (only if numeric timestamps are provided; strings are skipped)
        tr = filters.get("time_range")
        if isinstance(tr, dict) and ("gte" in tr or "lte" in tr):
            rng: Dict[str, Any] = {}
            if isinstance(tr.get("gte"), (int, float)):
                rng["gte"] = float(tr.get("gte"))
            if isinstance(tr.get("lte"), (int, float)):
                rng["lte"] = float(tr.get("lte"))
            if rng:
                must.append({"key": "metadata.timestamp", "range": rng})

        # ---- New context keys ----
        # agent_persona
        persona = filters.get("agent_persona")
        if persona and isinstance(persona, str):
            must.append({"key": "metadata.agent_persona", "match": {"value": persona}})

        # session_id
        session = filters.get("session_id")
        if session and isinstance(session, str):
            must.append({"key": "metadata.session_id", "match": {"value": session}})

        # invoked_by
        invoker = filters.get("invoked_by")
        if invoker and isinstance(invoker, str):
            must.append({"key": "metadata.invoked_by", "match": {"value": invoker}})

        # memory_about (list, OR logic)
        about = filters.get("memory_about")
        if about and isinstance(about, list):
            should.extend([{"key": "metadata.memory_about", "match": {"value": a}} for a in about])

        # fold should into filter
        if should and must:
            return {"must": must, "should": should}
        if should and not must:
            return {"should": should}
        return {"must": must} if must else None


    async def upsert_vectors(self, entries: List[MemoryEntry]) -> None:
        buckets: Dict[str, List[Dict[str, Any]]] = {"text": [], "image": [], "audio": []}
        # helper: expected dims per modality
        emb_cfg = self.settings.get("embedding", {}) or {}
        exp_dims = {
            "text": int(emb_cfg.get("dim") or 1536),
            "image": int(((emb_cfg.get("image") or {}).get("dim") or 512)),
            "audio": int(((emb_cfg.get("audio") or {}).get("dim") or 256)),
        }

        def _assert_dim(mod: str, vec: List[float], entry: MemoryEntry) -> None:
            try:
                need = int(exp_dims.get(mod) or 0)
                got = int(len(vec or []))
                if need and got != need:
                    # surface a clear error early to aid debugging instead of opaque 400 from backend
                    raise RuntimeError(
                        f"vector_dim_mismatch: modality={mod} expected={need} got={got} id={entry.id} clip_id={entry.metadata.get('clip_id')} source={entry.metadata.get('source')}"
                    )
            except Exception as _e:
                # re-raise to fail fast
                raise

        for e in entries:
            if not e.contents:
                continue
            # Observe payload size per entry (helps monitor large contents like base64 images)
            try:
                observe_payload_items(e.modality, len(e.contents or []))
            except Exception:
                pass
            payload = e.model_dump()
            pid = e.id or hashlib.md5(str(payload).encode("utf-8")).hexdigest()
            if e.modality == "text":
                vec = None
                if e.vectors and isinstance(e.vectors.get("text"), list):
                    vec = e.vectors.get("text")  # type: ignore[assignment]
                if vec is None:
                    vec = self.embed_text(e.contents[0])
                try:
                    observe_vector_size("text", len(vec or []))
                except Exception:
                    pass
                _assert_dim("text", vec, e)
                buckets["text"].append({"id": pid, "vector": vec, "payload": payload})
            elif e.modality == "image":
                # Prefer precomputed image vector if provided; else embed
                vec = None
                if e.vectors and isinstance(e.vectors.get("image"), list):
                    vec = e.vectors.get("image")  # type: ignore[assignment]
                if vec is None:
                    vec = self.embed_image(e.contents[0])
                try:
                    observe_vector_size("image", len(vec or []))
                except Exception:
                    pass
                _assert_dim("image", vec, e)
                buckets["image"].append({"id": pid, "vector": vec, "payload": payload})
            elif e.modality == "audio":
                vec = None
                if e.vectors and isinstance(e.vectors.get("audio"), list):
                    vec = e.vectors.get("audio")  # type: ignore[assignment]
                if vec is None:
                    vec = self.embed_audio(e.contents[0])
                try:
                    observe_vector_size("audio", len(vec or []))
                except Exception:
                    pass
                _assert_dim("audio", vec, e)
                buckets["audio"].append({"id": pid, "vector": vec, "payload": payload})
            else:
                # structured/no-vector; skip vector upsert
                continue
        # flush each non-empty bucket (chunked to reduce backend pressure)
        for kind, pts in buckets.items():
            if not pts:
                continue
            coll = self.collections.get(kind)
            if not coll:
                continue
            url = f"{self.base}/collections/{coll}/points"
            chunk_size = 512
            for i in range(0, len(pts), chunk_size):
                chunk = pts[i : i + chunk_size]
                resp = self.session.put(url, json={"points": chunk}, timeout=60)
                resp.raise_for_status()
        return None

    async def search_vectors(self, query: str, filters: Dict[str, Any], topk: int, threshold: float | None = None) -> List[Dict[str, Any]]:
        """Search across modality-specific collections and merge results.

        - If filters.modality is provided, only those modalities are queried; otherwise defaults to ['text'].
        - Each modality uses its corresponding embedder (text/image/audio) on the textual query.
        - Results are merged and sorted by score; topk returned overall.
        """
        # Determine modalities to search
        mods_req = []
        try:
            mods_req = list(filters.get("modality") or [])
        except Exception:
            mods_req = []
        if not mods_req:
            mods_req = ["text"]

        # Prepare per-modality search payloads
        def _vec_for(mod: str) -> List[float]:
            try:
                if mod == "text":
                    return self.embed_text(query)
                if mod == "image":
                    return self.embed_image(query)
                if mod == "audio":
                    return self.embed_audio(query)
            except Exception:
                pass
            return []

        # Common filter building (safe for per-collection)
        built_filter = self._build_filter(filters or {})

        # Circuit breaker short-circuit
        import time as _t
        now = _t.time()
        if self._cb_open_until and now < self._cb_open_until:
            try:
                inc("circuit_breaker_short_total", 1)
            except Exception:
                pass
            return []

        merged: List[Dict[str, Any]] = []
        last_exc: Exception | None = None

        # Query each requested modality independently
        debug = str((self.settings.get("debug") or "")).lower() in ("1","true","yes") or str(__import__('os').getenv('MEMORY_SEARCH_DEBUG','')).lower() in ("1","true","yes")
        for mod in mods_req:
            coll = self.collections.get(mod)
            if not coll:
                continue
            try:
                # count ANN calls per modality
                inc(f"ann_calls_total_{mod}", 1)
            except Exception:
                pass
            import time as _t
            t0_mod = _t.perf_counter()
            vec = _vec_for(mod)
            payload: Dict[str, Any] = {
                "vector": vec,
                "limit": max(1, topk),
                "with_payload": True,
            }
            if threshold is not None:
                payload["score_threshold"] = float(threshold)
            if built_filter:
                payload["filter"] = built_filter
            url = f"{self.base}/collections/{coll}/points/search"

            # retry with exponential backoff per modality
            attempts = max(1, self._retry_attempts)
            backoff = max(1, self._backoff_base_ms) / 1000.0
            last_exc = None
            resp = None
            for i in range(attempts):
                try:
                    resp = self.session.post(url, json=payload, timeout=10)
                    if resp.status_code < 500:
                        self._cb_fail_count = 0
                        break
                    last_exc = RuntimeError(f"qdrant status {resp.status_code}")
                except Exception as e:
                    last_exc = e
                # failure path
                self._cb_fail_count += 1
                try:
                    inc("errors_total", 1)
                    inc("backend_retries_total", 1)
                except Exception:
                    pass
                if i < attempts - 1:
                    _t.sleep(min(backoff, self._backoff_max_ms / 1000.0))
                    backoff = min(backoff * 2, self._backoff_max_ms / 1000.0)
            else:
                if self._cb_fail_count >= max(1, self._cb_failure_threshold):
                    self._cb_open_until = now + max(1, self._cb_cooldown_s)
                    try:
                        inc("circuit_breaker_open_total", 1)
                    except Exception:
                        pass
                try:
                    inc("errors_total", 1)
                    inc("errors_5xx_total", 1)
                except Exception:
                    pass
                continue

            if debug:
                try:
                    st = (resp.status_code if resp is not None else 'NONE')
                    err = (repr(last_exc) if last_exc is not None else '')
                    print(f"[QdrantSearch] mod={mod} vec_len={len(vec)} status={st} has_filter={bool(built_filter)} error={err}")
                except Exception:
                    pass
            if resp is None or resp.status_code >= 400:
                try:
                    inc("errors_total", 1)
                    if resp is not None and resp.status_code >= 500:
                        inc("errors_5xx_total", 1)
                    elif resp is not None:
                        inc("errors_4xx_total", 1)
                except Exception:
                    pass
                continue
            # record ANN latency per modality
            try:
                from modules.memory.application.metrics import add_ann_latency_ms  # type: ignore
                add_ann_latency_ms(mod, int((_t.perf_counter() - t0_mod) * 1000))
            except Exception:
                pass

            data = {}
            try:
                data = resp.json()
            except Exception:
                continue

            res_list = data.get("result", [])
            if debug:
                try:
                    print(f"[QdrantSearch] mod={mod} returned={len(res_list)}")
                except Exception:
                    pass
            for pt in res_list:
                pid = pt.get("id")
                score = pt.get("score", 0.0)
                pl = pt.get("payload") or {}
                try:
                    entry = MemoryEntry.model_validate(pl)
                    merged.append({"id": pid, "score": score, "payload": entry})
                except Exception:
                    continue

        # Merge & topk overall
        merged.sort(key=lambda x: x.get("score", 0.0), reverse=True)
        return merged[: max(1, topk)]

    async def fetch_text_corpus(self, filters: Dict[str, Any], *, limit: int = 500) -> List[Dict[str, Any]]:
        """Best-effort scroll to fetch a text payload corpus for BM25 fallback.

        Returns list of {"id": str, "payload": MemoryEntry} up to `limit`.
        Safe on absence or backend errors (returns empty list).
        """
        try:
            coll = self.collections.get("text")
            if not coll:
                return []
            built_filter = self._build_filter(filters or {})
            url = f"{self.base}/collections/{coll}/points/scroll"
            page_limit = 128
            next_page = None
            out: List[Dict[str, Any]] = []
            while len(out) < max(1, int(limit)):
                payload: Dict[str, Any] = {
                    "with_payload": True,
                    "limit": min(page_limit, max(1, int(limit) - len(out))),
                }
                if built_filter:
                    payload["filter"] = built_filter
                if next_page is not None:
                    payload["offset"] = next_page
                r = self.session.post(url, json=payload, timeout=10)
                if r.status_code >= 400:
                    break
                data = r.json() or {}
                pts = data.get("result", {}).get("points", [])
                for pt in pts:
                    try:
                        pl = pt.get("payload") or {}
                        entry = MemoryEntry.model_validate(pl)
                        out.append({"id": pt.get("id"), "payload": entry})
                    except Exception:
                        continue
                next_page = (data.get("result", {}) or {}).get("next_page_offset")
                if not pts or next_page is None:
                    break
            return out
        except Exception:
            return []

    async def get(self, entry_id: str) -> MemoryEntry | None:
        try:
            url = f"{self.base}/collections/{self.collections['text']}/points"
            r = self.session.get(url, params={"ids": [entry_id]}, timeout=5)
            if r.status_code >= 400:
                return None
            data = r.json()
            res = data.get("result", [])
            if not res:
                return None
            pl = res[0].get("payload")
            if not pl:
                return None
            return MemoryEntry.model_validate(pl)
        except Exception:
            return None

    async def delete_ids(self, ids: List[str]) -> None:
        url = f"{self.base}/collections/{self.collections['text']}/points/delete"
        self.session.post(url, json={"points": ids}, timeout=10)
        return None

    async def health(self) -> Dict[str, Any]:
        try:
            url = f"{self.base}/collections/{self.collections['text']}"
            r = self.session.get(url, timeout=5)
            return {"status": "ok" if r.status_code == 200 else "unknown", "endpoint": self.base}
        except Exception:
            return {"status": "unknown", "endpoint": self.base}

    async def ensure_collections(self) -> None:
        """Ensure required collections (text/image/audio) exist with configured dims."""
        # build spec per modality
        def _create(coll: str, size: int, distance: str) -> None:
            url = f"{self.base}/collections/{coll}"
            # create if missing
            spec = {
                "vectors": {"size": int(size), "distance": (distance or "Cosine").capitalize()},
            }
            r = self.session.put(url, json=spec, timeout=10)
            # 200 ok or 409 already exists (qdrant returns 200 for idempotent create)
            if r.status_code >= 400 and r.status_code != 409:
                raise RuntimeError(f"qdrant create collection {coll} failed: {r.status_code}")

        emb = self.settings.get("embedding", {}) or {}
        txt_dim = int(emb.get("dim") or 1536)
        dist = (emb.get("distance") or "cosine").lower()
        if self.collections.get("text"):
            _create(self.collections["text"], txt_dim, dist)
        # image/audio optional dims
        img_dim = int(((emb.get("image") or {}).get("dim") or 512))
        if self.collections.get("image"):
            _create(self.collections["image"], img_dim, dist)
        aud_dim = int(((emb.get("audio") or {}).get("dim") or 256))
        if self.collections.get("audio"):
            _create(self.collections["audio"], aud_dim, dist)
