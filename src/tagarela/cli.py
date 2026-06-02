"""Command line interface for tagarela."""

from __future__ import annotations

import argparse
from collections.abc import Sequence


def _make_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="tagarela", description="tagarela CLI")
    subparsers = parser.add_subparsers(dest="command")

    commands = [
        "serve",
        "speak",
        "pause",
        "resume",
        "stop",
        "speed",
        "warmup",
        "doctor",
        "read-epub",
    ]

    for name in commands:
        subparser = subparsers.add_parser(name, help=f"{name} command")
        subparser.set_defaults(command=name)

    return parser


def main(argv: Sequence[str] | None = None) -> int:
    parser = _make_parser()
    args = parser.parse_args(argv)

    if not getattr(args, "command", None):
        parser.print_help()
        return 0

    print(f"{args.command}: not yet implemented")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
