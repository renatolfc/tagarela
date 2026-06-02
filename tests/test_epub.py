from __future__ import annotations

import os
import subprocess
from pathlib import Path

import pytest

import tagarela.client.epub as epub


class _FakeCompleted:
    def __init__(self, stdout: str = "", returncode: int = 0) -> None:
        self.stdout = stdout
        self.returncode = returncode


def test_pandoc_json_uses_absolute_path_and_timeout(monkeypatch: pytest.MonkeyPatch) -> None:
    captured: dict[str, object] = {}

    def fake_run(cmd: list[str], **kwargs: object) -> _FakeCompleted:
        captured["cmd"] = cmd
        captured["kwargs"] = kwargs
        return _FakeCompleted(stdout="{}")

    monkeypatch.setattr(epub, "_PANDOC", "/usr/bin/pandoc")
    monkeypatch.setattr(subprocess, "run", fake_run)

    epub._pandoc_json("-rf evil.epub")

    cmd = captured["cmd"]
    assert isinstance(cmd, list)
    path_arg = cmd[1]
    assert os.path.isabs(path_arg)
    assert not path_arg.startswith("-")
    assert captured["kwargs"]["timeout"] == epub._SUBPROCESS_TIMEOUT  # type: ignore[index]


def test_ebook_convert_uses_absolute_path_and_timeout(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    captured: dict[str, object] = {}

    def fake_run(cmd: list[str], **kwargs: object) -> _FakeCompleted:
        captured["cmd"] = cmd
        captured["kwargs"] = kwargs
        Path(cmd[-1]).write_text("converted text")
        return _FakeCompleted()

    monkeypatch.setattr(epub, "_EBOOK_CONVERT", "/usr/bin/ebook-convert")
    monkeypatch.setattr(subprocess, "run", fake_run)

    out = epub._ebook_convert_plain("-x.epub")

    assert out == "converted text"
    cmd = captured["cmd"]
    assert isinstance(cmd, list)
    path_arg = cmd[1]
    assert os.path.isabs(path_arg)
    assert not path_arg.startswith("-")
    assert captured["kwargs"]["timeout"] == epub._SUBPROCESS_TIMEOUT  # type: ignore[index]


def test_load_wraps_subprocess_timeout_in_epub_tool_error(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def fake_run(cmd: list[str], **kwargs: object) -> _FakeCompleted:
        raise subprocess.TimeoutExpired(cmd, kwargs.get("timeout"))

    monkeypatch.setattr(epub, "_PANDOC", "/usr/bin/pandoc")
    monkeypatch.setattr(epub, "_EBOOK_CONVERT", None)
    monkeypatch.setattr(subprocess, "run", fake_run)
    epub._cache.clear()

    with pytest.raises(epub.EpubToolError):
        epub.list_chapters("book.epub")
