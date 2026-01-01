#!/bin/bash
# =============================================================================
# MOYAN Memorization Agent - Docker Entrypoint
# Waits for Memory API to be ready before starting the agent server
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
MEMORY_API_URL="${MEMA_MEMORY_API_URL:-http://memory-api:8000}"

echo "=============================================="
echo " MOYAN Memorization Agent - Starting..."
echo "=============================================="

# -----------------------------------------------------------------------------
# Step 1: Wait for Memory API to be ready
# -----------------------------------------------------------------------------
echo ""
echo "[1/2] Waiting for Memory API at ${MEMORY_API_URL}..."

MAX_RETRIES=60
RETRY_COUNT=0
until python -c "import httpx; httpx.get('${MEMORY_API_URL}/health', timeout=5)" 2>/dev/null; do
    RETRY_COUNT=$((RETRY_COUNT + 1))
    if [ $RETRY_COUNT -ge $MAX_RETRIES ]; then
        echo "ERROR: Memory API not available after ${MAX_RETRIES} retries. Exiting."
        exit 1
    fi
    echo "  Memory API not ready, waiting... (${RETRY_COUNT}/${MAX_RETRIES})"
    sleep 3
done
echo "✓ Memory API is ready!"

# -----------------------------------------------------------------------------
# Step 2: Verify Memory API health details
# -----------------------------------------------------------------------------
echo ""
echo "[2/2] Verifying Memory API health..."

python << 'PYTHON_SCRIPT'
import httpx
import os
import sys

MEMORY_API_URL = os.environ.get('MEMA_MEMORY_API_URL', 'http://memory-api:8000')

try:
    resp = httpx.get(f"{MEMORY_API_URL}/health", timeout=10)
    health = resp.json()
    
    vectors_status = health.get('vectors', {}).get('status', 'unknown')
    graph_status = health.get('graph', {}).get('status', 'unknown')
    
    print(f"  Vectors: {vectors_status}")
    print(f"  Graph:   {graph_status}")
    
    if graph_status != 'ok':
        print("  WARNING: Graph database may not be fully ready")
    
    print("")
    print("✓ Memory API health check passed!")
except Exception as e:
    print(f"  WARNING: Could not verify health: {e}")
    print("  Proceeding anyway...")
PYTHON_SCRIPT

# -----------------------------------------------------------------------------
# Step 3: Start the Memorization Agent server
# -----------------------------------------------------------------------------
echo ""
echo "=============================================="
echo " Starting Memorization Agent Server..."
echo "=============================================="
echo ""

# Start server in background and capture PID for graceful shutdown
python modules/memorization_agent/api/server.py &
PID=$!

# Wait for process (allows signal handling)
wait $PID

