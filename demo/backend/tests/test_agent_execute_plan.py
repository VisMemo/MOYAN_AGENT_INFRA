import pytest

from demo.backend.services.agent_bridge import AgentBridge


class FakeSearchResult:
    def __init__(self):
        self.hits = [
            {
                "score": 0.91,
                "entry": {
                    "contents": ["记忆片段摘要"],
                },
            }
        ]

    def model_dump(self):
        return {"hits": self.hits}


class FakeMemoryService:
    async def timeline_summary(self, **kwargs):
        return {
            "segments": 2,
            "events": [
                {"start": 100, "end": 120, "description": "片段A"},
                {"start": 130, "end": 150, "description": "片段B"},
            ]
        }

    async def search(self, *_, **__):
        return FakeSearchResult()

    async def entity_event_anchor(self, **kwargs):
        return [
            {"entity": "face.1", "action": "整理气球", "time_range": {"start": 100, "end": 120}},
            {"entity": "face.1", "action": "坐下", "time_range": {"start": 200, "end": 240}},
        ]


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


@pytest.mark.asyncio
async def test_react_execute_plan_with_memory_search():
    bridge = AgentBridge.__new__(AgentBridge)
    bridge.memory_service = FakeMemoryService()
    plan = {"steps": [{"tool": "memory_search", "args": {"query": "测试"}}]}
    res = await bridge._react_execute_plan(plan, {})
    assert res["hit_count"] == 1
    assert res["steps"][0]["output"]["hits"][0]["entry"]["contents"][0] == "记忆片段摘要"


def test_summarize_exec_result_memory_search():
    bridge = AgentBridge.__new__(AgentBridge)
    exec_result = {
        "steps": [
            {
                "tool": "memory_search",
                "output": {
                    "hits": [
                        {"score": 0.8, "text": "剧情摘要A"},
                        {"score": 0.7, "text": "剧情摘要B"},
                    ]
                },
            }
        ]
    }
    text = bridge._summarize_exec_result(exec_result, "query")
    assert "通用记忆检索结果" in text


@pytest.mark.asyncio
async def test_react_execute_plan_accepts_list_output():
    bridge = AgentBridge.__new__(AgentBridge)
    bridge.memory_service = FakeMemoryService()
    plan = {
        "steps": [
            {"tool": "entity_event_anchor", "args": {"entity": "face.1", "action": "整理", "topk": 2}}
        ]
    }
    res = await bridge._react_execute_plan(plan, {})
    # Verify hit count is correct
    assert res["hit_count"] == 2
    # Verify output is kept as list (no normalization)
    step = res["steps"][0]
    assert isinstance(step["output"], list)
    assert len(step["output"]) == 2


@pytest.mark.asyncio
async def test_react_execute_plan_accepts_raw_step_list():
    bridge = AgentBridge.__new__(AgentBridge)
    bridge.memory_service = FakeMemoryService()
    plan = [
        {"tool": "timeline_summary", "args": {"query": "raw", "start_time": 0, "end_time": 10}}
    ]
    res = await bridge._react_execute_plan(plan, {})
    assert res["hit_count"] == 2


def test_collect_top_examples_handles_list_output():
    """Test that _collect_top_examples doesn't crash when tool returns list instead of dict"""
    bridge = AgentBridge.__new__(AgentBridge)
    exec_result = {
        "steps": [
            {
                "tool": "entity_event_anchor",
                "output": [  # List format instead of dict
                    {"entity": "face.1", "action": "整理气球", "time_range": {"start": 100, "end": 120}},
                    {"entity": "face.1", "action": "坐下", "time_range": {"start": 200, "end": 240}},
                ]
            }
        ]
    }
    # Should not crash, should return empty list (skips list output)
    examples = bridge._collect_top_examples(exec_result)
    assert isinstance(examples, list)
    # No examples because output is a list (not a dict with "triples" key)


def test_extract_key_facts_for_llm_handles_list_output():
    """Test that _extract_key_facts_for_llm doesn't crash when tool returns list instead of dict"""
    bridge = AgentBridge.__new__(AgentBridge)
    steps = [
        {
            "tool": "entity_event_anchor",
            "output": [  # List format instead of dict
                {"entity": "face.1", "action": "整理气球", "time_range": {"start": 100, "end": 120}},
            ]
        }
    ]
    # Should not crash, should return empty list (skips list output)
    facts = bridge._extract_key_facts_for_llm(steps)
    assert isinstance(facts, list)
    # No facts because output is a list (not a dict with "triples" key)


def test_summarize_exec_result_handles_list_output():
    """Test that _summarize_exec_result doesn't crash when tool returns list instead of dict"""
    bridge = AgentBridge.__new__(AgentBridge)
    exec_result = {
        "steps": [
            {
                "tool": "entity_event_anchor",
                "output": [  # List format instead of dict
                    {"entity": "face.1", "action": "整理气球", "time_range": {"start": 100, "end": 120}},
                ]
            }
        ]
    }
    # Should not crash, should return a fallback message
    text = bridge._summarize_exec_result(exec_result, "query")
    assert isinstance(text, str)
    # Should return the fallback message about no structured results
    assert "未检索到可用的结构化结果" in text
