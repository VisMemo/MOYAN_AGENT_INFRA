import pytest

from demo.backend.services.agent_bridge import AgentBridge


@pytest.fixture(scope="module")
def bridge():
    return AgentBridge.__new__(AgentBridge)


def test_validate_plan_requires_timeline_range(bridge):
    plan = {"steps": [{"tool": "timeline_summary", "args": {"query": "发生了什么"}}]}
    with pytest.raises(ValueError):
        bridge._validate_plan_steps(plan, "发生了什么")


def test_validate_plan_keywords_and_objects(bridge):
    plan = {
        "steps": [
            {
                "tool": "speech_search",
                "args": {"keywords": [" 小明 ", "说话 "]},
            },
            {
                "tool": "object_search",
                "args": {"objects": [" 电视 ", " 沙发 "], "query": "电视里有什么"},
            },
        ]
    }
    steps = bridge._validate_plan_steps(plan, "电视里有什么")
    assert steps[0]["args"]["keywords"] == ["小明", "说话"]
    assert steps[1]["args"]["objects"] == ["电视", "沙发"]


def test_validate_plan_memory_search_defaults(bridge):
    plan = {
        "steps": [
            {
                "tool": "memory_search",
                "args": {"query": "综述"},
            }
        ]
    }
    steps = bridge._validate_plan_steps(plan, "综述")
    assert steps[0]["args"]["topk"] == 10
