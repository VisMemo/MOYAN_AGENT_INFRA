import pytest

from demo.backend.services.agent_bridge import AgentBridge


class EmptyLLM:
    async def complete(self, messages):
        return "   "


@pytest.mark.asyncio
async def test_react_finalize_uses_fallback_when_llm_returns_empty():
    bridge = AgentBridge.__new__(AgentBridge)
    exec_result = {
        "steps": [
            {
                "tool": "timeline_summary",
                "output": {
                    "events": [
                        {"time_range": "[100–120s]", "description": "开场场景"},
                        {"time_range": "[130–180s]", "description": "人物进入客厅"},
                    ]
                },
            }
        ],
        "hit_count": 2,
    }
    summary = bridge._summarize_exec_result(exec_result, "问题")
    history = [{
        "round": 1,
        "plan": {"steps": [{"tool": "timeline_summary", "args": {"start_time": 0, "end_time": 200}}]},
        "result": exec_result,
        "summary": summary,
    }]

    result = await bridge._react_finalize(EmptyLLM(), "问题", history)
    assert result.fallback is True
    assert "时间线摘要" in result.text
