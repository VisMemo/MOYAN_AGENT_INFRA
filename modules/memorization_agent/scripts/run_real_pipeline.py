
import sys
from pathlib import Path

# Add project root to sys.path to allow importing modules
PROJECT_ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(PROJECT_ROOT))

import asyncio
import os
import logging
from modules.memorization_agent.application.orchestrator import Orchestrator, OrchestratorConfig
from modules.memorization_agent.application.pipeline_steps import (
    step_probe, step_slice, step_vision, step_audio, step_fusion,
    step_build_graph, step_semantic_enhance, step_write_memory, step_report
)
from modules.memorization_agent.api.graph_client import GraphApiClient
from modules.memorization_agent.application.llm_provider import M3StyleLLMProvider

import json
import requests

# Force CPU for InsightFace (avoids CUDA issues on RTX 5070)
os.environ.setdefault("INSIGHTFACE_PROVIDERS", "CPUExecutionProvider")

# Configure logging
logging.basicConfig(level=logging.INFO)

# SGLang Configuration
SGLANG_BASE_URL = os.getenv("SGLANG_BASE_URL", "http://localhost:30000")
SGLANG_MODEL = os.getenv("SGLANG_MODEL", "Qwen/Qwen3-VL-2B-Instruct")

class SGLangAdapter:
    """Adapter for SGLang OpenAI-compatible API."""
    
    def __init__(self, base_url: str = SGLANG_BASE_URL, model: str = SGLANG_MODEL):
        self.base_url = base_url.rstrip('/')
        self.model = model
        self.url = f"{self.base_url}/v1/chat/completions"
    
    def generate(self, messages, response_format=None):
        print(f"[SGLangAdapter] Calling {self.url} with {len(messages)} messages")
        
        headers = {"Content-Type": "application/json"}
        payload = {
            "model": self.model,
            "messages": messages,
            "stream": False,
            "max_tokens": 2048,
            "temperature": 0.7,
        }
        if response_format:
            payload["response_format"] = response_format
        
        try:
            resp = requests.post(self.url, headers=headers, json=payload, timeout=120)
            resp.raise_for_status()
            data = resp.json()
            content = data.get("choices", [{}])[0].get("message", {}).get("content", "{}")
            print(f"[SGLangAdapter] Response length: {len(content)} chars")
            return content
        except requests.exceptions.ConnectionError:
            print(f"[SGLangAdapter] ❌ Connection failed - is SGLang server running?")
            print(f"   Start with: ./scripts/start_sglang_5070.sh --use-mirror-non-fp8")
            raise
        except Exception as e:
            print(f"[SGLangAdapter] Error: {e}")
            raise

class MockAdapter:
    """Mock VLM adapter for testing while real VLM is downloading."""
    
    def generate(self, messages, response_format=None):
        import json
        return json.dumps({
            "facts": [
                "A person is speaking in front of a presentation screen.",
                "The speaker explains technical concepts with visual aids.",
                "Multiple topics are covered during the discussion.",
                "The presentation includes demonstrations and examples.",
                "The session concludes with a summary of key points."
            ],
            "semantic_timeline": [
                {"event_type": "introduction", "text": "Speaker introduces the topic", "images": ["0", "1"], "timestamp": 0.0},
                {"event_type": "explanation", "text": "Main concepts are explained", "images": ["2", "3", "4"], "timestamp": 30.0},
                {"event_type": "demonstration", "text": "Visual demonstration shown", "images": ["5", "6"], "timestamp": 60.0},
                {"event_type": "discussion", "text": "Detailed examples provided", "images": ["7", "8"], "timestamp": 120.0},
                {"event_type": "conclusion", "text": "Summary and closing remarks", "images": ["9", "10", "11"], "timestamp": 180.0}
            ],
            "equivalence": [["face_0", "Main Speaker"]]
        })

def check_sglang_server():
    """Check if SGLang server is running."""
    try:
        resp = requests.get(f"{SGLANG_BASE_URL}/health", timeout=5)
        return resp.status_code == 200
    except:
        return False

def wrap_step(name, fn):
    def wrapper(ctx):
        print(f"[Pipeline] Running step: {name}")
        try:
            res = fn(ctx)
            if isinstance(res, dict):
                print(f"[Pipeline] Step {name} finished. Result keys: {list(res.keys())}")
            elif isinstance(res, tuple):
                 print(f"[Pipeline] Step {name} finished. Result tuple length: {len(res)}")
            else:
                print(f"[Pipeline] Step {name} finished. Result type: {type(res)}")
            return res
        except Exception as e:
            print(f"[Pipeline] Step {name} failed: {e}")
            raise e
    return wrapper

async def run_pipeline():
    # 1. Setup Configuration
    cfg = OrchestratorConfig(
        concurrency=2,
        artifacts_dir=".artifacts/memorization_real",
        cache_dir=".cache/memorization_real"
    )
    
    # 2. Initialize Orchestrator
    orchestrator = Orchestrator(cfg)
    
    # 3. Define DAG with wrapped steps
    orchestrator.define_dag([
        ("probe", wrap_step("probe", step_probe), []),
        ("slice", wrap_step("slice", step_slice), ["probe"]),
        ("vision", wrap_step("vision", step_vision), ["slice"]),
        ("audio", wrap_step("audio", step_audio), ["slice"]),
        ("fusion", wrap_step("fusion", step_fusion), ["vision", "audio"]),
        ("videograph", wrap_step("videograph", step_build_graph), ["fusion"]),
        ("semantic", wrap_step("semantic", step_semantic_enhance), ["videograph"]),
        ("memory", wrap_step("memory", step_write_memory), ["semantic"]),
        ("report", wrap_step("report", step_report), ["memory"])
    ])

    # 4. Prepare Input
    # Update path to point to demo data relative to project root
    video_path = PROJECT_ROOT / "demo/data/Jian.mp4"
    if not video_path.exists():
        print(f"Error: Video file not found at {video_path}")
        return
    video_path = str(video_path)

    routing_ctx = {
        "tenant_id": "test_tenant",
        "enable_llm_semantic": True,
        "llm_provider_name": "m3_style",
        "memory_api_base": "http://127.0.0.1:8000",
        "memory_api_token": "test_token",
        # Enable audio processing for voice/speaker evidences
        "enable_diarization": True,
        "asr": {"mode": "local"},  # local ASR for transcription
        # Enable object detection
        "enable_object": True,
        "llm_semantic": {
            "batch": {
                "mode": "single"
            }
        }
    }
    
    # Initialize GraphApiClient
    graph_client = GraphApiClient(api_base="http://127.0.0.1:8000", tenant_id="test_tenant")
    
    # Select VLM Provider: Require SGLang with VLM model (InternVL3.5-1B)
    print("\n🔍 Checking VLM providers...")
    if check_sglang_server():
        print(f"✅ SGLang server is running at {SGLANG_BASE_URL}")
        adapter = SGLangAdapter()
        # Use single mode to avoid OOM from concurrent batch requests
        # InternVL3.5-1B should handle single requests well
        routing_ctx["llm_semantic"]["batch"]["mode"] = "single"
        routing_ctx["llm_semantic"]["attach_frames"] = 4  # Fewer frames per request
    else:
        print(f"❌ SGLang server not available at {SGLANG_BASE_URL}")
        print("   Please start SGLang with InternVL:")
        print("   SGLANG_MODEL=OpenGVLab/InternVL3_5-1B ./scripts/start_sglang_5070.sh --use-mirror-non-fp8")
        adapter = MockAdapter()
    
    llm_provider = M3StyleLLMProvider(adapter=adapter)
    print(f"   Provider: {adapter.__class__.__name__}\n")

    print(f"Starting pipeline for: {video_path}")
    
    try:
        # process_video calls _run_dag if _dag is set.
        # Pass graph_client in extra_ctx so it's available as ctx['memory_client']
        # Pass llm_provider in extra_ctx so it's available as ctx['llm_provider']
        # NOTE: Mock detections/clusters below are used ONLY when real vision fails
        # To test with mock data, set USE_MOCK_VISION=1
        use_mock = os.getenv("USE_MOCK_VISION", "0") == "1"
        extra_ctx = {
            "memory_client": graph_client,
            "llm_provider": llm_provider,
        }
        if use_mock:
            print("   Using MOCK vision detections/clusters")
            extra_ctx["detections"] = {
                "face": [
                    {"id": "face_det_0", "clip_id": 0, "score": 0.95, "timestamp": 2.0, "model": "insightface"},
                    {"id": "face_det_1", "clip_id": 1, "score": 0.92, "timestamp": 30.0, "model": "insightface"},
                    {"id": "face_det_2", "clip_id": 2, "score": 0.88, "timestamp": 60.0, "model": "insightface"},
                ],
                "object": [
                    {"id": "obj_det_0", "label": "laptop", "clip_id": 0, "score": 0.85, "timestamp": 5.0},
                    {"id": "obj_det_1", "label": "microphone", "clip_id": 1, "score": 0.80, "timestamp": 35.0},
                    {"id": "obj_det_2", "label": "screen", "clip_id": 3, "score": 0.78, "timestamp": 90.0},
                ],
            }
            extra_ctx["clusters"] = [
                {"id": "person_main", "type": "PERSON", "label": "Main Speaker", "evidence_ids": ["face_det_0", "face_det_1", "face_det_2"]},
            ]
        
        result = await orchestrator.process_video(
            video_path, 
            routing_ctx=routing_ctx,
            extra_ctx=extra_ctx
        )
        print("\n✅ Pipeline finished successfully!")
        print(f"Result keys: {result.keys()}")
    except Exception as e:
        print(f"Pipeline failed: {e}")
        import traceback
        traceback.print_exc()

if __name__ == "__main__":
    asyncio.run(run_pipeline())
