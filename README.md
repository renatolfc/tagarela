# tagarela

tagarela is a multilingual, GPU-accelerated TTS reader. It uses the Kokoro-82M model for synthesis and lingua for per-span language detection. The system is designed for responsive, progressive playback of long texts and EPUB chapters.

## Architecture

tagarela uses a split server/client architecture to keep the model warm in GPU memory while maintaining a lightweight client for audio playback:

- **Server (GPU)**: Holds the warm Kokoro-82M model and lingua detector. It binds to `127.0.0.1:5111` by default.
- **Client (Host)**: Handles text acquisition (stdin, clipboard, EPUB), audio playback via `mpv`, and IPC control.

All text sent to the client is automatically detected for language and synthesized span-by-span for low-latency streaming.

## Installation

You can install tagarela in three ways. All paths eventually converge on `pip install`.

### 1. PyPI (pip / pipx)

The package is distributed as `tagarela-tts`. The binary and import name is `tagarela`.

**Install the client only:**
```bash
pip install tagarela-tts
```

**Install with server/GPU support:**
```bash
pip install "tagarela-tts[server]"
```

### 2. GPU Docker (Server only)

Run the backend in a container while keeping the client on your host for audio and clipboard access.

**Requirements**: `nvidia-container-toolkit` must be installed on the host.

```bash
docker compose -f docker/docker-compose.yml up -d
```

### 3. Git Clone & install.sh

The included script handles system dependencies (Arch/Debian), venv creation, and optional systemd setup.

```bash
git clone https://github.com/renatoc/tagarela.git
cd tagarela
./scripts/install.sh --systemd
```

## Quickstart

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
