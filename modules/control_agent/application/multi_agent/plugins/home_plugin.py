"""Home Domain Plugin - 家居领域插件"""

from __future__ import annotations

from typing import Dict, Any

from ..domain_plugin import DomainPlugin
from ....prompts import get_registry


class HomeDomainPlugin(DomainPlugin):
    """家居领域插件

    职责：
    - 提供家居领域标识（"home"）
    - 判断intent是否属于家居领域
    - 可选的预处理/后处理逻辑
    """

    @property
    def domain(self) -> str:
        """返回领域标识"""
        return "home"

    @property
    def description(self) -> str:
        """返回领域描述"""
        return "Smart Home Control - 智能家居控制领域"

    def can_handle(self, intent: str) -> bool:
        """判断是否能处理该intent

        Args:
            intent: Intent字符串（如 "turn_on_light", "lock_door"）

        Returns:
            True if this is a home automation intent

        判断策略：
        - 检查intent中是否包含家居领域的典型设备ID
        - 如light, ac, curtain, lock, tv, speaker, humidifier, vacuum
        """
        # 从PromptRegistry获取家居领域设备列表
        registry = get_registry()
        devices = registry.get_entities(self.domain, "devices")
        home_device_ids = {d.get("id") for d in devices}

        # 检查intent中是否包含任何家居设备ID
        for device_id in home_device_ids:
            if device_id in intent:
                return True

        # 特殊情况：包含"light"/"lock"/"home"等家居关键词
        home_keywords = ["light", "lock", "home", "door", "window", "ac", "tv"]
        return any(kw in intent.lower() for kw in home_keywords)

    async def pre_process(self, session: Dict[str, Any], ctx: Dict[str, Any]) -> Dict[str, Any]:
        """预处理钩子（可添加家居特有的上下文）

        Args:
            session: 会话信息
            ctx: 上下文

        Returns:
            修改后的ctx

        示例扩展：
        - 添加设备状态缓存
        - 添加家居特定的risk_policy
        """
        # 可选：为家居领域添加特定的risk_policy
        if "risk_policy" not in ctx:
            registry = get_registry()
            risk_patterns = registry.get_risk_patterns(self.domain)
            ctx["risk_policy"] = {
                "security_devices_pattern": risk_patterns.get("high_risk_devices", "lock|door|alarm")
            }

        return ctx

    async def post_process(self, result: Any, session: Dict[str, Any]) -> Any:
        """后处理钩子（可添加家居特有的结果处理）

        Args:
            result: 执行结果（ControlResult）
            session: 会话信息

        Returns:
            修改后的result

        示例扩展：
        - 添加设备状态更新建议
        - 添加场景联动提示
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
                "has_scene_support": False,  # 后续扩展
                "has_automation_support": False  # 后续扩展
            }
        }
