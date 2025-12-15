from __future__ import annotations

from typing import Any, Dict, List, Mapping, Optional


def get_first_message_by_role(messages: List[Dict[str, Any]], role: str) -> Optional[Dict[str, Any]]:
    for m in messages:
        if m.get("role") == role:
            return m
    return None


def get_user_content_parts(messages: List[Dict[str, Any]]) -> List[Any]:
    user = get_first_message_by_role(messages, "user") or {}
    content = user.get("content")
    if isinstance(content, list):
        return list(content)
    if content is None:
        return []
    return [content]


def flatten_text_from_parts(parts: List[Any]) -> str:
    chunks: List[str] = []
    for p in parts:
        if isinstance(p, str):
            chunks.append(p)
            continue
        if isinstance(p, Mapping):
            if p.get("type") == "text" and isinstance(p.get("text"), str):
                chunks.append(p["text"])
    return "\n".join([c for c in chunks if c])


def flatten_user_text(messages: List[Dict[str, Any]]) -> str:
    return flatten_text_from_parts(get_user_content_parts(messages))


def count_image_parts(parts: List[Any]) -> int:
    n = 0
    for p in parts:
        if isinstance(p, Mapping) and p.get("type") == "image_url":
            n += 1
            continue
        # google-genai types.Part/file_ref: treat non-dict, non-str parts as media
        if not isinstance(p, (str, Mapping)):
            n += 1
    return n


def count_user_images(messages: List[Dict[str, Any]]) -> int:
    return count_image_parts(get_user_content_parts(messages))

