# =============================================================================
# MOYAN Memory API - Production Dockerfile (GPU + PyTorch)
# =============================================================================
# Multi-stage build for optimal image size while supporting CUDA/ML workloads
#
# Build (with BuildKit for fast incremental builds):
#   DOCKER_BUILDKIT=1 docker build -t moyan-memory-api:latest .
#
# Or set BuildKit as default in ~/.docker/config.json:
#   { "features": { "buildkit": true } }
#
# Run:   docker-compose up -d
#
# Build times:
#   - First build: ~30 min (downloads ~6GB ML dependencies)
#   - Incremental: ~2-5 min (cached dependencies)
# =============================================================================

# -----------------------------------------------------------------------------
# Stage 1: Builder - Install dependencies with uv
# -----------------------------------------------------------------------------
FROM nvidia/cuda:12.1.1-runtime-ubuntu22.04 AS builder

# Prevent interactive prompts during package installation
ENV DEBIAN_FRONTEND=noninteractive

# Install Python 3.11 and build dependencies
RUN sed -i 's|http://security.ubuntu.com/ubuntu|http://archive.ubuntu.com/ubuntu|g' /etc/apt/sources.list \
    && apt-get update -o Acquire::Retries=5 \
    && apt-get install -y --no-install-recommends --fix-missing \
    python3.11 \
    python3.11-venv \
    python3.11-dev \
    python3-pip \
    build-essential \
    libffi-dev \
    libgl1-mesa-glx \
    libglib2.0-0 \
    libsm6 \
    libxext6 \
    libxrender-dev \
    ffmpeg \
    curl \
    git \
    && rm -rf /var/lib/apt/lists/*

# Set Python 3.11 as default
RUN update-alternatives --install /usr/bin/python python /usr/bin/python3.11 1 \
    && update-alternatives --install /usr/bin/python3 python3 /usr/bin/python3.11 1

# Install uv for fast dependency management
COPY --from=ghcr.io/astral-sh/uv:latest /uv /usr/local/bin/uv

WORKDIR /app

# Copy dependency files first (leverages Docker layer caching)
COPY pyproject.toml uv.lock ./

# Create virtual environment and install dependencies
# Uses BuildKit cache mount to persist downloaded packages across builds
# First build: ~30 min (downloads ~6GB of ML dependencies)
# Subsequent builds: ~2-5 min (uses cached packages)
#
# IMPORTANT: Build with BuildKit enabled:
#   DOCKER_BUILDKIT=1 docker build -t moyan-memory-api:latest .
#
RUN --mount=type=cache,target=/root/.cache/uv \
    --mount=type=cache,target=/root/.cache/pip \
    uv venv /app/.venv --python python3.11 \
    && . /app/.venv/bin/activate \
    && uv sync --frozen --extra torch

# -----------------------------------------------------------------------------
# Stage 2: Runtime - Minimal production image
# -----------------------------------------------------------------------------
FROM nvidia/cuda:12.1.1-runtime-ubuntu22.04 AS runtime

# Labels for container metadata
LABEL org.opencontainers.image.title="MOYAN Memory API"
LABEL org.opencontainers.image.description="Memory service with GPU-accelerated ML capabilities"
LABEL org.opencontainers.image.version="1.0.0"

# Prevent interactive prompts
ENV DEBIAN_FRONTEND=noninteractive

# Install runtime dependencies only (no build tools)
RUN sed -i 's|http://security.ubuntu.com/ubuntu|http://archive.ubuntu.com/ubuntu|g' /etc/apt/sources.list \
    && apt-get update -o Acquire::Retries=5 \
    && apt-get install -y --no-install-recommends --fix-missing \
    python3.11 \
    python3.11-venv \
    libgl1-mesa-glx \
    libglib2.0-0 \
    libsm6 \
    libxext6 \
    libxrender-dev \
    ffmpeg \
    curl \
    && rm -rf /var/lib/apt/lists/* \
    && apt-get clean

# Set Python 3.11 as default
RUN update-alternatives --install /usr/bin/python python /usr/bin/python3.11 1 \
    && update-alternatives --install /usr/bin/python3 python3 /usr/bin/python3.11 1

WORKDIR /app

# Copy virtual environment from builder stage
COPY --from=builder /app/.venv /app/.venv

# Set up environment
ENV PATH="/app/.venv/bin:$PATH"
ENV PYTHONPATH="/app"
ENV PYTHONUNBUFFERED=1
ENV PYTHONDONTWRITEBYTECODE=1

# NVIDIA runtime environment
ENV NVIDIA_VISIBLE_DEVICES=all
ENV NVIDIA_DRIVER_CAPABILITIES=compute,utility

# -----------------------------------------------------------------------------
# Layer ordering optimized for cache efficiency:
# 1. Create user (never changes)
# 2. Copy entrypoints (rarely changes)
# 3. Copy app code (changes frequently)
# -----------------------------------------------------------------------------

# Create non-root user for security (static - never invalidates cache)
RUN groupadd --gid 1000 app \
    && useradd --uid 1000 --gid app --shell /bin/bash --create-home app

# Create directories for configs and logs
RUN mkdir -p /app/logs /app/data \
    && chown -R app:app /app/logs /app/data

# Copy entrypoint scripts (rarely changes - good cache layer)
COPY docker/entrypoint.sh /app/entrypoint.sh
COPY docker/entrypoint-agent.sh /app/entrypoint-agent.sh
RUN chmod +x /app/entrypoint.sh /app/entrypoint-agent.sh

# Copy application code LAST (changes frequently - minimizes cache invalidation)
COPY --chown=app:app modules/ ./modules/
COPY --chown=app:app omem/ ./omem/
COPY --chown=app:app shared/ ./shared/
COPY --chown=app:app pyproject.toml ./

# Switch to non-root user
USER app

# Health check endpoint
HEALTHCHECK --interval=30s --timeout=10s --start-period=60s --retries=3 \
    CMD curl -f http://localhost:8000/health || exit 1

# Expose API port
EXPOSE 8000

# Default entrypoint - initializes collections, then starts server
ENTRYPOINT ["/app/entrypoint.sh"]
