import asyncio
import json
import os
import time
import urllib.error
import urllib.request

from modules.memory.api.server import create_service
from modules.memory.retrieval import retrieval
from modules.memory.session_write import session_write

TENANT_ID = os.getenv("MEM_TENANT_ID", "local_tenant")
USER_TOKEN = os.getenv("MEM_USER_TOKEN", "u:local_tenant")
MEMORY_DOMAIN = os.getenv("MEM_MEMORY_DOMAIN", "dialog")

LLM_PROVIDER = "openrouter"
LLM_API_KEY = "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"
DEEPSEEK_MODEL = "openai/gpt-oss-120b"
DEEPSEEK_API_BASE = "https://openrouter.ai/api/v1"

QDRANT_HOST = "127.0.0.1"
QDRANT_PORT = 6333
QDRANT_API_KEY = ""

NEO4J_URI = "bolt://127.0.0.1:7687"
NEO4J_USER = "neo4j"
NEO4J_PASSWORD = "zhaoxiang973100"


def _load_memory_config():
    try:
        import yaml
    except Exception:
        return {}
    base = os.path.abspath(
        os.path.join(
            os.path.dirname(__file__),
            "..",
            "MOYAN_AGENT_INFRA",
            "modules",
            "memory",
            "config",
            "memory.config.yaml",
        )
    )
    if not os.path.exists(base):
        return {}
    raw = open(base, "r", encoding="utf-8").read()
    raw = os.path.expandvars(raw)
    return yaml.safe_load(raw) or {}


def _qdrant_plan_from_config(cfg):
    mem = cfg.get("memory", {}) or {}
    vs = mem.get("vector_store", {}) or {}
    cols = (vs.get("collections", {}) or {})
    emb = vs.get("embedding", {}) or {}
    plan = []
    plan.append({"name": cols.get("text", "memory_text"), "dim": int(emb.get("dim", 768))})
    img = (emb.get("image", {}) or {})
    plan.append({"name": cols.get("image", "memory_image"), "dim": int(img.get("dim", 512))})
    aud = (emb.get("audio", {}) or {})
    plan.append({"name": cols.get("audio", "memory_audio"), "dim": int(aud.get("dim", 192))})
    plan.append({"name": cols.get("clip_image", "memory_clip_image"), "dim": int(img.get("dim", 512))})
    plan.append({"name": cols.get("face", "memory_face"), "dim": int(img.get("dim", 512))})
    return plan


def _qdrant_put_collection(host: str, port: int, name: str, dim: int) -> None:
    url = f"http://{host}:{port}/collections/{name}"
    payload = json.dumps({"vectors": {"size": dim, "distance": "Cosine"}}).encode("utf-8")
    req = urllib.request.Request(
        url,
        method="PUT",
        data=payload,
        headers={"Content-Type": "application/json"},
    )
    if QDRANT_API_KEY:
        req.add_header("api-key", QDRANT_API_KEY)
    try:
        with urllib.request.urlopen(req, timeout=5.0) as resp:
            resp.read()
    except urllib.error.HTTPError as exc:
        if exc.code in {409, 400}:
            return
        raise


def ensure_qdrant_collections() -> None:
    cfg = _load_memory_config()
    plan = _qdrant_plan_from_config(cfg) if cfg else [
        {"name": "memory_text", "dim": 1536},
        {"name": "memory_image", "dim": 512},
        {"name": "memory_audio", "dim": 192},
        {"name": "memory_clip_image", "dim": 512},
        {"name": "memory_face", "dim": 512},
    ]
    for item in plan:
        _qdrant_put_collection(QDRANT_HOST, QDRANT_PORT, item["name"], item["dim"])


def write_smoke_config() -> str | None:
    cfg = _load_memory_config()
    if not cfg:
        return None
    mem = cfg.setdefault("memory", {})
    llm = mem.setdefault("llm", {})
    for key in ("extract", "qa", "judge", "text"):
        node = llm.setdefault(key, {})
        node["provider"] = LLM_PROVIDER
        node["model"] = DEEPSEEK_MODEL
    mm = llm.setdefault("multimodal", {})
    mm["provider"] = LLM_PROVIDER
    mm["model"] = DEEPSEEK_MODEL
    mm["required"] = False
    vs = mem.setdefault("vector_store", {})
    emb = vs.setdefault("embedding", {})
    emb["provider"] = "openai"
    emb["model"] = emb.get("model") or "text-embedding-3-small"
    emb["api_base"] = DEEPSEEK_API_BASE
    emb["api_key"] = LLM_API_KEY

    out_path = os.path.abspath(
        os.path.join(
            os.path.dirname(__file__),
            "..",
            "MOYAN_AGENT_INFRA",
            "modules",
            "memory",
            "config",
            "memory.config.smoke.yaml",
        )
    )
    try:
        import yaml

        payload = yaml.safe_dump(cfg, allow_unicode=False, sort_keys=False)
        with open(out_path, "w", encoding="utf-8") as f:
            f.write(payload)
    except Exception:
        return None
    return out_path


async def _run() -> None:
    os.environ["NEO4J_URI"] = NEO4J_URI
    os.environ["NEO4J_USER"] = NEO4J_USER
    os.environ["NEO4J_PASSWORD"] = NEO4J_PASSWORD

    if LLM_PROVIDER and LLM_PROVIDER != "openrouter":
        os.environ["LLM_PROVIDER"] = LLM_PROVIDER
    if LLM_API_KEY and LLM_API_KEY != "PASTE_YOUR_LLM_KEY_HERE":
        os.environ["LLM_BASE_URL"] = DEEPSEEK_API_BASE
        os.environ["LLM_API_KEY"] = LLM_API_KEY
        os.environ["LLM_MODEL"] = DEEPSEEK_MODEL
        os.environ["OPENAI_API_BASE"] = DEEPSEEK_API_BASE
        os.environ["OPENAI_API_KEY"] = LLM_API_KEY

    ensure_qdrant_collections()
    cfg_path = write_smoke_config()
    if cfg_path:
        os.environ["MEMORY_CONFIG_PROFILE"] = "smoke"
    svc = create_service()

    conv_id = f"smoke-{int(time.time())}"
    messages = [
        {"role": "user", "content": "I want to know the course price."},
        {"role": "assistant", "content": "The course fee is 8800 RMB, early-bird 7800 RMB."},
        {"role": "user", "content": "Is there a certificate?"},
        {"role": "assistant", "content": "Yes, you get a certificate after passing the exam."},
    ]

    print("== ingest ==")
    res_add = await session_write(
        svc,
        tenant_id=TENANT_ID,
        user_tokens=[USER_TOKEN],
        session_id=conv_id,
        turns=messages,
        memory_domain=MEMORY_DOMAIN,
        llm_policy="require",
        extract=True,
    )
    print(res_add)

    print("== retrieval ==")
    query = "How much is the course fee?"
    result = await retrieval(
        svc,
        tenant_id=TENANT_ID,
        user_tokens=[USER_TOKEN],
        query=query,
        strategy="dialog_v2",
        topk=10,
        memory_domain=MEMORY_DOMAIN,
        run_id=conv_id,
        backend="tkg",
        tkg_explain=True,
    )
    print(result)
    for item in result.get("evidence_details") or []:
        text = str(item.get("text") or "").strip()
        score = float(item.get("score") or 0.0)
        if text:
            print(f"[{score:.2f}] {text}")


if __name__ == "__main__":
    asyncio.run(_run())
