import pytest

from demo.backend.services.agent_bridge import AgentBridge


@pytest.fixture(scope="module")
def bridge():
    # 仅测试 _detect_plan：避免 __init__ 里加载内存服务
    obj = AgentBridge.__new__(AgentBridge)
    return obj


def extract_tools(plan):
    return [step.get("tool") for step in plan.get("steps", [])]


def test_detect_time_range_plan(bridge):
    q = "第100秒到600秒发生了什么事儿？"
    plan = bridge._detect_plan(q)
    tools = extract_tools(plan)
    assert tools and tools[0] == "timeline_summary"
    args = plan["steps"][0]["args"]
    assert args.get("start_time") == 100 and args.get("end_time") == 600


def test_detect_dialogue_plan(bridge):
    q = "对话发生在什么时候？"
    plan = bridge._detect_plan(q)
    tools = extract_tools(plan)
    assert tools and tools[0] == "speech_search"
    # 可包含补充的 timeline_summary
    assert "timeline_summary" in tools


def test_detect_object_scene_plan(bridge):
    q = "客厅里与电视相关的对象有哪些？"
    plan = bridge._detect_plan(q)
    tools = extract_tools(plan)
    assert tools and tools[0] == "object_search"


def test_detect_entity_event_plan(bridge):
    q = "男子进入厨房后做了什么？"
    plan = bridge._detect_plan(q)
    tools = extract_tools(plan)
    assert tools and tools[0] == "entity_event_anchor"
    assert "timeline_summary" in tools
