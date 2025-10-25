"""Domain Plugin抽象 - 领域插件接口定义"""

from __future__ import annotations

from abc import ABC, abstractmethod
from typing import Dict, Any, List, Optional


class DomainPlugin(ABC):
    """领域插件抽象基类

    每个领域（home/office/health）实现自己的插件，提供：
    - 领域标识
    - 可处理的intent模式
    - 可选的预处理/后处理钩子
    """

    @property
    @abstractmethod
    def domain(self) -> str:
        """领域标识（如 "home", "office", "health"）"""
        pass

    @property
    def description(self) -> str:
        """领域描述（可选）"""
        return f"{self.domain} domain plugin"

    def can_handle(self, intent: str) -> bool:
        """判断是否能处理该intent

        Args:
            intent: Intent字符串（如 "turn_on_light", "measure_blood_pressure"）

        Returns:
            True if this plugin can handle the intent

        默认实现：检查intent是否包含该领域的典型设备/动作
        子类可覆盖以实现更复杂的逻辑
        """
        return True  # 默认全接受，子类可覆盖

    async def pre_process(self, session: Dict[str, Any], ctx: Dict[str, Any]) -> Dict[str, Any]:
        """预处理钩子（在intent识别前调用）

        Args:
            session: 会话信息
            ctx: 上下文

        Returns:
            修改后的ctx（或原样返回）
        """
        return ctx

    async def post_process(self, result: Any, session: Dict[str, Any]) -> Any:
        """后处理钩子（在执行完成后调用）

        Args:
            result: 执行结果（ControlResult）
            session: 会话信息

        Returns:
            修改后的result（或原样返回）
        """
        return result

    def get_metadata(self) -> Dict[str, Any]:
        """获取插件元数据（用于注册表、监控等）

        Returns:
            包含version、capabilities等信息的字典
        """
        return {
            "domain": self.domain,
            "description": self.description,
            "version": "1.0"
        }

    async def tail_injection(self, session: Dict[str, Any], ctx: Dict[str, Any]) -> List[Dict[str, Any]]:
        """Tail-only injections for context assembly.

        插件可通过该方法返回追加到 Tail 的若干系统提示（system messages）。
        严禁修改 Prefix；如返回带有 meta.segment == 'prefix' 的内容，构建器将忽略。
        默认返回空列表。
        """
        return []
