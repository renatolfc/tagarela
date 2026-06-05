# tagarela

tagarela is a multilingual, GPU-accelerated TTS reader. It uses the Kokoro-82M model for synthesis and lingua for per-span language detection. The system is designed for responsive, progressive playback of long texts and EPUB chapters.

## Architecture

tagarela uses a split server/client architecture to keep the model warm in GPU memory while maintaining a lightweight client for audio playback:

- **Server (GPU)**: Holds the warm Kokoro-82M model and lingua detector. It binds to `127.0.0.1:5111` by default.
- **Client (Host)**: Handles text acquisition (stdin, clipboard, EPUB), audio playback via `mpv`, and IPC control.

All text sent to the client is automatically detected for language and synthesized span-by-span for low-latency streaming.

## Installation

tagarela is managed with [uv](https://docs.astral.sh/uv/). The project pins
Python 3.12 (Kokoro requires `<3.13`) and routes PyTorch through a CUDA wheel
index, so `uv sync` gives you a GPU-matched server without manual torch juggling.

### 1. Git clone + uv (recommended for server/GPU)

```bash
git clone https://github.com/renatoc/tagarela.git
cd tagarela

uv sync --extra server   # GPU server stack (CUDA torch via the configured index)
# or, client only (no torch):
uv sync
```

Run anything with `uv run`, e.g. `uv run tagarela serve`.

To also install system dependencies (espeak-ng, mpv, clipboard tools), an
optional systemd user unit, and a `~/.local/bin/tagarela` symlink, use the
helper script (it calls `uv sync` under the hood):

```bash
./scripts/install.sh --systemd
```

### 2. PyPI (pip / pipx) — client only

The client is torch-free and installs cleanly from PyPI. The binary and import
name is `tagarela`; the distribution is `tagarela-tts`.

```bash
pip install tagarela-tts
```

> The `[server]` extra pulls PyTorch. Installing it with plain pip will **not**
> select the CUDA build matched to your GPU — use the `uv sync --extra server`
> path above for GPU servers, which routes torch through the correct CUDA index.

### 3. Docker (server only)

Run the backend in a container while keeping the client on your host for audio
and clipboard access. Two images are published to GHCR on each release:

| Image | Base | Use when |
| --- | --- | --- |
| `ghcr.io/renatolfc/tagarela:latest` | CUDA 12.8 (~8 GB) | You have an NVIDIA GPU (incl. Blackwell / RTX 50-series) |
| `ghcr.io/renatolfc/tagarela:latest-cpu` | `python:3.12-slim` (~1.5 GB) | No GPU — Kokoro runs fine on a modern multi-core CPU |

> Published images are **built but not GPU-tested in CI** (GitHub runners have no
> GPU). The CPU image is smoke-tested; the GPU image's CUDA path is validated on
> real hardware before release.

**GPU** — requires `nvidia-container-toolkit` on the host, and a host NVIDIA
driver supporting CUDA 12.8 or newer (the image is built on CUDA 12.8 for
Blackwell / RTX 50-series support):

```bash
docker compose -f docker/docker-compose.yml up -d
```

**CPU** — no GPU or toolkit required, runnable anywhere:

```bash
docker compose -f docker/docker-compose.cpu.yml up -d
```

Or pull a prebuilt image directly:

```bash
docker run -d -p 127.0.0.1:5111:5111 \
  -v "$HOME/.cache/huggingface:/root/.cache/huggingface" \
  ghcr.io/renatolfc/tagarela:latest-cpu
```

## Quickstart

> Commands below assume `tagarela` is on your PATH (the `install.sh` symlink, or
> `pip install`). With a bare `uv sync`, prefix them with `uv run`, e.g.
> `uv run tagarela serve`.

1. **Start the server**:
   ```bash
   tagarela serve
   ```
2. **Warm up the models** (optional, downloads ~100MB on first run):
   ```bash
   tagarela warmup
   ```
3. **Speak text**:
   ```bash
   # From stdin
   echo "Olá mundo, this is tagarela." | tagarela speak
   
   # From clipboard (X11/Wayland)
   tagarela speak --source clipboard
   ```
4. **Read an EPUB**:
   ```bash
   tagarela read-epub book.epub --chapter 5
   ```

## CLI Reference

### Main Commands

- `tagarela serve [--host HOST] [--port PORT]`: Start the TTS server.
- `tagarela speak [--source {stdin,primary,clipboard}] [--speed FLOAT]`: Speak text.
- `tagarela synth [--source {stdin,primary,clipboard}] [--speed FLOAT | --speed-percent PCT] [--raw]`: Synthesize text to audio on **stdout** (WAV, or headerless s16le PCM with `--raw`). Powers the Speech Dispatcher integration and is handy for piping into other tools.
- `tagarela read-epub [--chapter N] [--from-chapter N] FILE`: Read an EPUB file aloud.
- `tagarela warmup`: Pre-load TTS models (downloads assets on first run).
- `tagarela doctor`: Check runtime dependencies and configuration.

### Playback Control

These commands control the active `mpv` instance via IPC:

- `tagarela pause`: Pause playback.
- `tagarela resume`: Resume playback.
- `tagarela stop`: Stop playback and clear the queue.
- `tagarela speed X`: Set playback speed multiplier (e.g., 1.5).

## Configuration

Settings are loaded from `~/.config/tagarela/config.toml` or the path in `TAGARELA_CONFIG`.

### Default Settings

```toml
default_language = "portuguese"

[server]
host = "127.0.0.1"
port = 5111

[audio]
cache_dir = "~/.cache/tagarela"

[detection]
min_span_words = 3
low_accuracy = false
```

### Multilingual Voice Map

tagarela supports 5 languages out of the box. You can configure which Kokoro voice is used for each in the `[voices]` table:

```toml
[voices.portuguese]
lang_code = "p"
voice = "pf_dora"
speed = 1.0

[voices.english]
lang_code = "a"
voice = "af_heart"
speed = 1.0

# Also available: french (ff_siwis), spanish (ef_dora), italian (if_sara)
```

See [docs/configuration.md](docs/configuration.md) for a full reference.

## Integrations

tagarela is designed to be integrated into your desktop environment. Example configurations are provided in the `integrations/` directory.

- **Speech Dispatcher**: Expose tagarela as a system voice for Firefox Reader-Mode **Narrate**, the Orca screen reader, KDE, and `spd-say`.
- **Zathura**: Bind keys to read selected text.
- **Hotkeys**: Use `sxhkd`, `Hyprland`, or `i3` to trigger `speak --source primary` or `stop`.
- **Systemd**: Run the server as a user service (`tagarela-server.service`).

See [docs/integrations.md](docs/integrations.md) for setup recipes.

## Troubleshooting

- **Missing phonemizer**: If you see errors about `espeak-ng`, ensure it is installed on the server host/container.
- **GPU Issues**: Ensure `nvidia-smi` works and `nvidia-container-toolkit` is configured for Docker installs.
- **Clipboard**: `xclip` is required for X11; `wl-clipboard` is required for Wayland.
- **First Run**: The first `warmup` or `speak` command will download the Kokoro-82M model (~80MB).

## Security

The server binds to `127.0.0.1:5111` by default. It does not implement authentication. Do not expose this port to untrusted networks.
