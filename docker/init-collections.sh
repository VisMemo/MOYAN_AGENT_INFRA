#!/bin/bash
# =============================================================================
# Initialize Qdrant Collections
# Run this once after `docker compose up -d`
# =============================================================================

set -e

QDRANT_HOST="${QDRANT_HOST:-localhost}"
QDRANT_PORT="${QDRANT_PORT:-6333}"
QDRANT_BASE="http://${QDRANT_HOST}:${QDRANT_PORT}"

echo "=============================================="
echo " MOYAN Memory - Qdrant Collection Initializer"
echo "=============================================="
echo ""
echo "Target: ${QDRANT_BASE}"
echo ""

# Wait for Qdrant
echo "Waiting for Qdrant to be ready..."
until curl -s "${QDRANT_BASE}/readyz" > /dev/null 2>&1; do
    echo "  Qdrant not ready, waiting..."
    sleep 2
done
echo "✓ Qdrant is ready!"
echo ""

# Function to create collection (idempotent)
create_collection() {
    local name=$1
    local dim=$2
    local desc=$3
    
    # Check if exists
    if curl -s "${QDRANT_BASE}/collections/${name}" | grep -q '"status":"ok"'; then
        echo "✓ ${name} (${dim}D) - already exists"
    else
        curl -s -X PUT "${QDRANT_BASE}/collections/${name}" \
            -H "Content-Type: application/json" \
            -d "{\"vectors\":{\"size\":${dim},\"distance\":\"Cosine\"}}" > /dev/null
        echo "✓ ${name} (${dim}D) - created [${desc}]"
    fi
}

echo "Creating collections..."
echo ""

# Create all required collections
# Dimensions from: modules/memory/config/memory.config.yaml
create_collection "memory_text"       768  "Jina text embeddings"
create_collection "memory_image"      512  "Image embeddings"
create_collection "memory_audio"      192  "Speaker/audio embeddings"
create_collection "memory_clip_image" 512  "CLIP cross-modal embeddings"
create_collection "memory_face"       512  "Face identity embeddings"

echo ""
echo "=============================================="
echo " All collections initialized successfully! 🎉"
echo "=============================================="
echo ""
echo "You can now use the Memory API:"
echo "  curl http://localhost:8000/health"
echo "  curl http://localhost:8000/search -X POST ..."
echo ""

