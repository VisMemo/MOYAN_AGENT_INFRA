"""Office Domain Plugin - 办公领域插件"""

from __future__ import annotations

from typing import Dict, Any

from ..domain_plugin import DomainPlugin
from ....prompts import get_registry


class OfficeDomainPlugin(DomainPlugin):
    """办公领域插件

    职责：
    - 提供办公领域标识（"office"）
    - 判断intent是否属于办公领域
    - 可选的预处理/后处理逻辑
    """

    @property
    def domain(self) -> str:
        """返回领域标识"""
        return "office"

    @property
    def description(self) -> str:
        """返回领域描述"""
        return "Office Automation - 办公自动化领域"

    def can_handle(self, intent: str) -> bool:
        """判断是否能处理该intent

        Args:
            intent: Intent字符串（如 "turn_on_projector", "print_document"）

        Returns:
            True if this is an office automation intent

        判断策略：
        - 检查intent中是否包含办公领域的典型设备ID
        - 如projector, printer, conference_system, access_control
        """
        # 从PromptRegistry获取办公领域设备列表
        registry = get_registry()
        devices = registry.get_entities(self.domain, "devices")
        office_device_ids = {d.get("id") for d in devices}

        # 检查intent中是否包含任何办公设备ID
        for device_id in office_device_ids:
            if device_id in intent:
                return True

        # 特殊情况：包含"office"/"meeting"/"print"等办公关键词
        office_keywords = ["office", "meeting", "projector", "printer", "conference", "access_control"]
        return any(kw in intent.lower() for kw in office_keywords)

    async def pre_process(self, session: Dict[str, Any], ctx: Dict[str, Any]) -> Dict[str, Any]:
        """预处理钩子（可添加办公特有的上下文）

        Args:
            session: 会话信息
            ctx: 上下文

        Returns:
            修改后的ctx

        示例扩展：
        - 添加会议室预订信息
        - 添加办公特定的risk_policy
        """
        # 可选：为办公领域添加特定的risk_policy
        if "risk_policy" not in ctx:
            registry = get_registry()
            risk_patterns = registry.get_risk_patterns(self.domain)
            ctx["risk_policy"] = {
                "security_devices_pattern": risk_patterns.get("high_risk_devices", "access_control|door")
            }

        return ctx

    async def post_process(self, result: Any, session: Dict[str, Any]) -> Any:
        """后处理钩子（可添加办公特有的结果处理）

        Args:
            result: 执行结果（ControlResult）
            session: 会话信息

        Returns:
            修改后的result

        示例扩展：
        - 添加会议室使用记录
        - 添加设备使用统计
        """
        # 当前仅返回原结果，后续可扩展
        return result

    def get_metadata(self) -> Dict[str, Any]:
        """获取插件元数据

        Returns:
            包含version、capabilities等信息的字典
        """
        registry = get_registry()
        devices = registry.get_entities(self.domain, "devices")

        return {
            "domain": self.domain,
            "description": self.description,
            "version": "1.0",
            "capabilities": {
                "supported_devices": len(devices),
                "device_types": [d.get("id") for d in devices],
                "has_meeting_booking": False,  # 后续扩展
                "has_access_control": True
            }
        }
