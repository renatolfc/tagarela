"""End-to-end client-side speak pipeline.

This module is BASE/client-safe: it only imports stdlib at module import time.
Real capture, HTTP streaming, and mpv player implementations are imported lazily
inside :func:`run_speak` so importing this module never pulls server/GPU deps.
"""

from __future__ import annotations

import os
import sys
import uuid
from collections.abc import Callable, Iterable
from typing import Any, Protocol, TypeAlias

Source: TypeAlias = str


class _Player(Protocol):
    def feed_stream(self, byte_iter: Iterable[bytes]) -> None: ...


_GetText: TypeAlias = Callable[[Source], str]
_StreamSpeak: TypeAlias = Callable[..., Iterable[bytes]]
_PlayerFactory: TypeAlias = Callable[[str], _Player]

__all__ = ["run_speak", "speak_text"]


def _default_socket_path() -> str:
    runtime_dir = os.environ.get("XDG_RUNTIME_DIR", "")
    if runtime_dir:
        return os.path.join(runtime_dir, "tagarela.sock")
    uid = os.getuid()
    return f"/tmp/tagarela-{uid}.sock"


def _default_speed(settings: Any) -> float:
    default_language = getattr(settings, "default_language", None)
    voices = getattr(settings, "voices", None)
    if isinstance(default_language, str) and isinstance(voices, dict):
        voice = voices.get(default_language)
        value = getattr(voice, "speed", None)
        if isinstance(value, int | float):
            return float(value)
    return 1.0


def _stop_prior_playback(socket_path: str) -> None:
    """Best-effort latest-wins stop for an already-running mpv IPC socket."""

    try:
        from tagarela.client.player import MpvPlayer as _MpvPlayer
        from tagarela.client.player import _IpcClient  # noqa: PLC0415

        player = _MpvPlayer(socket_path)
        ipc = _IpcClient(socket_path)
        ipc.connect()
        player._ipc = ipc
        player.stop()
    except (FileNotFoundError, ConnectionRefusedError, OSError, ConnectionError, RuntimeError):
        pass


def run_speak(
    settings: Any,
    *,
    source: Source = "stdin",
    speed: float | None = None,
    socket_path: str | None = None,
    get_text: _GetText | None = None,
    player_factory: _PlayerFactory | None = None,
    stream_fn: _StreamSpeak | None = None,
) -> int:
    """Capture text, stream synthesized audio from the server, and feed mpv."""

    if get_text is None:
        from tagarela.client.capture import get_text as _real_get_text

        get_text = _real_get_text

    text = get_text(source)
    return speak_text(
        settings,
        text,
        socket_path=socket_path,
        player_factory=player_factory,
        stream_fn=stream_fn,
        speed=speed,
    )


def speak_text(
    settings: Any,
    text: str,
    *,
    request_id: str | None = None,
    socket_path: str | None = None,
    player_factory: _PlayerFactory | None = None,
    stream_fn: _StreamSpeak | None = None,
    speed: float | None = None,
) -> int:
    """Stream already-captured text from the server and feed mpv."""

    if not text.strip():
        print("tagarela: nothing to read (empty selection).")
        return 0

    if stream_fn is None:
        from tagarela.client.http_client import stream_speak as _real_stream_speak

        stream_fn = _real_stream_speak
    if player_factory is None:
        from tagarela.client.player import MpvPlayer

        player_factory = MpvPlayer

    from tagarela.client.http_client import ServerError, ServerUnavailableError
    from tagarela.client.player import MpvNotFoundError

    resolved_socket_path = socket_path if socket_path is not None else _default_socket_path()
    resolved_speed = _default_speed(settings) if speed is None else speed
    resolved_request_id = request_id if request_id is not None else uuid.uuid4().hex

    try:
        _stop_prior_playback(resolved_socket_path)
        byte_iter = stream_fn(settings, text, resolved_request_id, speed=resolved_speed)
        player = player_factory(resolved_socket_path)
        player.feed_stream(byte_iter)
    except ServerUnavailableError:
        print(
            "tagarela: server not running. Start it with: tagarela serve",
            file=sys.stderr,
        )
        return 1
    except ServerError as exc:
        print(f"tagarela: server error [{exc.code}] {exc.message}", file=sys.stderr)
        return 1
    except MpvNotFoundError as exc:
        print(f"tagarela: mpv not found. {exc}", file=sys.stderr)
        return 1

    return 0
