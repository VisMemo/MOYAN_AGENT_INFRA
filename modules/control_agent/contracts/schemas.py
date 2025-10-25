from __future__ import annotations

"""Static JSON-like schemas for tool calls (minimal, code-embedded).

These are simplified representations to avoid external dependencies.
"""

DEVICE_EXECUTE_V1_1 = {
    "$schema": "https://json-schema.org/draft/2020-12/schema",
    "title": "device_execute",
    "type": "object",
    "properties": {
        "action_id": {"type": "string"},
        "name": {"type": "string"},
        "target": {"type": "string"},
        "params": {"type": "object"},
        "timeout_ms": {"type": "integer", "minimum": 1000},
    },
    "required": ["action_id", "name", "target"],
}

MEMORY_SEARCH_V1_1 = {
    "$schema": "https://json-schema.org/draft/2020-12/schema",
    "title": "memory_search",
    "type": "object",
    "properties": {
        "query": {"type": "string"},
        "topk": {"type": "integer", "minimum": 1, "maximum": 50},
        "filters": {
            "type": "object",
            "properties": {
                "user_id": {"type": "array"},
                "memory_domain": {"type": "string"},
                "run_id": {"type": "string"},
            },
        },
        "expand_graph": {"type": "boolean"},
        "threshold": {"type": "number", "minimum": 0, "maximum": 1},
    },
    "required": ["query"],
}

