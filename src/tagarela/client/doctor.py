"""Environment diagnostics for tagarela — no GPU, no [server] extra required."""

from __future__ import annotations

import importlib.util
import shutil
import sys
from dataclasses import dataclass
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from tagarela.config import Settings

__all__ = ["Check", "collect_checks", "render", "run_doctor"]

_SERVER_DEPS = ("torch", "kokoro", "lingua", "numpy", "soundfile", "fastapi")


@dataclass
class Check:
    name: str
    ok: bool
    detail: str
    hint: str = ""
    hard: bool = True


def collect_checks(settings: Settings | None = None) -> list[Check]:
    checks: list[Check] = []

    vi = sys.version_info
    py_ok = (vi.major, vi.minor) >= (3, 10) and (vi.major, vi.minor) < (3, 14)
    checks.append(Check(
        name="Python version",
        ok=py_ok,
        detail=f"{vi.major}.{vi.minor}.{vi.micro}",
        hint="tagarela requires Python >=3.10, <3.14" if not py_ok else "",
        hard=True,
    ))

    espeak = shutil.which("espeak-ng")
    checks.append(Check(
        name="espeak-ng",
        ok=espeak is not None,
        detail=espeak or "not found",
        hint="Install espeak-ng, e.g.: sudo pacman -S espeak-ng (Arch) "
        "or sudo apt install espeak-ng (Debian/Ubuntu)",
        hard=True,
    ))

    mpv = shutil.which("mpv")
    checks.append(Check(
        name="mpv",
        ok=mpv is not None,
        detail=mpv or "not found",
        hint="Install mpv, e.g.: sudo pacman -S mpv (Arch) "
        "or sudo apt install mpv (Debian/Ubuntu)",
        hard=True,
    ))

    try:
        from tagarela.client.capture import _backend_for_session  # noqa: PLC0415
        backend = _backend_for_session()
        checks.append(Check(
            name="clipboard backend",
            ok=True,
            detail=f"{backend.name} ({backend.tool})",
            hard=False,
        ))
    except Exception as exc:  # noqa: BLE001
        checks.append(Check(
            name="clipboard backend",
            ok=False,
            detail="unavailable",
            hint=str(exc),
            hard=False,
        ))

    missing = [dep for dep in _SERVER_DEPS if importlib.util.find_spec(dep) is None]
    if missing:
        checks.append(Check(
            name="server deps",
            ok=False,
            detail=f"missing: {', '.join(missing)}",
            hint="install tagarela-tts[server]",
            hard=False,
        ))
    else:
        checks.append(Check(
            name="server deps",
            ok=True,
            detail="all present",
            hard=False,
        ))

    if importlib.util.find_spec("torch") is not None:
        import torch  # noqa: PLC0415  # pyright: ignore[reportMissingImports]
        if torch.cuda.is_available():
            device_name = torch.cuda.get_device_name(0)
            gpu_detail = f"CUDA available — {device_name}"
        else:
            gpu_detail = "torch present but CUDA unavailable (CPU mode)"
    else:
        gpu_detail = "torch not installed (server extra) — CPU/unknown"
    checks.append(Check(
        name="GPU",
        ok=True,
        detail=gpu_detail,
        hard=False,
    ))

    try:
        if settings is None:
            from tagarela.config import load_settings  # noqa: PLC0415
            settings = load_settings()
        host = settings.server.host
        port = settings.server.port
        n_voices = len(settings.voices)
        checks.append(Check(
            name="config",
            ok=True,
            detail=f"server={host}:{port}, voices={n_voices}",
            hard=True,
        ))
    except Exception as exc:  # noqa: BLE001
        checks.append(Check(
            name="config",
            ok=False,
            detail="invalid",
            hint=str(exc),
            hard=True,
        ))

    return checks


def render(checks: list[Check]) -> str:
    lines: list[str] = ["tagarela doctor\n"]
    for c in checks:
        if c.ok:
            marker = "INFO" if not c.hard else "PASS"
        else:
            marker = "FAIL"
        line = f"  [{marker}] {c.name}: {c.detail}"
        if not c.ok and c.hint:
            line += f"\n         hint: {c.hint}"
        lines.append(line)
    return "\n".join(lines)


def run_doctor(settings: Settings | None = None) -> int:
    checks = collect_checks(settings)
    print(render(checks))
    return 1 if any(not c.ok for c in checks) else 0
