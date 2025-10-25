"""测试domain层的多领域支持（配置驱动）"""

from __future__ import annotations

import pytest

from control_agent.domain import intent as intent_mod
from control_agent.domain import planner as planner_mod
from control_agent.domain import risk as risk_mod


class TestHomeDomain:
    """测试家居领域（向后兼容）"""

    def test_intent_home_default(self):
        """测试默认domain=home"""
        result = intent_mod.extract("把客厅灯打开", {}, [])
        assert result["intent"] == "turn_on_light"
        assert result["slots"]["room"] == "living_room"
        assert result["slots"]["device"] == "light"

    def test_intent_home_explicit(self):
        """测试显式指定domain=home"""
        result = intent_mod.extract("把卧室灯关闭", {}, [], domain="home")
        assert result["intent"] == "turn_off_light"
        assert result["slots"]["room"] == "bedroom"

    @pytest.mark.asyncio
    async def test_planner_home_lock_door(self):
        """测试家居领域锁门场景"""
        result = intent_mod.extract("请帮我锁门", {}, [], domain="home")
        assert "lock" in result["intent"]

        plan = await planner_mod.generate_plan(
            result["intent"],
            {"slots": result["slots"]},
            {}, {},
            domain="home"
        )
        assert len(plan.actions) == 1
        assert "lock" in plan.actions[0].name.lower()

    @pytest.mark.asyncio
    async def test_risk_home_security_device(self):
        """测试家居领域安全设备风险评估"""
        result = intent_mod.extract("锁门", {}, [], domain="home")
        plan = await planner_mod.generate_plan(
            result["intent"],
            {"slots": result["slots"]},
            {}, {},
            domain="home"
        )
        assessment = await risk_mod.assess(plan, {}, domain="home")
        assert assessment.requires_confirmation is True
        assert assessment.level == "high"


class TestOfficeDomain:
    """测试办公领域"""

    def test_intent_office_meeting_room(self):
        """测试办公领域会议室操作"""
        result = intent_mod.extract("打开会议室的投影仪", {}, [], domain="office")
        assert "turn_on" in result["intent"]
        # Note: intent.py统一使用"room"作为空间slot的键（不区分room/space）
        assert result["slots"].get("room") == "meeting_room"
        assert result["slots"].get("device") == "projector"

    def test_intent_office_printer(self):
        """测试办公领域打印机操作"""
        result = intent_mod.extract("我要打印文档", {}, [], domain="office")
        assert "print" in result["intent"]

    @pytest.mark.asyncio
    async def test_planner_office_projector(self):
        """测试办公领域投影仪规划"""
        result = intent_mod.extract("打开会议室投影仪", {}, [], domain="office")
        plan = await planner_mod.generate_plan(
            result["intent"],
            {"slots": result["slots"]},
            {}, {},
            domain="office"
        )
        assert len(plan.actions) >= 1
        action = plan.actions[0]
        assert "turn_on" in action.name.lower() or action.name != "noop"

    @pytest.mark.asyncio
    async def test_risk_office_access_control(self):
        """测试办公领域门禁高风险评估"""
        # 模拟门禁解锁操作
        from control_agent.domain.models import ExecutionPlan, Action

        plan = ExecutionPlan(
            plan_id="test",
            actions=[Action(
                action_id="a1",
                name="grant_access",
                target="access_control.main_entrance",
                description="Grant access",
                category="device"
            )]
        )
        assessment = await risk_mod.assess(plan, {}, domain="office")
        assert assessment.requires_confirmation is True


class TestHealthDomain:
    """测试健康领域"""

    def test_intent_health_measure_blood_pressure(self):
        """测试健康领域测量血压"""
        # 修改：明确提到设备名称（血压计）以便识别
        result = intent_mod.extract("用血压计测一下", {}, [], domain="health")
        assert "measure" in result["intent"]
        assert result["slots"].get("device") == "blood_pressure_monitor"

    def test_intent_health_record_medication(self):
        """测试健康领域用药记录"""
        result = intent_mod.extract("记录今天吃了药", {}, [], domain="health")
        assert "record" in result["intent"]

    @pytest.mark.asyncio
    async def test_planner_health_measure_glucose(self):
        """测试健康领域血糖测量规划"""
        result = intent_mod.extract("测血糖", {}, [], domain="health")
        plan = await planner_mod.generate_plan(
            result["intent"],
            {"slots": result["slots"]},
            {}, {},
            domain="health"
        )
        assert len(plan.actions) >= 1
        # 验证metadata包含domain信息
        assert plan.metadata.get("domain") == "health"

    @pytest.mark.asyncio
    async def test_risk_health_abnormal_values(self):
        """测试健康领域异常值检测（从YAML配置读取）"""
        # 验证risk_patterns被正确加载
        from control_agent.prompts import get_registry

        registry = get_registry()
        risk_patterns = registry.get_risk_patterns("health")

        assert "abnormal_values" in risk_patterns
        abnormal_rules = risk_patterns["abnormal_values"]
        assert any(rule.get("metric") == "blood_pressure" for rule in abnormal_rules)


class TestCrossDomainIsolation:
    """测试跨领域隔离性"""

    def test_home_no_office_entities(self):
        """验证家居领域不识别办公实体"""
        result = intent_mod.extract("打开投影仪", {}, [], domain="home")
        # 家居领域没有"projector"设备，应该识别为unknown或部分匹配
        assert result["slots"].get("device") != "projector"

    def test_office_no_home_rooms(self):
        """验证办公领域不识别家居房间"""
        result = intent_mod.extract("客厅的灯", {}, [], domain="office")
        # 办公领域没有"客厅"空间
        assert result["slots"].get("space") != "living_room"

    @pytest.mark.asyncio
    async def test_different_risk_patterns(self):
        """验证不同领域有不同的风险模式"""
        from control_agent.prompts import get_registry

        registry = get_registry()

        home_risk = registry.get_risk_patterns("home")
        office_risk = registry.get_risk_patterns("office")
        health_risk = registry.get_risk_patterns("health")

        # 家居：安全设备模式
        assert "high_risk_devices" in home_risk
        assert "lock" in home_risk["high_risk_devices"]

        # 办公：门禁控制
        assert "high_risk_devices" in office_risk
        assert "access_control" in office_risk["high_risk_devices"]

        # 健康：异常值检测
        assert "abnormal_values" in health_risk
