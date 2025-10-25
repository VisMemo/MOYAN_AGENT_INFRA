from __future__ import annotations

"""导入烟雾测试（modules 布局 + 绝对导入）。"""


def test_top_level_exports_importable() -> None:
    from control_agent import (  # noqa: F401
        ControlService,
        ExecutionPlan,
        Action,
        ControlResult,
        ConfirmationRequest,
        ConfirmationResponse,
        RiskAssessment,
        MemoryPort,
        DevicePort,
    )


def test_api_schemas_importable() -> None:
    from control_agent.api.schemas import ControlRequest  # noqa: F401


def test_api_server_create_app_symbol_exists() -> None:
    from control_agent.api.server import create_app  # noqa: F401
