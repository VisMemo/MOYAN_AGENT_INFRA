from __future__ import annotations

import os
import pytest

from control_agent.application import state_machine
from control_agent.adapters.llm.lite_llm_adapter import build_glm_adapter
from control_agent.ports.memory_port import MemoryPort, SearchFilters, SearchResult
from control_agent.ports.device_port import DevicePort, DeviceResult


class DummyMem(MemoryPort):  # type: ignore[misc]
    async def search(self, query, *, topk=10, filters: SearchFilters | None = None, expand_graph=True, threshold=None):  # noqa: ANN001,E501
        return SearchResult(hits=[], neighbors={}, hints="", trace={})

    async def write(self, entries, links=None, *, upsert: bool = True):
        return "v1"

    async def update(self, entries):
        return "v1"

    async def delete(self, entry_ids):
        return "v1"

    async def link(self, edges):
        return "v1"


class DummyDev(DevicePort):  # type: ignore[misc]
    async def execute(self, action):  # noqa: ANN001
        return DeviceResult(action_id=action.action_id, status="success")

    async def get_status(self, target):  # noqa: ANN001
        return {}

    async def list_devices(self):  # noqa: ANN001
        return []

    async def execute_many(self, actions):  # noqa: ANN001
        return [await self.execute(a) for a in actions]


@pytest.mark.skipif(not os.getenv("E2E_GLM"), reason="E2E_GLM not set")
def test_glm_e2e_simple_direct_answer() -> None:
    """GLM E2E test - simple direct answer mode"""
    session = {
        "user_id": ["u"],
        "memory_domain": "home",
        "run_id": "r",
        "intent_text": "你好，你是谁？"
    }

    adapter = build_glm_adapter()
    ctx = {
        "memory_port": DummyMem(),
        "device_port": DummyDev(),
        "llm_port": adapter
    }

    import asyncio
    result = asyncio.get_event_loop().run_until_complete(
        state_machine.run(session, ctx)
    )

    assert result.status == "success", f"GLM test failed: {result.error}"
    assert isinstance(result.message, str) and len(result.message) > 0, "GLM should return non-empty message"
    assert result.trace_id, "Should have trace_id for observability"

    print(f"✅ GLM E2E test passed. Response: {result.message[:100]}...")


@pytest.mark.skipif(not os.getenv("E2E_GLM"), reason="E2E_GLM not set")
def test_glm_e2e_complex_planning() -> None:
    """GLM E2E test - complex mode with planning and execution"""
    session = {
        "user_id": ["u"],
        "memory_domain": "home",
        "run_id": "r",
        "intent_text": "请帮我打开客厅的灯",
        "route": "complex"  # Set route in session to trigger complex mode
    }

    cfg = {
        "llm_profiles": {
            "complex": {
                "model": "glm-4.6",
                "enable_plan": True,
                "enable_execute": True
            }
        }
    }

    adapter = build_glm_adapter()
    ctx = {
        "memory_port": DummyMem(),
        "device_port": DummyDev(),
        "llm_port": adapter,
        "config": cfg  # Pass config to context
    }

    import asyncio
    result = asyncio.get_event_loop().run_until_complete(
        state_machine.run(session, ctx)
    )

    # Should either succeed with execution or await confirmation
    assert result.status in ["success", "awaiting_confirmation"], f"GLM complex test failed with status: {result.status}"

    if result.status == "success":
        assert result.plan, "Should have execution plan when successful"
        assert result.plan.actions, "Should have actions in the plan"
    elif result.status == "awaiting_confirmation":
        assert result.confirmation_request, "Should have confirmation request when waiting"

    print(f"✅ GLM complex E2E test passed. Status: {result.status}")


if __name__ == "__main__":
    # Manual testing function
    print("🚀 Running GLM E2E Tests")
    print("=" * 50)

    if os.getenv("E2E_GLM"):
        print("\n📱 Testing GLM Simple Mode...")
        try:
            session = {
                "user_id": ["u"],
                "memory_domain": "home",
                "run_id": "r",
                "intent_text": "你好，简单介绍一下自己"
            }

            adapter = build_glm_adapter()
            ctx = {
                "memory_port": DummyMem(),
                "device_port": DummyDev(),
                "llm_port": adapter
            }

            import asyncio
            result = asyncio.get_event_loop().run_until_complete(
                state_machine.run(session, ctx)
            )

            if result.status == "success":
                print(f"✅ GLM simple test passed: {result.message[:100]}...")
            else:
                print(f"❌ GLM simple test failed: {result.error}")
        except Exception as e:
            print(f"❌ GLM simple test error: {e}")
    else:
        print("❌ Set E2E_GLM=1 to run tests")