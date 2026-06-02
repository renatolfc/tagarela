"""Tests for tagarela.client.player resource reaping on error paths."""

from __future__ import annotations

from typing import TYPE_CHECKING
from unittest.mock import MagicMock

import pytest

from tagarela.client import player

if TYPE_CHECKING:
    import pathlib
    from collections.abc import Sequence


def _make_proc(write_side_effect: Sequence[object] | None = None) -> MagicMock:
    proc = MagicMock()
    proc.stdin = MagicMock()
    if write_side_effect is not None:
        proc.stdin.write.side_effect = write_side_effect
    proc.poll.return_value = None
    proc.wait.return_value = 0
    return proc


def test_feed_stream_connect_failure_reaps_process(
    monkeypatch: pytest.MonkeyPatch, tmp_path: pathlib.Path
) -> None:
    monkeypatch.setattr(player, "_CONNECT_RETRIES", 2)
    monkeypatch.setattr(player, "_CONNECT_DELAY", 0)
    monkeypatch.setattr(player, "_require_mpv", lambda: "mpv")
    proc = _make_proc()
    monkeypatch.setattr(player.subprocess, "Popen", lambda *a, **k: proc)
    monkeypatch.setattr(
        player._IpcClient,
        "connect",
        lambda self: (_ for _ in ()).throw(ConnectionRefusedError()),
    )

    p = player.MpvPlayer(str(tmp_path / "mpv.sock"))
    with pytest.raises(RuntimeError, match="Could not connect"):
        p.feed_stream(iter([b"data"]))

    proc.kill.assert_called_once()
    proc.wait.assert_called()
    assert p._proc is None
    assert p._ipc is None


def test_feed_stream_midstream_write_error_reaps_process(
    monkeypatch: pytest.MonkeyPatch, tmp_path: pathlib.Path
) -> None:
    monkeypatch.setattr(player, "_require_mpv", lambda: "mpv")
    proc = _make_proc(write_side_effect=[None, BrokenPipeError("broken")])
    monkeypatch.setattr(player.subprocess, "Popen", lambda *a, **k: proc)
    monkeypatch.setattr(player._IpcClient, "connect", lambda self: None)

    p = player.MpvPlayer(str(tmp_path / "mpv.sock"))
    with pytest.raises(BrokenPipeError):
        p.feed_stream(iter([b"chunk1", b"chunk2"]))

    proc.kill.assert_called_once()
    proc.wait.assert_called()
    assert p._proc is None
    assert p._ipc is None


def test_feed_stream_success_leaves_process_running(
    monkeypatch: pytest.MonkeyPatch, tmp_path: pathlib.Path
) -> None:
    monkeypatch.setattr(player, "_require_mpv", lambda: "mpv")
    proc = _make_proc()
    monkeypatch.setattr(player.subprocess, "Popen", lambda *a, **k: proc)
    monkeypatch.setattr(player._IpcClient, "connect", lambda self: None)

    p = player.MpvPlayer(str(tmp_path / "mpv.sock"))
    p.feed_stream(iter([b"chunk1", b"chunk2"]))

    proc.kill.assert_not_called()
    proc.stdin.close.assert_called_once()
    assert p._proc is proc
