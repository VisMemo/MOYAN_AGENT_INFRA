from __future__ import annotations

"""HTTP API entry for Control Agent (skeleton).

Routes (to be wired in Phase 2):
- POST /control.handle
- POST /control.confirmation_response
- GET /health
- GET /metrics_prom

Note: FastAPI is imported lazily inside `create_app` to avoid import-time
dependency for environments without fastapi installed during skeleton phase.
"""

from typing import Any, Dict


def create_app() -> Any:  # noqa: ANN401 - framework object type depends on FastAPI
    try:
        from fastapi import FastAPI
    except Exception as e:  # noqa: BLE001
        raise ImportError(
            "FastAPI is required to create the Control Agent API app. "
            "Install fastapi to enable API serving."
        ) from e

    app = FastAPI(title="MOYAN Control Agent")

    @app.get("/health")
    async def health() -> Dict[str, str]:  # pragma: no cover - trivial endpoint
        return {"status": "ok"}

    # Route placeholders — real handlers will be added in Phase 2
    # @app.post("/control.handle")
    # async def control_handle(req: ControlRequest) -> ControlResult:
    #     ...

    # @app.post("/control.confirmation_response")
    # async def confirmation_response(resp: ConfirmationResponse) -> Dict[str, str]:
    #     ...

    # @app.get("/metrics_prom")
    # async def metrics_prom() -> PlainTextResponse:
    #     ...

    return app

