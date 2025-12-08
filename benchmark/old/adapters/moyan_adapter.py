from __future__ import annotations

import json
import os
from typing import Any, Dict, List, Optional

import requests

# 禁用代理，确保直接连接本地服务
for key in ['http_proxy', 'https_proxy', 'HTTP_PROXY', 'HTTPS_PROXY', 'all_proxy', 'ALL_PROXY']:
    os.environ.pop(key, None)

from .base import BenchmarkAdapter, Query


class MoyanAdapter:
    """调用正在运行的 modules/memory HTTP 服务，禁止使用内存假实现."""

    name = "moyan"

    def __init__(
        self,
        base_url: str,
        api_key: str | None = None,
        tenant_id: str | None = None,
        timeout: float = 15.0,
    ) -> None:
        if not base_url:
            raise ValueError("MoyanAdapter requires a base_url to call the live memory service")
        self.base_url = base_url.rstrip("/")
        self.api_key = api_key
        self.tenant_id = tenant_id
        self.timeout = timeout

    def _headers(self) -> Dict[str, str]:
        headers: Dict[str, str] = {"Content-Type": "application/json"}
        if self.api_key:
            headers["Authorization"] = f"Bearer {self.api_key}"
        if self.tenant_id:
            headers["X-Tenant-ID"] = self.tenant_id
        return headers

    def ingest_events(self, events: List[Dict[str, Any]]) -> None:
        import time
        chunk_size = 5  # 更小的批次以避免超时
        
        # 只处理 event 类型，跳过 timeslice
        # 兼容两种格式：有 kind 字段时按 kind 过滤，无 kind 字段时认为都是 event
        event_records = [
            ev for ev in events 
            if ev.get("kind", "event") == "event"  # 默认为 event 类型
        ]
        total = len(event_records)
        print(f"Ingesting {total} events (filtered from {len(events)} records) in chunks of {chunk_size}...")
        
        for i in range(0, total, chunk_size):
            chunk = event_records[i : i + chunk_size]
            
            # 构建 entries
            entries = []
            links = []
            
            for ev in chunk:
                if not ev.get("text"):
                    continue
                    
                event_id = ev.get("id") or ev.get("event_id")
                
                entries.append({
                    "kind": "episodic",
                    "modality": "text",
                    "contents": [ev.get("text", "")],
                    "metadata": {
                        "event_id": event_id,
                        "tenant_id": ev.get("tenant_id") or self.tenant_id,
                        "user_id": ev.get("user_id"),
                        "timestamp": ev.get("timestamp") or ev.get("t_abs_start_unix"),
                        "timeslice": ev.get("timeslice"),
                        "prev_event": ev.get("prev_event"),
                        "participants": ev.get("participants", []),
                        "t_abs_start": ev.get("t_abs_start"),
                        # LoCoMo 原始数据中的 dia_id，用于 evidence 匹配
                        "dia_id": ev.get("metadata", {}).get("dia_id") if isinstance(ev.get("metadata"), dict) else None,
                    },
                })
                
                # 构建时序链边 (TEMPORAL_NEXT)
                prev_event = ev.get("prev_event")
                if prev_event and event_id:
                    links.append({
                        "src_id": prev_event,
                        "dst_id": event_id,
                        "rel_type": "TEMPORAL_NEXT",
                        "weight": 1.0,
                    })
                
                # 构建参与者边 (SAID_BY)
                participants = ev.get("participants", [])
                for p in participants:
                    if p and event_id:
                        links.append({
                            "src_id": event_id,
                            "dst_id": f"person:{p}",  # 使用 person: 前缀标识人物节点
                            "rel_type": "SAID_BY",
                            "weight": 1.0,
                        })
                
                # 构建时间片边 (OCCURS_AT - 事件发生在某时间片)
                timeslice = ev.get("timeslice")
                if timeslice and event_id:
                    links.append({
                        "src_id": event_id,
                        "dst_id": timeslice,
                        "rel_type": "OCCURS_AT",
                        "weight": 1.0,
                    })
            
            payload = {"entries": entries}
            if links:
                payload["links"] = links
                
            try:
                resp = requests.post(
                    f"{self.base_url}/write",
                    data=json.dumps(payload, ensure_ascii=False).encode("utf-8"),
                    headers=self._headers(),
                    timeout=self.timeout,
                )
                resp.raise_for_status()
            except Exception as e:
                print(f"Error ingesting chunk {i//chunk_size}: {e}")
                raise
            time.sleep(0.1)
        print("Ingestion complete.")

    def retrieve_raw(self, query: Query) -> Dict[str, Any]:
        filters = (query.filters or {}).copy()

        # Kernel Track 也需要严格的对话隔离：
        # - 对于 LoCoMo 这类数据，convert_locomo_unified.py 已在 metadata.sample_id 中写入 conv-X
        # - 这里按 sample_id 构造 user_id=locomo_user_{sample_id}，与导入阶段保持一致
        meta = query.metadata or {}
        if "user_id" not in filters:
            if "user_id" in meta:
                filters["user_id"] = [meta["user_id"]]
            elif "sample_id" in meta:
                filters["user_id"] = [f"locomo_user_{meta['sample_id']}"]
        # user_match 语义保持与系统一致：all = 必须匹配全部 user_id（单对话隔离）
        if "user_id" in filters and "user_match" not in filters:
            filters["user_match"] = "all"

        if self.tenant_id and "tenant_id" not in filters:
            filters["tenant_id"] = self.tenant_id

        payload: Dict[str, Any] = {
            "query": query.text,
            "filters": filters,
            "topk": query.top_k or 10,  # 使用 topk 而非 top_k，增加召回
            "expand_graph": True,  # 启用图扩展
        }
        resp = requests.post(
            f"{self.base_url}/search",
            data=json.dumps(payload, ensure_ascii=False).encode("utf-8"),
            headers=self._headers(),
            timeout=self.timeout,
        )
        resp.raise_for_status()
        data = resp.json()
        candidates = []
        for item in data.get("hits", []):
            entry = item.get("entry", {})
            metadata = entry.get("metadata", {})
            contents = entry.get("contents", [])
            # 优先使用 dia_id（LoCoMo 原始格式如 D1:3），其次 event_id，最后 UUID
            event_id = metadata.get("dia_id") or metadata.get("event_id") or item.get("id")
            candidates.append({
                "event_id": event_id,
                "text": contents[0] if contents else "",
                "score": item.get("score"),
                "timestamp": metadata.get("timestamp"),
                "participants": metadata.get("participants", []),
            })
        return {"query_id": query.query_id, "candidates": candidates, "adapter": self.name}

    def answer(self, query: Query) -> Dict[str, Any]:
        """生成答案。
        
        注意：MOYAN 的 /timeline_summary 主要用于时间线摘要，不是问答接口。
        这里我们直接用检索结果作为 evidence，让 LLM Judge 评估检索质量。
        """
        retrieval = self.retrieve_raw(query)
        candidates = retrieval.get("candidates", [])
        
        # 构建答案：拼接 top 候选的文本作为上下文
        context_texts = [c.get("text", "") for c in candidates[:5] if c.get("text")]
        combined_answer = " | ".join(context_texts) if context_texts else "(No relevant memories found)"
        
        return {
            "query_id": query.query_id,
            "answer": combined_answer,
            "evidence": [c.get("event_id") for c in candidates if c.get("event_id")],
            "adapter": self.name,
        }


def build_adapter(options: Dict[str, Any]) -> BenchmarkAdapter:
    """工厂方法，供 runner 动态构建."""

    return MoyanAdapter(
        base_url=options.get("base_url"),
        api_key=options.get("api_key"),
        tenant_id=options.get("tenant_id"),
        timeout=options.get("timeout", 15.0),
    )
