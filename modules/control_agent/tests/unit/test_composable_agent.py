"""测试ComposableAgent与DomainPlugin"""

from __future__ import annotations

import pytest

from control_agent.application.multi_agent import (
    ComposableAgent,
    HomeDomainPlugin,
    OfficeDomainPlugin,
)
from control_agent.ports.memory_port import MemoryPort, SearchResult, SearchFilters
from control_agent.ports.device_port import DevicePort, DeviceResult


class FakeMemory(MemoryPort):  # type: ignore[misc]
    """测试用假Memory"""
    async def search(self, query, *, topk=10, filters: SearchFilters | None = None, expand_graph=True, threshold=None):  # noqa: ANN001, E501
        return SearchResult(hits=[], neighbors={}, hints="", trace={})

    async def write(self, entries, links=None, *, upsert: bool = True):  # pragma: no cover
        return "v1"

    async def update(self, entries):  # pragma: no cover
        return "v1"

    async def delete(self, entry_ids):  # pragma: no cover
        return "v1"

    async def link(self, edges):  # pragma: no cover
        return "v1"


class FakeDevice(DevicePort):  # type: ignore[misc]
    """测试用假Device"""
    async def execute(self, action):  # noqa: ANN001
        return DeviceResult(action_id=action.action_id, status="success", execution_time_ms=5)

    async def get_status(self, target):  # noqa: ANN001
        return {"status": "ok"}

    async def list_devices(self):  # noqa: ANN001
        return []

    async def execute_many(self, actions):  # noqa: ANN001
        return [await self.execute(a) for a in actions]


class TestDomainPlugins:
    """测试DomainPlugin基础功能"""

    def test_home_plugin_domain(self):
        """测试HomeDomainPlugin领域标识"""
        plugin = HomeDomainPlugin()
        assert plugin.domain == "home"
        assert "智能家居" in plugin.description

    def test_office_plugin_domain(self):
        """测试OfficeDomainPlugin领域标识"""
        plugin = OfficeDomainPlugin()
        assert plugin.domain == "office"
        assert "办公" in plugin.description

    def test_home_plugin_can_handle(self):
        """测试HomeDomainPlugin的can_handle"""
        plugin = HomeDomainPlugin()

        # 家居领域intent
        assert plugin.can_handle("turn_on_light") is True
        assert plugin.can_handle("lock_door") is True
        assert plugin.can_handle("turn_on_ac") is True

        # 非家居intent（但包含home关键词仍返回True）
        assert plugin.can_handle("measure_blood_pressure") is False

    def test_office_plugin_can_handle(self):
        """测试OfficeDomainPlugin的can_handle"""
        plugin = OfficeDomainPlugin()

        # 办公领域intent（包含设备ID）
        assert plugin.can_handle("turn_on_projector") is True
        assert plugin.can_handle("print_printer") is True  # 修复：使用带设备ID的intent
        assert plugin.can_handle("grant_access_control") is True

        # 非办公intent
        assert plugin.can_handle("turn_on_light") is False
        assert plugin.can_handle("measure_blood_pressure") is False

    def test_plugin_metadata(self):
        """测试插件元数据"""
        home_plugin = HomeDomainPlugin()
        metadata = home_plugin.get_metadata()

        assert metadata["domain"] == "home"
        assert metadata["version"] == "1.0"
        assert "capabilities" in metadata
        assert metadata["capabilities"]["supported_devices"] > 0


class TestComposableAgent:
    """测试ComposableAgent核心功能"""

    @pytest.mark.asyncio
    async def test_agent_initialization(self):
        """测试Agent初始化"""
        plugins = [HomeDomainPlugin(), OfficeDomainPlugin()]
        agent = ComposableAgent(plugins=plugins, default_domain="home")

        await agent.initialize()

        # 验证插件已注册
        assert agent.get_plugin("home") is not None
        assert agent.get_plugin("office") is not None
        assert agent.list_domains() == ["home", "office"]

    @pytest.mark.asyncio
    async def test_plugin_selection_explicit_domain(self):
        """测试显式domain选择插件"""
        plugins = [HomeDomainPlugin(), OfficeDomainPlugin()]
        agent = ComposableAgent(plugins=plugins)
        await agent.initialize()

        # 显式指定office
        plugin = agent.select_plugin(explicit_domain="office")
        assert plugin.domain == "office"

        # 显式指定home
        plugin = agent.select_plugin(explicit_domain="home")
        assert plugin.domain == "home"

    @pytest.mark.asyncio
    async def test_plugin_selection_by_intent(self):
        """测试基于intent自动选择插件"""
        plugins = [HomeDomainPlugin(), OfficeDomainPlugin()]
        agent = ComposableAgent(plugins=plugins)
        await agent.initialize()

        # 家居intent
        plugin = agent.select_plugin(intent="turn_on_light")
        assert plugin.domain == "home"

        # 办公intent
        plugin = agent.select_plugin(intent="turn_on_projector")
        assert plugin.domain == "office"

    @pytest.mark.asyncio
    async def test_agent_handle_home_domain(self):
        """测试通过ComposableAgent处理家居请求"""
        plugins = [HomeDomainPlugin(), OfficeDomainPlugin()]
        agent = ComposableAgent(plugins=plugins)
        await agent.initialize()

        ctx = {
            "memory_port": FakeMemory(),
            "device_port": FakeDevice(),
        }

        result = await agent.handle(
            intent_text="把客厅灯打开",
            user_id=["u1"],
            memory_domain="home",
            run_id="r1",
            ctx=ctx,
            agent_domain="home"  # 显式指定
        )

        assert result.status == "success"
        assert result.plan is not None
        assert any(a.name == "turn_on" for a in result.plan.actions)

    @pytest.mark.asyncio
    async def test_agent_handle_office_domain(self):
        """测试通过ComposableAgent处理办公请求"""
        plugins = [HomeDomainPlugin(), OfficeDomainPlugin()]
        agent = ComposableAgent(plugins=plugins)
        await agent.initialize()

        ctx = {
            "memory_port": FakeMemory(),
            "device_port": FakeDevice(),
        }

        result = await agent.handle(
            intent_text="打开会议室投影仪",
            user_id=["u1"],
            memory_domain="office",
            run_id="r1",
            ctx=ctx,
            agent_domain="office"  # 显式指定
        )

        assert result.status == "success"
        assert result.plan is not None

    @pytest.mark.asyncio
    async def test_agent_default_domain_fallback(self):
        """测试默认领域兜底"""
        plugins = [HomeDomainPlugin(), OfficeDomainPlugin()]
        agent = ComposableAgent(plugins=plugins, default_domain="home")
        await agent.initialize()

        ctx = {
            "memory_port": FakeMemory(),
            "device_port": FakeDevice(),
        }

        # 不指定agent_domain，应使用default_domain="home"
        result = await agent.handle(
            intent_text="打开灯",
            user_id=["u1"],
            memory_domain="home",
            run_id="r1",
            ctx=ctx
        )

        assert result.status == "success"

    def test_agent_metadata(self):
        """测试Agent元数据"""
        plugins = [HomeDomainPlugin(), OfficeDomainPlugin()]
        agent = ComposableAgent(plugins=plugins, default_domain="home")

        metadata = agent.get_metadata()

        assert metadata["default_domain"] == "home"
        assert metadata["total_domains"] == 0  # 尚未initialize
        assert len(metadata["plugins"]) == 2
