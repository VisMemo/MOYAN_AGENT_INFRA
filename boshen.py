from modules.memorization_agent.application.config import load_memorization_config
from modules.memorization_agent.application.services.routing import build_routing_context
cfg = load_memorization_config()
rctx = build_routing_context(cfg, "/home/boshenzh/Projects/MOYAN_AGENT_INFRA/demo/data/Jian.mp4")
print("config.enable_diarization =", cfg.get("pipeline", {}).get("enable_diarization"))
print("routing_ctx.enable_diarization =", rctx.as_dict().get("enable_diarization"))