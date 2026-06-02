from __future__ import annotations

import os
import sys
from unittest.mock import MagicMock, patch

import pytest

from tagarela.cli import _default_socket_path, main

ALL_SUBCOMMANDS = [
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


def test_top_level_help_exits_zero():
    with pytest.raises(SystemExit) as exc_info:
        main(["--help"])
    assert exc_info.value.code == 0


@pytest.mark.parametrize("cmd", ALL_SUBCOMMANDS)
def test_subcommand_help_exits_zero(cmd: str):
    with pytest.raises(SystemExit) as exc_info:
        main([cmd, "--help"])
    assert exc_info.value.code == 0


def test_no_subcommand_returns_zero():
    assert main([]) == 0


def test_torch_not_imported():
    assert "torch" not in sys.modules
    assert "kokoro" not in sys.modules


def test_pause_calls_player_pause():
    mock_player = MagicMock()
    mock_player.pause.return_value = {"error": "success"}

    with patch("tagarela.cli._connect_player", return_value=mock_player):
        result = main(["pause"])

    assert result == 0
    mock_player.pause.assert_called_once()


def test_resume_calls_player_resume():
    mock_player = MagicMock()
    mock_player.resume.return_value = {"error": "success"}

    with patch("tagarela.cli._connect_player", return_value=mock_player):
        result = main(["resume"])

    assert result == 0
    mock_player.resume.assert_called_once()


def test_stop_calls_player_stop():
    mock_player = MagicMock()
    mock_player.stop.return_value = {"error": "success"}

    with patch("tagarela.cli._connect_player", return_value=mock_player):
        result = main(["stop"])

    assert result == 0
    mock_player.stop.assert_called_once()


def test_speed_calls_player_set_speed():
    mock_player = MagicMock()
    mock_player.set_speed.return_value = {"error": "success"}

    with patch("tagarela.cli._connect_player", return_value=mock_player):
        result = main(["speed", "1.5"])

    assert result == 0
    mock_player.set_speed.assert_called_once_with(1.5)


def test_pause_error_returns_nonzero():
    mock_player = MagicMock()
    mock_player.pause.side_effect = RuntimeError("no session")

    with patch("tagarela.cli._connect_player", return_value=mock_player):
        result = main(["pause"])

    assert result == 1


def test_serve_no_server_package_returns_one(capsys):
    with patch.dict(sys.modules, {"tagarela.server": None, "tagarela.server.app": None}):
        result = main(["serve"])
    assert result == 1
    captured = capsys.readouterr()
    assert "server package not available" in captured.err


def test_speak_dispatches_to_run_speak():
    captured_kwargs = {}

    def fake_run_speak(settings, *, source, speed):
        captured_kwargs["source"] = source
        captured_kwargs["speed"] = speed
        return 0

    with patch("tagarela.client.speak.run_speak", fake_run_speak):
        result = main(["speak", "--source", "primary", "--speed", "1.5"])
    assert result == 0
    assert captured_kwargs == {"source": "primary", "speed": 1.5}


def test_doctor_dispatches_to_run_doctor():
    with patch("tagarela.client.doctor.run_doctor", lambda: 0) as _:
        result = main(["doctor"])
    assert result == 0


def test_read_epub_dispatches_to_run_read_epub(tmp_path):
    epub = tmp_path / "book.epub"
    epub.touch()
    seen = {}

    def fake_run_read_epub(settings, file, *, chapter, from_chapter):
        seen["file"] = file
        seen["chapter"] = chapter
        seen["from_chapter"] = from_chapter
        return 0

    with patch("tagarela.client.read_epub.run_read_epub", fake_run_read_epub):
        result = main(["read-epub", str(epub)])
    assert result == 0
    assert seen == {"file": str(epub), "chapter": None, "from_chapter": None}


def test_read_epub_with_chapter(tmp_path):
    epub = tmp_path / "book.epub"
    epub.touch()
    seen = {}

    def fake_run_read_epub(settings, file, *, chapter, from_chapter):
        seen["chapter"] = chapter
        seen["from_chapter"] = from_chapter
        return 0

    with patch("tagarela.client.read_epub.run_read_epub", fake_run_read_epub):
        result = main(["read-epub", str(epub), "--chapter", "3"])
    assert result == 0
    assert seen == {"chapter": 3, "from_chapter": None}


def test_read_epub_with_from_chapter(tmp_path):
    epub = tmp_path / "book.epub"
    epub.touch()
    seen = {}

    def fake_run_read_epub(settings, file, *, chapter, from_chapter):
        seen["chapter"] = chapter
        seen["from_chapter"] = from_chapter
        return 0

    with patch("tagarela.client.read_epub.run_read_epub", fake_run_read_epub):
        result = main(["read-epub", str(epub), "--from-chapter", "2"])
    assert result == 0
    assert seen == {"chapter": None, "from_chapter": 2}


def test_speak_with_source_and_speed():
    seen = {}

    def fake_run_speak(settings, *, source, speed):
        seen["source"] = source
        seen["speed"] = speed
        return 0

    with patch("tagarela.client.speak.run_speak", fake_run_speak):
        result = main(["speak", "--source", "clipboard", "--speed", "1.2"])
    assert result == 0
    assert seen == {"source": "clipboard", "speed": 1.2}


def test_speed_missing_arg_exits_nonzero():
    with pytest.raises(SystemExit) as exc_info:
        main(["speed"])
    assert exc_info.value.code != 0


def test_default_socket_path_xdg(monkeypatch):
    monkeypatch.setenv("XDG_RUNTIME_DIR", "/run/user/1234")
    assert _default_socket_path() == "/run/user/1234/tagarela.sock"


def test_default_socket_path_fallback(monkeypatch):
    monkeypatch.delenv("XDG_RUNTIME_DIR", raising=False)
    uid = os.getuid()
    assert _default_socket_path() == f"/tmp/tagarela-{uid}.sock"
