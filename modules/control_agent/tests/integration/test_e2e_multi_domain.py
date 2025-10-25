"""端到端集成测试 - 多领域切换与复杂场景"""

from __future__ import annotations

import pytest

from control_agent.application.multi_agent import (
    ComposableAgent,
    HomeDomainPlugin,
    OfficeDomainPlugin,
)
from control_agent.ports.memory_port import (
    MemoryPort,
    SearchResult,
    SearchFilters,
)
from control_agent.ports.device_port import DevicePort, DeviceResult


class FakeMemory(MemoryPort):  # type: ignore[misc]
    """集成测试用假Memory（可记录调用）"""

    def __init__(self):
        self.search_history = []

    async def search(self, query, *, topk=10, filters: SearchFilters | None = None, expand_graph=True, threshold=None):  # noqa: ANN001, E501
        self.search_history.append({"query": query, "filters": filters})
        return SearchResult(hits=[], neighbors={}, hints=f"提示：{query}", trace={})

    async def write(self, entries, links=None, *, upsert: bool = True):  # pragma: no cover
        return "v1"

    async def update(self, entries):  # pragma: no cover
        return "v1"

    async def delete(self, entry_ids):  # pragma: no cover
        return "v1"

    async def link(self, edges):  # pragma: no cover
        return "v1"


class FakeDevice(DevicePort):  # type: ignore[misc]
    """集成测试用假Device（可记录执行历史）"""

    def __init__(self):
        self.execution_history = []

    async def execute(self, action):  # noqa: ANN001
        self.execution_history.append({
            "action_id": action.action_id,
            "name": action.name,
            "target": action.target,
        })
        return DeviceResult(action_id=action.action_id, status="success", execution_time_ms=5)

    async def get_status(self, target):  # noqa: ANN001
        return {"status": "ok"}

    async def list_devices(self):  # noqa: ANN001
        return []

    async def execute_many(self, actions):  # noqa: ANN001
        return [await self.execute(a) for a in actions]


class TestMultiDomainSwitching:
    """测试多领域切换场景"""

    @pytest.mark.asyncio
    async def test_home_to_office_switching(self):
        """测试从家居切换到办公领域"""
        # 初始化Agent
        plugins = [HomeDomainPlugin(), OfficeDomainPlugin()]
        agent = ComposableAgent(plugins=plugins, default_domain="home")
        await agent.initialize()

        memory = FakeMemory()
        device = FakeDevice()
        ctx = {
            "memory_port": memory,
            "device_port": device,
            "auto_confirm_high_risk": False,
        }

        # 场景1: 家居请求
        result1 = await agent.handle(
            intent_text="把客厅灯打开",
            user_id=["u1"],
            memory_domain="home",
            run_id="r1",
            ctx=ctx,
            agent_domain="home"
        )

        assert result1.status == "success"
        assert len(device.execution_history) == 1
        assert device.execution_history[0]["target"] == "light.living_room"
        assert device.execution_history[0]["name"] == "turn_on"

        # 场景2: 切换到办公领域
        result2 = await agent.handle(
            intent_text="打开会议室投影仪",
            user_id=["u1"],
            memory_domain="office",
            run_id="r2",
            ctx=ctx,
            agent_domain="office"  # 显式切换
        )

        assert result2.status == "success"
        assert len(device.execution_history) == 2
        assert "projector" in device.execution_history[1]["target"]

    @pytest.mark.asyncio
    async def test_continuous_multi_domain_requests(self):
        """测试连续多领域请求"""
        plugins = [HomeDomainPlugin(), OfficeDomainPlugin()]
        agent = ComposableAgent(plugins=plugins, default_domain="home")
        await agent.initialize()

        memory = FakeMemory()
        device = FakeDevice()
        ctx = {
            "memory_port": memory,
            "device_port": device,
            "auto_confirm_high_risk": False,
        }

        # 模拟用户连续请求不同领域
        test_cases = [
            ("把客厅灯打开", "home", "light"),
            ("打开会议室投影仪", "office", "projector"),
            ("锁门", "home", "lock"),
            ("使用打印机打印", "office", "printer"),  # 明确提及设备"打印机"
        ]

        for i, (intent_text, domain, expected_device) in enumerate(test_cases):
            result = await agent.handle(
                intent_text=intent_text,
                user_id=["u1"],
                memory_domain=domain,
                run_id=f"r{i}",
                ctx=ctx,
                agent_domain=domain
            )

            assert result.status in ["success", "awaiting_confirmation"]
            # 验证设备类型
            if result.status == "success":
                assert expected_device in device.execution_history[-1]["target"]

    @pytest.mark.asyncio
    async def test_auto_domain_detection(self):
        """测试基于intent自动检测领域（无显式domain）"""
        plugins = [HomeDomainPlugin(), OfficeDomainPlugin()]
        agent = ComposableAgent(plugins=plugins, default_domain="home")
        await agent.initialize()

        memory = FakeMemory()
        device = FakeDevice()
        ctx = {
            "memory_port": memory,
            "device_port": device,
            "auto_confirm_high_risk": False,
        }

        # 不提供agent_domain，依赖can_handle自动检测
        # 家居intent应被HomeDomainPlugin识别
        result1 = await agent.handle(
            intent_text="打开客厅灯",
            user_id=["u1"],
            memory_domain="home",
            run_id="r1",
            ctx=ctx
            # 注意：不提供agent_domain
        )

        assert result1.status == "success"
        # 验证使用了default_domain（home）
        assert "light" in device.execution_history[0]["target"]


class TestComplexScenarios:
    """测试复杂场景"""

    @pytest.mark.asyncio
    async def test_confirmation_flow_across_domains(self):
        """测试跨领域的确认流程"""
        plugins = [HomeDomainPlugin(), OfficeDomainPlugin()]
        agent = ComposableAgent(plugins=plugins)
        await agent.initialize()

        memory = FakeMemory()
        device = FakeDevice()
        ctx = {
            "memory_port": memory,
            "device_port": device,
            "auto_confirm_high_risk": False,
        }

        # 家居高风险操作（锁门）
        result_home = await agent.handle(
            intent_text="锁门",
            user_id=["u1"],
            memory_domain="home",
            run_id="r1",
            ctx=ctx,
            agent_domain="home"
        )

        assert result_home.status == "awaiting_confirmation"
        assert result_home.confirmation_request is not None
        # 验证summary包含lock相关内容（英文或中文）
        assert "lock" in result_home.confirmation_request.summary.lower() or "锁" in result_home.confirmation_request.summary

        # 办公高风险操作（门禁控制）- 需构建特定的plan测试
        # 这里暂时跳过，因为需要更复杂的intent识别

    @pytest.mark.asyncio
    async def test_memory_search_with_domain_context(self):
        """测试记忆检索带领域上下文"""
        plugins = [HomeDomainPlugin(), OfficeDomainPlugin()]
        agent = ComposableAgent(plugins=plugins)
        await agent.initialize()

        memory = FakeMemory()
        device = FakeDevice()
        ctx = {
            "memory_port": memory,
            "device_port": device,
            "auto_confirm_high_risk": False,
        }

        # 家居请求
        await agent.handle(
            intent_text="打开灯",
            user_id=["u1"],
            memory_domain="home_domain",
            run_id="r1",
            ctx=ctx,
            agent_domain="home"
        )

        # 验证memory.search被调用
        assert len(memory.search_history) > 0
        last_search = memory.search_history[-1]
        assert last_search["query"] == "打开灯"

        # 办公请求
        await agent.handle(
            intent_text="打开投影仪",
            user_id=["u1"],
            memory_domain="office_domain",
            run_id="r2",
            ctx=ctx,
            agent_domain="office"
        )

        assert len(memory.search_history) > 1
        last_search = memory.search_history[-1]
        assert last_search["query"] == "打开投影仪"

    @pytest.mark.asyncio
    async def test_plugin_pre_process_injection(self):
        """测试插件pre_process注入逻辑"""
        plugins = [HomeDomainPlugin(), OfficeDomainPlugin()]
        agent = ComposableAgent(plugins=plugins)
        await agent.initialize()

        memory = FakeMemory()
        device = FakeDevice()
        ctx = {
            "memory_port": memory,
            "device_port": device,
            "auto_confirm_high_risk": False,
        }

        # 验证HomeDomainPlugin注入了risk_policy
        result = await agent.handle(
            intent_text="锁门",
            user_id=["u1"],
            memory_domain="home",
            run_id="r1",
            ctx=ctx,
            agent_domain="home"
        )

        # HomeDomainPlugin.pre_process应该注入了risk_policy
        # 导致lock操作需要确认
        assert result.status == "awaiting_confirmation"


class TestEdgeCases:
    """测试边界情况"""

    @pytest.mark.asyncio
    async def test_unknown_domain_fallback(self):
        """测试未知领域回退到默认"""
        plugins = [HomeDomainPlugin(), OfficeDomainPlugin()]
        agent = ComposableAgent(plugins=plugins, default_domain="home")
        await agent.initialize()

        memory = FakeMemory()
        device = FakeDevice()
        ctx = {"memory_port": memory, "device_port": device}

        # 请求一个不存在的domain
        result = await agent.handle(
            intent_text="执行某操作",
            user_id=["u1"],
            memory_domain="unknown",
            run_id="r1",
            ctx=ctx,
            agent_domain="nonexistent"  # 不存在的domain
        )

        # 应该回退到default_domain并尝试执行（可能失败）
        # 至少不应该崩溃
        assert result.status in ["success", "failed", "awaiting_confirmation"]

    @pytest.mark.asyncio
    async def test_empty_plugin_list(self):
        """测试空插件列表（边界情况）"""
        # 理论上不应该发生，但测试健壮性
        agent = ComposableAgent(plugins=[], default_domain="home")
        await agent.initialize()

        memory = FakeMemory()
        device = FakeDevice()
        ctx = {"memory_port": memory, "device_port": device}

        # 应该不会崩溃，可能返回错误或使用兜底逻辑
        # 这里主要确保不会抛出异常
        try:
            result = await agent.handle(
                intent_text="测试",
                user_id=["u1"],
                memory_domain="test",
                run_id="r1",
                ctx=ctx
            )
            # 如果没崩溃，就算通过
            assert True
        except Exception:
            # 预期可能会有错误，但不应该是严重崩溃
            pytest.fail("Agent with empty plugins should handle gracefully")

    @pytest.mark.asyncio
    async def test_domain_metadata_consistency(self):
        """测试领域元数据一致性"""
        plugins = [HomeDomainPlugin(), OfficeDomainPlugin()]
        agent = ComposableAgent(plugins=plugins, default_domain="home")
        await agent.initialize()

        # 获取元数据
        metadata = agent.get_metadata()

        # 验证元数据结构
        assert "default_domain" in metadata
        assert metadata["default_domain"] == "home"
        assert "plugins" in metadata
        assert len(metadata["plugins"]) == 2

        # 验证每个插件元数据
        for plugin_meta in metadata["plugins"]:
            assert "domain" in plugin_meta
            assert "description" in plugin_meta
            assert "version" in plugin_meta
            assert "capabilities" in plugin_meta
