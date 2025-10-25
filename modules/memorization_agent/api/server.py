from __future__ import annotations

"""
Minimal HTTP server for Memorization Agent ops:
- /health: returns static OK and basic env info
- /metrics_prom: returns Prometheus text from agent metrics

Note: This server does not run the pipeline; use scripts/watch_and_run.py for processing.
"""

from typing import Any, Dict
from fastapi import FastAPI, HTTPException
from fastapi.responses import PlainTextResponse

from modules.memorization_agent.application.metrics import metrics_text
from modules.memorization_agent.application import runtime_config as rtconf


app = FastAPI(title="Memorization Agent Ops")


@app.get("/health")
async def health() -> Dict[str, Any]:
    return {"status": "ok", "agent": "memorization", "version": "v0"}


@app.get("/metrics_prom")
async def metrics_prom():
    return PlainTextResponse(metrics_text())


@app.get("/config/co_occurs")
async def get_co_occurs() -> Dict[str, Any]:
    return rtconf.as_dict()


@app.post("/config/co_occurs")
async def set_co_occurs(body: Dict[str, Any]):
    co = (body.get("co_occurs") or {}) if isinstance(body, dict) else {}
    try:
        rtconf.set_cooccurs_override(
            time_window_s=co.get("time_window_s"),
            entity_overlap_only=co.get("entity_overlap_only"),
            max_pairs_per_clip=co.get("max_pairs_per_clip"),
        )
        return rtconf.as_dict()
    except Exception as e:
        raise HTTPException(status_code=400, detail=str(e))


def main():
    import uvicorn

    uvicorn.run(app, host="0.0.0.0", port=8081)


if __name__ == "__main__":
    main()
