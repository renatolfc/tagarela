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
bias_language = "portuguese"
bias_weight = 0.15
```

- **min_span_words**: Minimum number of words in a span before attempting to switch languages. Smaller values may cause frequent, jittery voice changes.
- **min_relative_distance**: Minimum confidence gap between the top two languages before `lingua` commits to a guess; otherwise the span falls back to `default_language`. Has no effect while biasing is active.
- **low_accuracy**: Enables a faster, less accurate detection mode in `lingua`. Leave off for short text — it sharply degrades accuracy below ~120 characters.
- **bias_language**: A preferred language for short or ambiguous text. Must be one of the supported language keys. When set together with a positive `bias_weight`, detection switches to a confidence-based mode that nudges results toward this language. Unset (the default) keeps plain detection.
- **bias_weight**: How strongly to prefer `bias_language`. The value is added to that language's confidence (a probability in `0.0`–`1.0`) before the winner is chosen, so it only changes the outcome when the top languages are already close. Default `0.0` disables biasing.

For example, `lingua` scores the greeting `"Oi, Alice."` as French `0.27` vs. Portuguese `0.15` and picks French. With `bias_language = "portuguese"` and `bias_weight = 0.15`, Portuguese becomes `0.15 + 0.15 = 0.30` and correctly wins — while a full French sentence (French ≈ `0.95`) stays French, because the small bonus cannot overcome a confident detection.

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
