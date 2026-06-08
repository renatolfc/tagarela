# Configuration Reference

tagarela looks for a configuration file in the following order:

1. The path provided via the `--config` flag.
2. The path in the `TAGARELA_CONFIG` environment variable.
3. `~/.config/tagarela/config.toml` (or `$XDG_CONFIG_HOME/tagarela/config.toml`).

## Server Settings

Controls the TTS backend.

```toml
[server]
host = "127.0.0.1"
port = 5111
```

- **host**: The IP address to bind to. Default is localhost for security.
- **port**: The port to listen on.

## Detection Settings

Adjusts the `lingua` language detector behavior.

```toml
[detection]
min_span_words = 3
min_relative_distance = 0.0
low_accuracy = false
```

- **min_span_words**: Minimum number of words in a span before attempting to switch languages. Smaller values may cause frequent, jittery voice changes.
- **low_accuracy**: Enables a faster, less accurate detection mode in `lingua`.

## Voice Selection

tagarela maps detected languages to specific Kokoro voices.

Supported language keys: `portuguese`, `english`, `french`, `spanish`, `italian`.

```toml
[voices.english]
lang_code = "a"    # 'a' for American English, 'b' for British
voice = "af_heart" # Kokoro voice name
speed = 1.0        # Voice-specific speed multiplier
```

### Adding Languages

To add a voice for a supported language, add it to the `[voices]` table. Detection is restricted to the languages present in `[voices]` (the five shipped by default) to keep `lingua` fast and accurate.

Two limits are worth knowing:

- **Detection is closed-set.** Text in a language you have not configured is classified as the *nearest* configured language and read with that voice — never skipped. A German sentence in an otherwise English document is voiced by one of the five and will be mispronounced rather than correct.
- **A language needs a Kokoro voice.** You can only add languages Kokoro actually ships a voice for. Kokoro has no German voice, for example, so German cannot be added even though `lingua` could otherwise recognize it.

## Audio and Playback

```toml
[audio]
cache_dir = "~/.cache/tagarela"

[mpv]
extra_args = ["--volume=100"]
```

- **cache_dir**: Where synthesized audio spans are stored.
- **extra_args**: Additional command line arguments passed to the `mpv` process.

## Environment Variables

- `TAGARELA_CONFIG`: Path to the config file.
- `TAGARELA_FAKE_ENGINE`: If set to `1`, the server will return dummy audio instead of running the actual TTS model (useful for UI/client testing).
- `XDG_RUNTIME_DIR`: Used to determine the IPC socket path for `mpv` control (`$XDG_RUNTIME_DIR/tagarela.sock`).
