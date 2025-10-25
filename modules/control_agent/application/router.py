from __future__ import annotations

"""Request router (skeleton): classifies incoming requests by complexity/risk."""

from dataclasses import dataclass
from enum import Enum
from typing import Literal, Optional, Dict, Any

from control_agent.ports.llm_port import LLMPort


class RouteKind(str, Enum):
    SIMPLE = "simple"
    TOOL = "tool"
    COMPLEX = "complex"


@dataclass
class Router:
    """LLM-powered router. Falls back to heuristic when no LLM provided.

    Use LLMPort to classify intent into one of: simple | tool | complex.
    """

    llm: Optional[LLMPort] = None
    min_confidence: float = 0.5

    async def classify(self, intent_text: str) -> Literal["simple", "tool", "complex"]:
        if self.llm:
            routed = await self._classify_with_llm(intent_text)
            if routed is not None:
                return routed
        # Fallback heuristic (safety net)
        return self._classify_heuristic(intent_text)

    async def _classify_with_llm(self, intent_text: str) -> Optional[Literal["simple", "tool", "complex"]]:
        messages = [
            {
                "role": "system",
                "content": (
                    "你是一个请求路由器。请严格输出JSON，不要输出其他内容。\n"
                    "分类目标：simple/tool/complex 三选一。\n"
                    "定义：\n"
                    "- simple：信息查询/状态获取/解释类（不需要执行动作）。\n"
                    "- tool：明确的设备/记忆操作（打开/关闭/设置/调整/记录等，一步或少量步骤）。\n"
                    "- complex：多步骤/场景/计划/编排（如‘晚安模式/安排/场景/计划’）。\n"
                    "返回格式：{\"route\": \"simple|tool|complex\", \"confidence\": 0~1, \"reasons\":[...]}."
                ),
            },
            {
                "role": "user",
                "content": f"intent: {intent_text}",
            },
        ]

        # Tiny JSON Schema to enforce structured output when provider supports it
        response_format = {
            "type": "json_schema",
            "json_schema": {
                "name": "route_decision",
                "description": "Classify request into simple/tool/complex with confidence",
                "strict": True,
                "schema": {
                    "type": "object",
                    "properties": {
                        "route": {"type": "string", "enum": ["simple", "tool", "complex"]},
                        "confidence": {"type": "number", "minimum": 0.0, "maximum": 1.0},
                    },
                    "required": ["route"],
                    "additionalProperties": False,
                },
            },
        }

        try:
            resp: Dict[str, Any] = await self.llm.chat(messages, tools=None, response_format=response_format)  # type: ignore[union-attr]
        except Exception:
            return None

        # Prefer parsed payload when response_format is used
        parsed = None
        if isinstance(resp, dict):
            parsed = resp.get("parsed")
            # Some adapters may return parsed as JSON string
            if isinstance(parsed, str):
                try:
                    import json as _json
                    parsed = _json.loads(parsed)
                except Exception:
                    parsed = None

        route: Optional[str] = None
        conf: Optional[float] = None
        if isinstance(parsed, dict):
            route = parsed.get("route")
            conf = parsed.get("confidence")
        else:
            text = ""
            if isinstance(resp, dict):
                text = str(resp.get("content", "") or resp.get("text", ""))
            else:
                text = str(resp)
            route, conf = self._parse_route_json(text)
        if route in {RouteKind.SIMPLE.value, RouteKind.TOOL.value, RouteKind.COMPLEX.value}:
            if conf is None or conf >= self.min_confidence:
                return route  # type: ignore[return-value]
        return None

    @staticmethod
    def _parse_route_json(s: str) -> tuple[Optional[str], Optional[float]]:
        import json

        try:
            data = json.loads(s)
            return data.get("route"), data.get("confidence")
        except Exception:
            # 简单提取关键字回退解析
            lowered = s.lower()
            for k in ("simple", "tool", "complex"):
                if k in lowered:
                    return k, None
            return None, None

    @staticmethod
    def _classify_heuristic(intent_text: str) -> Literal["simple", "tool", "complex"]:
        complex_keys = ["场景", "晚安", "安排", "编排", "计划", "workflow", "scenario"]
        tool_keys = ["打开", "关闭", "启动", "停止", "设置", "调整", "调亮", "调暗", "执行", "记录", "写入", "控制"]
        simple_keys = ["是什么", "多少", "查询", "状态", "帮助", "explain", "what", "how many", "status"]

        if any(k in intent_text for k in complex_keys):
            return RouteKind.COMPLEX.value
        if any(k in intent_text for k in tool_keys):
            return RouteKind.TOOL.value
        if any(k in intent_text for k in simple_keys):
            return RouteKind.SIMPLE.value
        return RouteKind.TOOL.value

# 为兼容旧调用保留的函数（仅作为回退启用，默认仍为启发式）
def classify_request(intent_text: str) -> Literal["simple", "tool", "complex"]:
    return Router(llm=None)._classify_heuristic(intent_text)
