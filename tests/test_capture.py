from __future__ import annotations

import subprocess

import pytest

import tagarela.client.capture as capture
from tagarela.client.capture import ClipboardBackend, get_text


class _FakeResult:
    def __init__(self, stdout: str, returncode: int = 0) -> None:
        self.stdout = stdout
        self.returncode = returncode


def _x11_backend() -> ClipboardBackend:
    return ClipboardBackend(name="x11", tool="/usr/bin/xclip")


def test_get_text_passes_timeout_and_errors(monkeypatch: pytest.MonkeyPatch) -> None:
    captured: dict[str, object] = {}

    def fake_run(cmd: list[str], **kwargs: object) -> _FakeResult:
        captured.update(kwargs)
        return _FakeResult(stdout="hi")

    monkeypatch.setattr(capture, "_backend_for_session", _x11_backend)
    monkeypatch.setattr(subprocess, "run", fake_run)

    assert get_text("clipboard") == "hi"
    assert captured["timeout"] == capture._CLIPBOARD_TIMEOUT
    assert captured["errors"] == "replace"


def test_get_text_returns_empty_on_timeout(monkeypatch: pytest.MonkeyPatch) -> None:
    def fake_run(cmd: list[str], **kwargs: object) -> _FakeResult:
        raise subprocess.TimeoutExpired(cmd, 1)

    monkeypatch.setattr(capture, "_backend_for_session", _x11_backend)
    monkeypatch.setattr(subprocess, "run", fake_run)

    assert get_text("clipboard") == ""
