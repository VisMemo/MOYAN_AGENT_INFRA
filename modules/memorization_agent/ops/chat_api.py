from __future__ import annotations

from typing import Any, Dict, List, Tuple


def generate_messages(inputs: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """将通用 inputs（含文本/视频base64）转换为 LLM 的 messages。

    约定：
    - inputs: [{"type": "video_base64/mp4", "content": <base64_str>}, {"type":"text","content": <prompt> }]
    - 返回 messages: [{role, content, media?}]
    
    说明：
    - 这里不做复杂的多模态映射，留给上游 llm_adapter 处理；
    - 我们将 video_base64 作为 user.content 的附加说明或附带 media（type=video, data_url=data:video/mp4;base64,...）。
    """
    sys = {"role": "system", "content": "You are a helpful speech segmentation assistant."}
    user: Dict[str, Any] = {"role": "user", "content": ""}
    media: List[Dict[str, Any]] = []
    for item in inputs or []:
        t = str(item.get("type", "")).lower()
        c = item.get("content")
        if t.startswith("text") and c:
            user["content"] = str(c)
        elif t.startswith("video_base64/") and c:
            # 附带为 media；上游 llm_adapter 需做真正映射
            mime = t.split("/", 1)[1]
            media.append({"type": "video", "data_url": f"data:{mime};base64,{c}"})
    if media:
        user["media"] = media
    return [sys, user]


def get_response(model: str, messages: List[Dict[str, Any]], timeout: int = 30) -> Tuple[str, Dict[str, Any]]:
    """通过 Memory 模块的 llm_adapter 发送请求并返回文本响应。

    - model 参数仅占位，实际使用 memory.llm_adapter 在其配置中选择 provider/model。
    - 返回 (text, meta)
    """
    try:
        from modules.memory.application.llm_adapter import build_llm_from_config  # type: ignore

        adapter = build_llm_from_config("multimodal")
        raw = adapter.generate(messages, response_format={"type": "json_object"})
        return str(raw), {}
    except Exception as e:
        raise RuntimeError(f"llm_adapter_generate_failed: {e}")

# 兼容 general.py 的导入
def parallel_get_whisper(*args, **kwargs):  # pragma: no cover - not used in current pipeline
    raise NotImplementedError("parallel_get_whisper is not implemented in this integration.")

