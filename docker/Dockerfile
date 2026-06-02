# =============================================================================
# tagarela TTS — GPU server image
#
# Build context: repo root (the directory containing pyproject.toml and src/).
# Expected invocation (from repo root):
#   docker build -f docker/Dockerfile -t tagarela-tts .
# Or via docker-compose (see docker/docker-compose.yml which sets context: ..).
#
# SPLIT-ARCHITECTURE NOTE:
#   This image contains ONLY the server (Kokoro model, lingua detector,
#   FastAPI/uvicorn endpoint). Audio playback (mpv) and clipboard tooling
#   (xclip/wl-clipboard) are intentionally absent — those run on the HOST
#   via `tagarela speak` which calls localhost:5111.
# =============================================================================

# CUDA 12.8 base: required for Blackwell (sm_120, e.g. RTX 50-series). Older
# cuda12.4 images ship a torch that cannot launch kernels on sm_120 GPUs.
FROM pytorch/pytorch:2.11.0-cuda12.8-cudnn9-runtime

# ---------------------------------------------------------------------------
# System dependency: espeak-ng is required by Kokoro for phonemization.
# Install and clean up in a single layer to minimise image size.
# ---------------------------------------------------------------------------
RUN apt-get update \
    && apt-get install -y --no-install-recommends espeak-ng \
    && rm -rf /var/lib/apt/lists/*

# ---------------------------------------------------------------------------
# HuggingFace model cache location.
# Mapped to the host cache volume in docker-compose.yml so model/voice weights
# persist across container rebuilds and are NOT baked into the image.
# ---------------------------------------------------------------------------
ENV HF_HOME=/root/.cache/huggingface

WORKDIR /app

# ---------------------------------------------------------------------------
# Copy only the files required for `pip install .[server]`.
# Using the repo-root build context means these paths are relative to root.
#   - pyproject.toml  — build metadata + dependency declaration
#   - README.md       — referenced by pyproject.toml `readme = "README.md"`
#   - src/            — the actual package source (setuptools where=["src"])
# .dockerignore (at repo root) keeps .venv/, .git/, tests/, etc. out.
# ---------------------------------------------------------------------------
COPY pyproject.toml README.md ./
COPY src/ src/

# ---------------------------------------------------------------------------
# Install the server extra.  --no-cache-dir keeps the layer lean.
# torch is already provided by the base image; pip will reuse it.
# ---------------------------------------------------------------------------
RUN pip install --no-cache-dir ".[server]"

# Server listens on this port inside the container.
EXPOSE 5111

# ---------------------------------------------------------------------------
# Run the tagarela server.
# --host 0.0.0.0 is ONLY acceptable inside the container; it makes the
# process reachable via the Docker-published port. On the host the default
# remains 127.0.0.1 (controlled by config/tagarela.toml or CLI defaults).
# ---------------------------------------------------------------------------
CMD ["tagarela", "serve", "--host", "0.0.0.0"]
