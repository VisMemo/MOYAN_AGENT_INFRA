import pytest

from demo.backend.services.agent_bridge import AgentBridge


class FakeMemoryService:
    async def timeline_summary(self, **kwargs):
        return {
            "segments": 2,
            "events": [
                {"start": 100, "end": 120, "description": "片段A"},
                {"start": 130, "end": 150, "description": "片段B"},
            ]
        }


@pytest.mark.asyncio
async def test_react_execute_plan_counts_timeline_segments():
    bridge = AgentBridge.__new__(AgentBridge)
    bridge.memory_service = FakeMemoryService()
    plan = {"steps": [{"tool": "timeline_summary", "args": {"query": "test"}}]}
    res = await bridge._react_execute_plan(plan, {})
    assert res["hit_count"] == 2
    assert res["steps"][0]["output"]["events"][0]["description"] == "片段A"


@pytest.mark.asyncio
async def test_react_execute_plan_without_memory_service():
    bridge = AgentBridge.__new__(AgentBridge)
    bridge.memory_service = None
    res = await bridge._react_execute_plan({"steps": [{"tool": "timeline_summary", "args": {}}]}, {})
    assert res["hit_count"] == 0
    assert res["steps"][0]["error"] == "memory_service_unavailable"


def test_summarize_exec_result_uses_events():
    bridge = AgentBridge.__new__(AgentBridge)
    exec_result = {
        "steps": [
            {
                "tool": "timeline_summary",
                "output": {
                    "events": [
                        {"time_range": "[100–120s]", "description": "片段A"},
                        {"time_range": "[130–150s]", "description": "片段B"},
                    ]
                },
            }
        ]
    }
    text = bridge._summarize_exec_result(exec_result, "query")
    assert "片段A" in text and "片段B" in text
