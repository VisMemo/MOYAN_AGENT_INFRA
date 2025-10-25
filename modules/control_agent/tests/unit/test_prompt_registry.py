"""Prompt管理层单元测试"""

from __future__ import annotations

import pytest

from control_agent.prompts import (
    get_registry,
    reset_registry,
    PromptTemplate,
)


class TestPromptRegistry:
    """测试Prompt注册表基础功能"""

    def setup_method(self):
        """每个测试前重置注册表"""
        reset_registry()

    def test_registry_singleton(self):
        """测试单例模式"""
        registry1 = get_registry()
        registry2 = get_registry()
        assert registry1 is registry2, "注册表应该是单例"

    def test_load_base_prompts(self):
        """测试加载基础Prompt"""
        registry = get_registry()

        # 验证基础Prompt已加载
        system_prompt = registry.get("base.system")
        assert system_prompt is not None
        assert system_prompt.name == "通用系统提示"
        assert "智能助手" in system_prompt.template

        reasoning_prompt = registry.get("base.reasoning")
        assert reasoning_prompt is not None
        assert "ReAct" in reasoning_prompt.template

    def test_load_domain_prompts(self):
        """测试加载领域Prompt"""
        registry = get_registry()

        # 家居领域
        home_prompt = registry.get("home.intent")
        assert home_prompt is not None
        assert home_prompt.domain == "home"
        assert "客厅" in home_prompt.template

        # 办公领域
        office_prompt = registry.get("office.intent")
        assert office_prompt is not None
        assert office_prompt.domain == "office"
        assert "会议室" in office_prompt.template

        # 健康领域
        health_prompt = registry.get("health.intent")
        assert health_prompt is not None
        assert health_prompt.domain == "health"
        assert "血压" in health_prompt.template

    def test_prompt_not_found(self):
        """测试不存在的Prompt"""
        registry = get_registry()

        with pytest.raises(KeyError, match="Prompt not found"):
            registry.get("nonexistent.prompt")

    def test_render_prompt(self):
        """测试Prompt渲染"""
        registry = get_registry()

        # 渲染系统Prompt
        rendered = registry.render(
            "base.system",
            workflow_description="测试工作流",
            tools_description="测试工具",
            domain_knowledge="测试领域知识"
        )

        assert "测试工作流" in rendered
        assert "测试工具" in rendered
        assert "测试领域知识" in rendered

    def test_render_with_missing_variables(self):
        """测试渲染时缺少变量（应该用空字符串填充）"""
        registry = get_registry()

        # 只提供部分变量
        rendered = registry.render(
            "base.system",
            workflow_description="测试"
        )

        # 应该成功渲染，缺失变量用空字符串填充
        assert "测试" in rendered

    def test_get_entities(self):
        """测试获取领域实体"""
        registry = get_registry()

        # 获取家居领域的房间实体
        rooms = registry.get_entities("home", "rooms")
        assert len(rooms) > 0
        assert any(r["id"] == "living_room" for r in rooms)
        assert any(r["name"] == "客厅" for r in rooms)

        # 获取家居领域的设备实体
        devices = registry.get_entities("home", "devices")
        assert len(devices) > 0
        assert any(d["id"] == "light" for d in devices)
        assert any(d["name"] == "灯" for d in devices)

        # 获取办公领域的空间实体
        spaces = registry.get_entities("office", "spaces")
        assert len(spaces) > 0
        assert any(s["id"] == "meeting_room" for s in spaces)

        # 获取不存在的实体类型
        empty = registry.get_entities("home", "nonexistent")
        assert empty == []

    def test_get_entities_nonexistent_domain(self):
        """测试获取不存在领域的实体"""
        registry = get_registry()

        entities = registry.get_entities("nonexistent", "rooms")
        assert entities == []

    def test_get_risk_patterns(self):
        """测试获取风险评估模式"""
        registry = get_registry()

        # 家居领域的风险模式
        home_risk = registry.get_risk_patterns("home")
        assert "high_risk_devices" in home_risk
        assert "lock" in home_risk["high_risk_devices"]
        assert "confirmation_required" in home_risk

        # 办公领域的风险模式
        office_risk = registry.get_risk_patterns("office")
        assert "high_risk_devices" in office_risk
        assert "access_control" in office_risk["high_risk_devices"]

        # 健康领域的风险模式
        health_risk = registry.get_risk_patterns("health")
        assert "abnormal_values" in health_risk

        # 不存在的领域
        empty_risk = registry.get_risk_patterns("nonexistent")
        assert empty_risk == {}

    def test_list_prompts(self):
        """测试列出所有Prompt"""
        registry = get_registry()

        # 列出所有Prompt
        all_prompts = registry.list_prompts()
        assert len(all_prompts) >= 5  # base.system, base.reasoning, home.intent, office.intent, health.intent

        # 列出特定领域的Prompt
        home_prompts = registry.list_prompts(domain="home")
        assert "home.intent" in home_prompts
        assert "base.system" not in home_prompts

        office_prompts = registry.list_prompts(domain="office")
        assert "office.intent" in office_prompts

    def test_prompt_metadata(self):
        """测试Prompt元数据"""
        registry = get_registry()

        home_prompt = registry.get("home.intent")
        assert home_prompt.version == "1.0"
        assert home_prompt.metadata is not None
        assert home_prompt.metadata.get("category") == "domain"
        assert home_prompt.metadata.get("domain") == "home"
        assert home_prompt.metadata.get("language") == "zh-CN"


class TestPromptTemplate:
    """测试PromptTemplate类"""

    def test_render_basic(self):
        """测试基础渲染"""
        template = PromptTemplate(
            version="1.0",
            name="test",
            template="Hello {name}, you are {age} years old.",
            variables=["name", "age"]
        )

        rendered = template.render(name="Alice", age=25)
        assert rendered == "Hello Alice, you are 25 years old."

    def test_render_with_missing_variable(self):
        """测试缺少变量时的渲染（应该用空字符串）"""
        template = PromptTemplate(
            version="1.0",
            name="test",
            template="Hello {name}",
            variables=["name"]
        )

        # 不提供任何变量
        rendered = template.render()
        assert rendered == "Hello "

    def test_template_with_entities(self):
        """测试带实体的模板"""
        template = PromptTemplate(
            version="1.0",
            name="test",
            template="Test",
            entities={
                "items": [
                    {"id": "item1", "name": "Item 1"},
                    {"id": "item2", "name": "Item 2"}
                ]
            }
        )

        assert template.entities is not None
        assert len(template.entities["items"]) == 2


class TestMultiDomainScenarios:
    """测试多领域场景"""

    def setup_method(self):
        reset_registry()

    def test_home_domain_entities(self):
        """测试家居领域实体的完整性"""
        registry = get_registry()

        # 验证房间完整性
        rooms = registry.get_entities("home", "rooms")
        room_ids = {r["id"] for r in rooms}
        assert "living_room" in room_ids
        assert "bedroom" in room_ids
        assert "kitchen" in room_ids

        # 验证设备完整性
        devices = registry.get_entities("home", "devices")
        device_ids = {d["id"] for d in devices}
        assert "light" in device_ids
        assert "ac" in device_ids
        assert "lock" in device_ids

        # 验证高风险设备标记
        lock_device = next(d for d in devices if d["id"] == "lock")
        assert lock_device.get("risk_level") == "high"

    def test_office_domain_entities(self):
        """测试办公领域实体的完整性"""
        registry = get_registry()

        spaces = registry.get_entities("office", "spaces")
        space_ids = {s["id"] for s in spaces}
        assert "meeting_room" in space_ids
        assert "desk" in space_ids

        devices = registry.get_entities("office", "devices")
        device_ids = {d["id"] for d in devices}
        assert "projector" in device_ids
        assert "printer" in device_ids
        assert "access_control" in device_ids

    def test_health_domain_entities(self):
        """测试健康领域实体的完整性"""
        registry = get_registry()

        metrics = registry.get_entities("health", "metrics")
        metric_ids = {m["id"] for m in metrics}
        assert "blood_pressure" in metric_ids
        assert "heart_rate" in metric_ids
        assert "blood_glucose" in metric_ids

        devices = registry.get_entities("health", "devices")
        device_ids = {d["id"] for d in devices}
        assert "blood_pressure_monitor" in device_ids
        assert "glucose_meter" in device_ids

    def test_cross_domain_isolation(self):
        """测试领域间的隔离性"""
        registry = get_registry()

        # 家居领域不应有办公实体
        home_devices = registry.get_entities("home", "devices")
        home_device_ids = {d["id"] for d in home_devices}
        assert "projector" not in home_device_ids
        assert "printer" not in home_device_ids

        # 办公领域不应有家居实体
        office_devices = registry.get_entities("office", "devices")
        office_device_ids = {d["id"] for d in office_devices}
        assert "curtain" not in office_device_ids
        assert "humidifier" not in office_device_ids
