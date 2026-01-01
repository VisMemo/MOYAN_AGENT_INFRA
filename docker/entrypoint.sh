#!/bin/bash
# =============================================================================
# MOYAN Memory API - Docker Entrypoint
# Initializes Qdrant collections before starting the API server
# =============================================================================

set -e

# -----------------------------------------------------------------------------
# Graceful shutdown handling
# -----------------------------------------------------------------------------
PID=0
shutdown_handler() {
    echo ""
    echo "Received shutdown signal, gracefully stopping..."
    if [ $PID -ne 0 ]; then
        kill -TERM "$PID" 2>/dev/null
        wait "$PID"
    fi
    exit 0
}
trap shutdown_handler SIGTERM SIGINT

# -----------------------------------------------------------------------------
# Configuration
# -----------------------------------------------------------------------------
QDRANT_HOST="${QDRANT_HOST:-qdrant}"
QDRANT_PORT="${QDRANT_PORT:-6333}"
QDRANT_BASE="http://${QDRANT_HOST}:${QDRANT_PORT}"

echo "=============================================="
echo " MOYAN Memory API - Starting..."
echo "=============================================="

# -----------------------------------------------------------------------------
# Step 1: Wait for Qdrant to be ready
# -----------------------------------------------------------------------------
echo ""
echo "[1/2] Waiting for Qdrant at ${QDRANT_BASE}..."

MAX_RETRIES=30
RETRY_COUNT=0
until python -c "import httpx; httpx.get('${QDRANT_BASE}/readyz', timeout=5)" 2>/dev/null; do
    RETRY_COUNT=$((RETRY_COUNT + 1))
    if [ $RETRY_COUNT -ge $MAX_RETRIES ]; then
        echo "ERROR: Qdrant not available after ${MAX_RETRIES} retries. Exiting."
        exit 1
    fi
    echo "  Qdrant not ready, waiting... (${RETRY_COUNT}/${MAX_RETRIES})"
    sleep 2
done
echo "✓ Qdrant is ready!"

# -----------------------------------------------------------------------------
# Step 2: Ensure collections exist (idempotent)
# -----------------------------------------------------------------------------
echo ""
echo "[2/2] Ensuring Qdrant collections exist..."

python << 'PYTHON_SCRIPT'
import httpx
import os

QDRANT_BASE = f"http://{os.environ.get('QDRANT_HOST', 'qdrant')}:{os.environ.get('QDRANT_PORT', '6333')}"

# Collection definitions: name -> (dimension, description)
COLLECTIONS = {
    "memory_text": (768, "Jina text embeddings"),
    "memory_image": (512, "Image embeddings"),
    "memory_audio": (192, "Speaker/audio embeddings"),
    "memory_clip_image": (512, "CLIP cross-modal embeddings"),
    "memory_face": (512, "Face identity embeddings"),
}

client = httpx.Client(timeout=10)

for name, (dim, desc) in COLLECTIONS.items():
    try:
        resp = client.get(f"{QDRANT_BASE}/collections/{name}")
        if resp.status_code == 200 and resp.json().get("status") == "ok":
            print(f"  ✓ {name} ({dim}D) - exists")
        else:
            # Create collection
            client.put(
                f"{QDRANT_BASE}/collections/{name}",
                json={"vectors": {"size": dim, "distance": "Cosine"}}
            )
            print(f"  ✓ {name} ({dim}D) - created [{desc}]")
    except Exception as e:
        print(f"  ✗ {name} - error: {e}")

client.close()
print("")
print("All collections ready!")
PYTHON_SCRIPT

# -----------------------------------------------------------------------------
# Step 3: Start the API server
# -----------------------------------------------------------------------------
echo ""
echo "=============================================="
echo " Starting Memory API Server..."
echo "=============================================="
echo ""

# Start server in background and capture PID for graceful shutdown
# Note: uvloop/httptools are optional performance optimizations
python -m uvicorn modules.memory.api.server:app \
    --host 0.0.0.0 \
    --port 8000 \
    --workers 1 \
    --timeout-keep-alive 30 &
PID=$!

# Wait for process (allows signal handling)
wait $PID

