from __future__ import annotations

import io
from collections.abc import Iterable
from typing import Any

from tagarela.client.http_client import ServerError, ServerUnavailableError
from tagarela.client.pipe import pipe_text, run_pipe
from tagarela.protocol import wav_stream_header

_HEADER = wav_stream_header()
_PCM = b"\x01\x02\x03\x04\x05\x06"


def test_empty_text_returns_zero_without_stream(tmp_settings: Any) -> None:
    stream_called = False

    def stream_fn(*_args: object, **_kwargs: object) -> Iterable[bytes]:
        nonlocal stream_called
        stream_called = True
        return iter(())

    out = io.BytesIO()
    result = pipe_text(tmp_settings, "  \n\t ", out=out, stream_fn=stream_fn)

    assert result == 0
    assert out.getvalue() == b""
    assert not stream_called


def test_streams_wav_to_out(tmp_settings: Any) -> None:
    seen: dict[str, object] = {}

    def stream_fn(
        settings: object,
        text: str,
        request_id: str,
        *,
        speed: float,
    ) -> Iterable[bytes]:
        seen.update(settings=settings, text=text, request_id=request_id, speed=speed)
        return iter([_HEADER, _PCM])

    out = io.BytesIO()
    result = pipe_text(
        tmp_settings,
        "hello",
        request_id="rid-1",
        out=out,
        stream_fn=stream_fn,
    )

    assert result == 0
    assert out.getvalue() == _HEADER + _PCM
    assert seen == {
        "settings": tmp_settings,
        "text": "hello",
        "request_id": "rid-1",
        "speed": 1.0,
    }


def test_raw_strips_wav_header(tmp_settings: Any) -> None:
    def stream_fn(*_args: object, **_kwargs: object) -> Iterable[bytes]:
        return iter([_HEADER + _PCM])

    out = io.BytesIO()
    result = pipe_text(tmp_settings, "hello", raw=True, out=out, stream_fn=stream_fn)

    assert result == 0
    assert out.getvalue() == _PCM


def test_raw_header_split_across_chunks(tmp_settings: Any) -> None:
    def stream_fn(*_args: object, **_kwargs: object) -> Iterable[bytes]:
        return iter([_HEADER[:30], _HEADER[30:] + _PCM])

    out = io.BytesIO()
    result = pipe_text(tmp_settings, "hello", raw=True, out=out, stream_fn=stream_fn)

    assert result == 0
    assert out.getvalue() == _PCM


def test_raw_header_chunk_exactly_consumes_skip(tmp_settings: Any) -> None:
    def stream_fn(*_args: object, **_kwargs: object) -> Iterable[bytes]:
        return iter([_HEADER[:10], _HEADER[10:], _PCM])

    out = io.BytesIO()
    result = pipe_text(tmp_settings, "hello", raw=True, out=out, stream_fn=stream_fn)

    assert result == 0
    assert out.getvalue() == _PCM


def test_explicit_speed_passed_through(tmp_settings: Any) -> None:
    seen: dict[str, object] = {}

    def stream_fn(
        _settings: object,
        _text: str,
        _request_id: str,
        *,
        speed: float,
    ) -> Iterable[bytes]:
        seen["speed"] = speed
        return iter([_HEADER])

    pipe_text(tmp_settings, "hello", speed=1.7, out=io.BytesIO(), stream_fn=stream_fn)

    assert seen["speed"] == 1.7


def test_server_unavailable_prints_to_stderr_returns_one(
    tmp_settings: Any, capsys: Any
) -> None:
    def stream_fn(*_args: object, **_kwargs: object) -> Iterable[bytes]:
        raise ServerUnavailableError("connection refused")

    out = io.BytesIO()
    result = pipe_text(tmp_settings, "hello", out=out, stream_fn=stream_fn)

    assert result == 1
    assert out.getvalue() == b""
    captured = capsys.readouterr()
    assert captured.out == ""
    assert "server not running" in captured.err
    assert "tagarela serve" in captured.err


def test_server_error_prints_code_and_message_returns_one(
    tmp_settings: Any, capsys: Any
) -> None:
    def stream_fn(*_args: object, **_kwargs: object) -> Iterable[bytes]:
        raise ServerError("EMPTY_TEXT", "no text supplied")

    result = pipe_text(tmp_settings, "hello", out=io.BytesIO(), stream_fn=stream_fn)

    assert result == 1
    captured = capsys.readouterr()
    assert "EMPTY_TEXT" in captured.err
    assert "no text supplied" in captured.err


def test_run_pipe_captures_from_source_and_streams(tmp_settings: Any) -> None:
    seen: dict[str, object] = {}

    def get_text(source: str) -> str:
        seen["source"] = source
        return "captured text"

    def stream_fn(
        _settings: object,
        text: str,
        _request_id: str,
        *,
        speed: float,
    ) -> Iterable[bytes]:
        seen["text"] = text
        return iter([_HEADER])

    out = io.BytesIO()
    result = run_pipe(
        tmp_settings,
        source="primary",
        out=out,
        get_text=get_text,
        stream_fn=stream_fn,
    )

    assert result == 0
    assert seen == {"source": "primary", "text": "captured text"}
    assert out.getvalue() == _HEADER
