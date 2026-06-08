"""Command line interface for tagarela — BASE-safe, no server/GPU at import time."""

from __future__ import annotations

import argparse
import os
import sys
from collections.abc import Sequence
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from tagarela.client.player import MpvPlayer

__all__ = ["main"]


def _default_socket_path() -> str:
    runtime_dir = os.environ.get("XDG_RUNTIME_DIR", "")
    if runtime_dir:
        return os.path.join(runtime_dir, "tagarela.sock")
    uid = os.getuid()
    return f"/tmp/tagarela-{uid}.sock"


def _make_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="tagarela",
        description="tagarela — multilingual GPU TTS reader",
    )
    parser.add_argument(
        "--config",
        metavar="PATH",
        default=None,
        help="Path to a TOML config file (overrides default search)",
    )

    subparsers = parser.add_subparsers(dest="command", metavar="<command>")

    serve_p = subparsers.add_parser("serve", help="Start the TTS server")
    serve_p.add_argument("--host", default=None, help="Bind host")
    serve_p.add_argument("--port", type=int, default=None, help="Bind port")
    serve_p.add_argument(
        "--no-warm",
        action="store_true",
        help="Skip model warm-up at startup (first request will be slower)",
    )

    speak_p = subparsers.add_parser("speak", help="Speak text (server must be running)")
    speak_p.add_argument(
        "--source",
        choices=["stdin", "primary", "clipboard"],
        default="stdin",
        help="Text source (default: stdin)",
    )
    speak_p.add_argument(
        "--speed",
        type=float,
        default=None,
        metavar="FLOAT",
        help="Playback speed multiplier",
    )

    synth_p = subparsers.add_parser(
        "synth",
        help="Synthesize text to audio on stdout (for speech-dispatcher; server must be running)",
    )
    synth_p.add_argument(
        "--source",
        choices=["stdin", "primary", "clipboard"],
        default="stdin",
        help="Text source (default: stdin)",
    )
    synth_speed = synth_p.add_mutually_exclusive_group()
    synth_speed.add_argument(
        "--speed",
        type=float,
        default=None,
        metavar="FLOAT",
        help="Speech speed multiplier (default: from config)",
    )
    synth_speed.add_argument(
        "--speed-percent",
        type=int,
        default=None,
        metavar="PCT",
        dest="speed_percent",
        help="Speech speed as integer percent (100 = 1.0x); for speech-dispatcher $RATE",
    )
    synth_p.add_argument(
        "--raw",
        action="store_true",
        help="Emit headerless s16le PCM (24 kHz mono) instead of WAV",
    )

    subparsers.add_parser("pause", help="Pause playback")
    subparsers.add_parser("resume", help="Resume playback")
    subparsers.add_parser("stop", help="Stop playback")

    speed_p = subparsers.add_parser("speed", help="Set playback speed")
    speed_p.add_argument("x", type=float, metavar="X", help="Speed multiplier (e.g. 1.5)")

    subparsers.add_parser("warmup", help="Pre-load TTS models (server must be running)")
    subparsers.add_parser("doctor", help="Check runtime dependencies and configuration")

    epub_p = subparsers.add_parser("read-epub", help="Read an EPUB file aloud")
    epub_p.add_argument("file", metavar="FILE", help="Path to the EPUB file")
    epub_p.add_argument(
        "--chapter",
        type=int,
        default=None,
        metavar="N",
        help="Read a single chapter by index (0-based)",
    )
    epub_p.add_argument(
        "--from-chapter",
        type=int,
        default=None,
        metavar="N",
        help="Read from this chapter index (0-based) to the end",
    )

    return parser


def _connect_player(sock: str) -> MpvPlayer:
    from tagarela.client.player import MpvPlayer as _MpvPlayer
    from tagarela.client.player import _IpcClient  # noqa: PLC0415

    player = _MpvPlayer(sock)
    ipc = _IpcClient(sock)
    ipc.connect()
    player._ipc = ipc
    return player


def _cmd_pause(args: argparse.Namespace) -> int:

    player = _connect_player(_default_socket_path())
    print(player.pause())
    return 0


def _cmd_resume(args: argparse.Namespace) -> int:

    player = _connect_player(_default_socket_path())
    print(player.resume())
    return 0


def _cmd_stop(args: argparse.Namespace) -> int:

    player = _connect_player(_default_socket_path())
    print(player.stop())
    return 0


def _cmd_speed(args: argparse.Namespace) -> int:

    player = _connect_player(_default_socket_path())
    print(player.set_speed(args.x))
    return 0


def _cmd_serve(args: argparse.Namespace) -> int:
    try:
        from tagarela.server.app import run_server  # noqa: PLC0415
    except ImportError:
        print(
            "tagarela serve: server package not available — install tagarela-tts[server]",
            file=sys.stderr,
        )
        return 1
    run_server(host=args.host, port=args.port, warm=not args.no_warm)
    return 0


def _cmd_speak(args: argparse.Namespace) -> int:
    from tagarela.client.speak import run_speak  # noqa: PLC0415
    from tagarela.config import load_settings  # noqa: PLC0415

    settings = load_settings(args.config)
    return run_speak(settings, source=args.source, speed=args.speed)


def _cmd_synth(args: argparse.Namespace) -> int:
    from tagarela.client.pipe import run_pipe  # noqa: PLC0415
    from tagarela.config import load_settings  # noqa: PLC0415

    settings = load_settings(args.config)
    speed = args.speed
    if args.speed_percent is not None:
        speed = args.speed_percent / 100.0
    return run_pipe(settings, source=args.source, speed=speed, raw=args.raw)


def _cmd_warmup(args: argparse.Namespace) -> int:
    try:
        from tagarela.server.app import warmup_models  # noqa: PLC0415
    except ImportError:
        print(
            "tagarela warmup: server package not available — install tagarela-tts[server]",
            file=sys.stderr,
        )
        return 1
    warmup_models()
    return 0


def _cmd_doctor(args: argparse.Namespace) -> int:
    from tagarela.client.doctor import run_doctor  # noqa: PLC0415

    return run_doctor()


def _cmd_read_epub(args: argparse.Namespace) -> int:
    from tagarela.client.read_epub import run_read_epub  # noqa: PLC0415
    from tagarela.config import load_settings  # noqa: PLC0415

    settings = load_settings(args.config)
    return run_read_epub(
        settings,
        args.file,
        chapter=args.chapter,
        from_chapter=args.from_chapter,
    )


_DISPATCH = {
    "pause": _cmd_pause,
    "resume": _cmd_resume,
    "stop": _cmd_stop,
    "speed": _cmd_speed,
    "serve": _cmd_serve,
    "speak": _cmd_speak,
    "synth": _cmd_synth,
    "warmup": _cmd_warmup,
    "doctor": _cmd_doctor,
    "read-epub": _cmd_read_epub,
}


def main(argv: Sequence[str] | None = None) -> int:
    parser = _make_parser()
    args = parser.parse_args(list(argv) if argv is not None else None)

    command: str | None = getattr(args, "command", None)
    if not command:
        parser.print_help()
        return 0

    if args.config is not None:
        from tagarela.config import load_settings  # noqa: PLC0415

        load_settings(args.config)

    handler = _DISPATCH.get(command)
    if handler is None:
        parser.print_usage(sys.stderr)
        print(f"tagarela: unknown command {command!r}", file=sys.stderr)
        return 2

    try:
        return handler(args)
    except Exception as exc:  # noqa: BLE001
        print(f"tagarela {command}: error: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
