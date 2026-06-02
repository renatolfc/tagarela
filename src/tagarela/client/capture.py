"""Text capture from stdin, PRIMARY selection, or CLIPBOARD.

Detects X11 vs Wayland automatically and delegates to the appropriate
clipboard tool. Stdlib only — safe to import on the client side without
any server/GPU dependencies.

Backend shape
-------------
``_backend_for_session()`` returns a ``ClipboardBackend`` namedtuple with
two fields:

* ``name`` (str): human-readable name, e.g. ``"wayland"`` or ``"x11"``.
* ``tool`` (str): the executable that will be called, e.g. ``"wl-paste"``
  or ``"xclip"`` or ``"xsel"``.
"""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
from typing import NamedTuple

__all__ = [
    "get_text",
    "_backend_for_session",
    "CaptureBackendError",
    "ClipboardBackend",
]

_CLIPBOARD_TIMEOUT = 10


class CaptureBackendError(RuntimeError):
    """Raised when the required clipboard tool is not installed."""


class ClipboardBackend(NamedTuple):
    """Describes the clipboard backend chosen for the current session.

    Attributes
    ----------
    name:
        Session type: ``"wayland"`` or ``"x11"``.
    tool:
        Executable that will be invoked, e.g. ``"wl-paste"``, ``"xclip"``,
        or ``"xsel"``.
    """

    name: str
    tool: str


def _backend_for_session() -> ClipboardBackend:
    """Return the clipboard backend appropriate for the running display session.

    Detection order
    ---------------
    1. ``$WAYLAND_DISPLAY`` set → Wayland; requires ``wl-paste`` (package
       ``wl-clipboard``).
    2. ``$DISPLAY`` set → X11; prefers ``xclip``, falls back to ``xsel``.
    3. Neither set → raises :class:`CaptureBackendError`.

    Returns
    -------
    ClipboardBackend
        A namedtuple with ``.name`` (session type) and ``.tool``
        (executable path/name).
    """
    if os.environ.get("WAYLAND_DISPLAY"):
        tool = shutil.which("wl-paste")
        if tool is None:
            raise CaptureBackendError(
                "wl-paste not found. Install it with: sudo apt install wl-clipboard"
                " (or equivalent for your distro)."
            )
        return ClipboardBackend(name="wayland", tool=tool)

    if os.environ.get("DISPLAY"):
        tool = shutil.which("xclip")
        if tool is not None:
            return ClipboardBackend(name="x11", tool=tool)
        tool = shutil.which("xsel")
        if tool is not None:
            return ClipboardBackend(name="x11", tool=tool)
        raise CaptureBackendError(
            "Neither xclip nor xsel found. Install one with: sudo apt install xclip"
            " (or xsel)."
        )

    raise CaptureBackendError(
        "No display session detected ($WAYLAND_DISPLAY and $DISPLAY are both unset)."
        " Cannot access the clipboard without a display."
    )


def _build_command(backend: ClipboardBackend, source: str) -> list[str]:
    """Build the argv list for the clipboard tool.

    Parameters
    ----------
    backend:
        As returned by :func:`_backend_for_session`.
    source:
        ``"primary"`` or ``"clipboard"``.

    Returns
    -------
    list[str]
        Argument list safe for ``subprocess.run``.
    """
    tool_name = os.path.basename(backend.tool)

    if backend.name == "wayland":
        cmd = [backend.tool, "--no-newline"]
        if source == "primary":
            cmd.append("--primary")
        return cmd

    if tool_name == "xclip":
        selection = "clipboard" if source == "clipboard" else "primary"
        return [backend.tool, "-selection", selection, "-o"]

    if source == "clipboard":
        return [backend.tool, "-b"]
    return [backend.tool, "-p"]


def get_text(source: str) -> str:
    """Retrieve text from *source*.

    Parameters
    ----------
    source:
        One of ``"stdin"``, ``"primary"``, or ``"clipboard"``.

    Returns
    -------
    str
        The captured text, or ``""`` when the selection is empty.

    Raises
    ------
    ValueError
        If *source* is not one of the accepted values.
    CaptureBackendError
        If the required display tool is missing.
    """
    if source not in {"stdin", "primary", "clipboard"}:
        raise ValueError(
            f"Invalid source {source!r}. Must be one of 'stdin', 'primary',"
            " 'clipboard'."
        )

    if source == "stdin":
        return sys.stdin.read()

    backend = _backend_for_session()
    cmd = _build_command(backend, source)

    try:
        result = subprocess.run(  # noqa: S603
            cmd,
            capture_output=True,
            text=True,
            errors="replace",
            timeout=_CLIPBOARD_TIMEOUT,
        )
    except subprocess.TimeoutExpired:
        return ""

    if result.returncode != 0:
        return ""

    return result.stdout
