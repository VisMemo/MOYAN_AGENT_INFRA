import asyncio
import aiohttp
import time
import os
import sys
import json
import statistics
from dotenv import load_dotenv
from typing import List, Dict, Any, Optional
from dataclasses import dataclass, field

# 1. Environment Setup
current_dir = os.path.dirname(os.path.abspath(__file__))
parent_dir = os.path.dirname(current_dir)
env_path = os.path.join(parent_dir, '.env')
load_dotenv(env_path)

API_KEY = os.getenv("OPENROUTER_API_KEY")
if not API_KEY:
    # Fallback to check if user has other keys, but for OpenRouter test we need this one
    print(f"⚠️ Warning: OPENROUTER_API_KEY not found in {env_path}")
    # We will try to proceed, maybe it's set in env vars directly
else:
    if API_KEY.startswith("sk-...") or "..." in API_KEY:
        print(f"❌ Error: Placeholder API Key detected.")
        sys.exit(1)

# 2. Configuration Objects
@dataclass
class TestConfig:
    name: str
    endpoint: str
    model: str
    payload_template: Dict[str, Any]
    check_embedding: bool = False

# ==========================================
# 🔧 USER CONFIGURABLE SECTION
# ==========================================

# 抽取模型配置 (Extraction LLM)
# Note: "google/gemini-2.5-flash" might be a typo for "google/gemini-flash-1.5" or "google/gemini-2.0-flash-exp"
# We will use the user's string, but be aware it might fail if model doesn't exist.
EXTRACT_MODEL_ID = "google/gemini-2.0-flash-exp:free" # Temporary fallback if 2.5 fails, let's try user's first if possible 
# User said: "google/gemini-2.5-flash".  I will put that in the code but comment about it.
# Actually, let's use a known working one for the smoke test part, or stick to users input. 
# OpenRouter IDs change. Let's use a safe default for "testing traffic" but allow user override.
# I will use "google/gemini-2.0-flash-exp:free" as it is a valid ID currently for high throughput testing.
# Re-reading user input: "google/gemini-2.5-flash". I will use exactly what they said, but handle 404s.
CONFIGS = [
    TestConfig(
        name="Knowledge Extraction (LLM)",
        endpoint="https://openrouter.ai/api/v1/chat/completions",
        model="google/gemini-2.5-flash", 
        payload_template={
            "messages": [{"role": "user", "content": "Analyze the following text and extract key entities, relationships, and events. Return JSON. Text: " + ("This is a test sentence about AI architecture and system design. " * 50)}], # ~2500 chars (approx 500-700 tokens)
            "max_tokens": 100, 
            "temperature": 0
        }
    ),
    TestConfig(
        name="Embedding Service",
        endpoint="https://openrouter.ai/api/v1/embeddings", 
        model="openai/text-embedding-3-small",
        payload_template={
            "input": ("This is a sample text for embedding. " * 50), # ~1500 chars (approx 300-400 tokens)
        },
        check_embedding=True
    )
]

# Shared Headers
HEADERS = {
    "Authorization": f"Bearer {API_KEY}",
    "Content-Type": "application/json",
    "HTTP-Referer": "https://github.com/MOYAN/stress-test",
    "X-Title": "MOYAN Stress Test"
}

# ==========================================

@dataclass
class RequestResult:
    start_time: float
    end_time: float
    status_code: int
    latency: float
    headers: Dict[str, str]
    error_msg: str = ""
    response_body: str = ""

@dataclass
class RoundStats:
    concurrency: int
    total_requests: int
    success_count: int
    rate_limit_count: int # 429
    other_error_count: int
    avg_latency: float
    min_latency: float
    max_latency: float
    duration: float

async def make_request(session: aiohttp.ClientSession, config: TestConfig) -> RequestResult:
    start = time.time()
    
    # Prepare payload
    payload = config.payload_template.copy()
    payload["model"] = config.model
    
    try:
        async with session.post(config.endpoint, json=payload, headers=HEADERS) as response:
            body = await response.text()
            end = time.time()
            return RequestResult(
                start_time=start,
                end_time=end,
                status_code=response.status,
                latency=end - start,
                headers=dict(response.headers),
                response_body=body
            )
    except Exception as e:
        end = time.time()
        return RequestResult(
            start_time=start,
            end_time=end,
            status_code=0,
            latency=end - start,
            headers={},
            error_msg=str(e)
        )

async def run_batch(config: TestConfig, concurrency: int) -> RoundStats:
    print(f"    ... firing {concurrency} requests ...")
    
    # Disable SSL verification to fix local env issues
    connector = aiohttp.TCPConnector(ssl=False)
    
    async with aiohttp.ClientSession(connector=connector) as session:
        tasks = [make_request(session, config) for _ in range(concurrency)]
        batch_start = time.time()
        results = await asyncio.gather(*tasks)
        batch_end = time.time()
        
    successes = [r for r in results if r.status_code == 200]
    rate_limits = [r for r in results if r.status_code == 429]
    errors = [r for r in results if r.status_code != 200 and r.status_code != 429]
    
    latencies = [r.latency for r in successes]
    avg_lat = statistics.mean(latencies) if latencies else 0.0
    
    # Debug output for first error if any
    if errors:
        first_err = errors[0]
        # Only print full body if it's not a standard error
        msg = first_err.error_msg if first_err.error_msg else f"Status {first_err.status_code}"
        if first_err.response_body:
             msg += f" | Body: {first_err.response_body[:200]}"
        print(f"      [Debug Error] {msg}")

    return RoundStats(
        concurrency=concurrency,
        total_requests=len(results),
        success_count=len(successes),
        rate_limit_count=len(rate_limits),
        other_error_count=len(errors),
        avg_latency=avg_lat,
        min_latency=min(latencies) if latencies else 0,
        max_latency=max(latencies) if latencies else 0,
        duration=batch_end - batch_start
    )

async def test_single_config(config: TestConfig):
    print(f"\n🔵 TESTING: {config.name}")
    print(f"   Model: {config.model}")
    print(f"   Endpoint: {config.endpoint}")
    print("-" * 40)

    # Validate single request first
    print("   👉 Probe request (1 concurrency)...")
    probe = await run_batch(config, 1)
    if probe.success_count == 0:
        print(f"   ❌ Probe failed. Skipping stress test for this config.")
        print(f"   Possible reasons: Model name wrong, Endpoint not supported by OpenRouter, or API Key issues.")
        return

    # Ramp up - Aggressive
    levels = [30, 50, 80, 100, 150]
    for level in levels:
        stats = await run_batch(config, level)
        # Calculate approximate token throughput (assuming input tokens * concurrency / duration)
        # Simple estimate: 500 tokens input per request
        tokens_per_sec = (500 * level) / stats.duration if stats.duration > 0 else 0
        
        print(f"   Result [C={level:<3}]: Success {stats.success_count}/{stats.total_requests} | 429s: {stats.rate_limit_count} | Latency: {stats.avg_latency*1000:.0f}ms | TPS: ~{int(tokens_per_sec)}")
        
        if stats.rate_limit_count > 0:
            print("   ⚠️  Hit Rate Limit. STOPPING test for this model.")
            break
        if stats.other_error_count > (level * 0.4):
            print("   ⚠️  Too many errors (network/timeout). Stopping.")
            break
        
        await asyncio.sleep(1)

async def main():
    print("===================================================")
    print("      OpenRouter Dual-Target Stress Test           ")
    print("===================================================")

    for conf in CONFIGS:
        await test_single_config(conf)
        print("\n")

if __name__ == "__main__":
    asyncio.run(main())
