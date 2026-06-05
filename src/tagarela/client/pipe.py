"""Stream synthesized audio to a raw byte sink (stdout) instead of mpv.

BASE/client-safe: only stdlib plus the lazily-imported httpx HTTP client.
Powers ``tagarela synth``, which feeds speech-dispatcher's ``sd_generic``
module (and any other consumer that wants WAV/PCM on stdout).

Unlike the mpv-backed ``speak`` pipeline, stdout here carries binary audio, so
every human-readable message is written to *stderr* to avoid corrupting it.
"""

from __future__ import annotations

import sys
import uuid
from collections.abc import Callable, Iterable
from typing import IO, Any

from tagarela.client.speak import _default_speed
from tagarela.protocol import wav_stream_header

__all__ = ["pipe_text", "run_pipe"]

# The server prefixes every stream with one fixed-size RIFF/WAVE header; raw
# output strips exactly this many leading bytes to expose the s16le PCM payload.
_WAV_HEADER_LEN = len(wav_stream_header())

_GetText = Callable[[str], str]
_StreamSpeak = Callable[..., Iterable[bytes]]


def run_pipe(
    settings: Any,
    *,
    source: str = "stdin",
    speed: float | None = None,
    raw: bool = False,
    out: IO[bytes] | None = None,
    get_text: _GetText | None = None,
    stream_fn: _StreamSpeak | None = None,
) -> int:
    """Capture text from *source* and stream its audio to *out* (stdout)."""

    if get_text is None:
        from tagarela.client.capture import get_text as _real_get_text

        get_text = _real_get_text

    text = get_text(source)
    return pipe_text(
        settings,
        text,
        speed=speed,
        raw=raw,
        out=out,
        stream_fn=stream_fn,
    )


def pipe_text(
    settings: Any,
    text: str,
    *,
    request_id: str | None = None,
    speed: float | None = None,
    raw: bool = False,
    out: IO[bytes] | None = None,
    stream_fn: _StreamSpeak | None = None,
) -> int:
    """Stream synthesized audio for *text* to *out* without playing it.

    Returns a process exit code.  Diagnostics go to stderr so the binary audio
    on stdout is never corrupted.  When *raw* is set, the leading WAV header is
    stripped so the output is headerless s16le PCM (24 kHz mono).
    """

    resolved_out = sys.stdout.buffer if out is None else out

    if not text.strip():
        return 0

    if stream_fn is None:
        from tagarela.client.http_client import stream_speak as _real_stream_speak

        stream_fn = _real_stream_speak

    from tagarela.client.http_client import ServerError, ServerUnavailableError

    resolved_speed = _default_speed(settings) if speed is None else speed
    resolved_request_id = request_id if request_id is not None else uuid.uuid4().hex

    # Bytes of leading WAV header still to discard (raw mode only).  Tracked
    # across chunks because the header may straddle network chunk boundaries.
    skip = _WAV_HEADER_LEN if raw else 0

    try:
        for chunk in stream_fn(settings, text, resolved_request_id, speed=resolved_speed):
            if not chunk:
                continue
            if skip:
                if len(chunk) <= skip:
                    skip -= len(chunk)
                    continue
                chunk = chunk[skip:]
                skip = 0
            resolved_out.write(chunk)
        resolved_out.flush()
    except ServerUnavailableError:
        print(
            "tagarela: server not running. Start it with: tagarela serve",
            file=sys.stderr,
        )
        return 1
    except ServerError as exc:
        print(f"tagarela: server error [{exc.code}] {exc.message}", file=sys.stderr)
        return 1

    return 0
