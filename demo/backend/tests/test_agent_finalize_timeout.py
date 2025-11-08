import asyncio
import pytest

from demo.backend.services.agent_bridge import AgentBridge


class SlowLLM:
    async def generate(self, prompt: str, context: str = ""):
        # 故意超时 > 5s
        await asyncio.sleep(6)
        return "不会返回"


@pytest.mark.asyncio
async def test_finalize_timeout_fallback():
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
        ]
    }
    # 超时时应回退到本地摘要，不抛异常
    text = await asyncio.wait_for(
        bridge._react_finalize(SlowLLM(), "问题", exec_result), timeout=7.0
    )
    assert "时间线摘要" in text
