"""Composable Agent - 可组合的多领域智能体"""

from __future__ import annotations

from typing import Dict, Any, List, Optional

from .domain_plugin import DomainPlugin
from ..state_machine import run as state_machine_run
from ...domain.models import ControlResult


class ComposableAgent:
    """可组合Agent - 支持多领域插件动态路由

    核心职责：
    1. 注册管理多个DomainPlugin
    2. 根据intent或显式domain参数选择插件
    3. 调用选中插件的钩子（pre/post处理）
    4. 委托给state_machine执行核心逻辑

    使用示例：
        >>> from modules.control_agent.application.multi_agent.plugins import HomeDomainPlugin, OfficeDomainPlugin
        >>> agent = ComposableAgent(plugins=[
        ...     HomeDomainPlugin(),
        ...     OfficeDomainPlugin()
        ... ])
        >>> await agent.initialize()
        >>> result = await agent.handle(
        ...     intent_text="把客厅灯打开",
        ...     user_id=["u1"],
        ...     memory_domain="home",
        ...     run_id="r1",
        ...     ctx={...}
        ... )
    """

    def __init__(self, plugins: List[DomainPlugin], default_domain: str = "home"):
        """初始化ComposableAgent

        Args:
            plugins: 领域插件列表
            default_domain: 默认领域（当无法判断时使用）
        """
        self.plugins = plugins
        self.default_domain = default_domain
        self._plugin_map: Dict[str, DomainPlugin] = {}

    async def initialize(self):
        """初始化所有插件（建立domain → plugin映射）"""
        for plugin in self.plugins:
            self._plugin_map[plugin.domain] = plugin
            # 可选：调用plugin.initialize()如果有初始化逻辑

    def get_plugin(self, domain: str) -> Optional[DomainPlugin]:
        """根据domain获取插件

        Args:
            domain: 领域标识

        Returns:
            对应的DomainPlugin，如果不存在返回None
        """
        return self._plugin_map.get(domain)

    def select_plugin(
        self,
        intent: Optional[str] = None,
        explicit_domain: Optional[str] = None
    ) -> DomainPlugin:
        """选择合适的插件

        Args:
            intent: Intent字符串（可选）
            explicit_domain: 显式指定的domain（优先级最高）

        Returns:
            选中的DomainPlugin

        选择策略：
        1. 如果有explicit_domain，直接返回对应插件
        2. 否则，遍历所有插件调用can_handle(intent)
        3. 如果都不匹配，返回default_domain插件
        """
        # 1. 显式domain优先
        if explicit_domain and explicit_domain in self._plugin_map:
            return self._plugin_map[explicit_domain]

        # 2. 基于intent自动选择
        if intent:
            for plugin in self.plugins:
                if plugin.can_handle(intent):
                    return plugin

        # 3. 默认domain兜底
        return self._plugin_map.get(
            self.default_domain,
            self.plugins[0] if self.plugins else None  # 最后的fallback
        )

    async def handle(
        self,
        intent_text: str,
        user_id: List[str],
        memory_domain: Optional[str],
        run_id: Optional[str],
        ctx: Dict[str, Any],
        agent_domain: Optional[str] = None
    ) -> ControlResult:
        """处理用户请求（ComposableAgent的主入口）

        Args:
            intent_text: 用户输入文本
            user_id: 用户ID列表
            memory_domain: 记忆域（用于检索）
            run_id: 运行ID（用于会话隔离）
            ctx: 上下文（memory_port/device_port/router等）
            agent_domain: 显式指定的agent领域（可选）

        Returns:
            ControlResult

        流程：
        1. 选择插件（基于agent_domain或自动检测）
        2. 调用插件的pre_process钩子
        3. 设置session["agent_domain"]
        4. 调用state_machine.run执行核心逻辑
        5. 调用插件的post_process钩子
        """
        # 构建session
        session = {
            "user_id": user_id,
            "memory_domain": memory_domain,
            "run_id": run_id,
            "intent_text": intent_text,
            "agent_domain": agent_domain or self.default_domain  # 先设置默认值
        }

        # 1. 选择插件（先快速选择，后面可能会调整）
        plugin = self.select_plugin(
            intent=None,  # 第一阶段不做intent分析，仅用显式domain
            explicit_domain=agent_domain
        )

        # 边界检查：如果没有可用插件，返回失败
        if plugin is None:
            return ControlResult(
                status="failed",
                plan=None,
                execution_results=[],
                confirmation_request=None,
                error=f"无可用插件处理请求（插件列表为空或未找到匹配的domain）"
            )

        # 2. 预处理钩子（插件可修改ctx）
        ctx = await plugin.pre_process(session, ctx)

        # 3. 更新session中的agent_domain（确保传递给state_machine）
        session["agent_domain"] = plugin.domain

        # 4. 调用state_machine执行核心逻辑
        result = await state_machine_run(session, ctx)

        # 5. 后处理钩子（插件可修改result）
        result = await plugin.post_process(result, session)

        return result

    def list_domains(self) -> List[str]:
        """列出所有已注册的领域

        Returns:
            领域标识列表
        """
        return list(self._plugin_map.keys())

    def get_metadata(self) -> Dict[str, Any]:
        """获取ComposableAgent元数据

        Returns:
            包含所有插件信息的字典
        """
        return {
            "default_domain": self.default_domain,
            "plugins": [plugin.get_metadata() for plugin in self.plugins],
            "total_domains": len(self._plugin_map)
        }
