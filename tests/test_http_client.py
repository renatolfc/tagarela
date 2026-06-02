"""Tests for tagarela.client.http_client."""

from __future__ import annotations

import json
import socket
import threading
import time
from collections.abc import Generator
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import TYPE_CHECKING

import pytest

from tagarela.client.http_client import (
    ServerError,
    ServerUnavailableError,
    stream_speak,
    stream_speak_with_spans,
)
from tagarela.config import ServerConfig, Settings
from tagarela.protocol import SpanInfo, encode_spans_header

if TYPE_CHECKING:
    pass

_CHUNK_COUNT = 5
_CHUNK_BYTES = b"audio_chunk_"


def _make_settings(port: int) -> Settings:
    settings = Settings()
    settings.server = ServerConfig(host="127.0.0.1", port=port)
    return settings


def _free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


class _StreamingHandler(BaseHTTPRequestHandler):
    statuses: dict[str, dict[str, object]] = {}

    def log_message(self, *args: object) -> None:  # noqa: ANN002
        pass

    def do_GET(self) -> None:
        prefix = "/requests/"
        if not self.path.startswith(prefix):
            self.send_response(404)
            self.end_headers()
            return
        request_id = self.path.removeprefix(prefix)
        status = self.__class__.statuses.get(request_id)
        if status is None:
            self.send_response(404)
            self.end_headers()
            return
        body = json.dumps(status).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_POST(self) -> None:
        if self.path == "/speak":
            self.send_response(200)
            self.send_header("Content-Type", "application/octet-stream")
            self.send_header("Transfer-Encoding", "chunked")
            self.end_headers()
            for i in range(_CHUNK_COUNT):
                data = _CHUNK_BYTES + str(i).encode()
                self.wfile.write(f"{len(data):x}\r\n".encode())
                self.wfile.write(data + b"\r\n")
                self.wfile.flush()
                time.sleep(0.01)
            self.wfile.write(b"0\r\n\r\n")
            self.wfile.flush()

        elif self.path == "/speak_with_spans":
            spans = [SpanInfo(language="english", voice="af_heart", start=0, end=5)]
            self.send_response(200)
            self.send_header("Content-Type", "application/octet-stream")
            self.send_header("X-Tagarela-Spans", encode_spans_header(spans))
            self.send_header("Transfer-Encoding", "chunked")
            self.end_headers()
            data = b"spandata"
            self.wfile.write(f"{len(data):x}\r\n".encode())
            self.wfile.write(data + b"\r\n")
            self.wfile.write(b"0\r\n\r\n")
            self.wfile.flush()

        elif self.path == "/speak_error":
            body = json.dumps({"code": "EMPTY_TEXT", "message": "no text"}).encode()
            self.send_response(400)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
        else:
            self.send_response(404)
            self.end_headers()


class _PatchedStreamingHandler(_StreamingHandler):
    _path_override: str = "/speak"

    def do_POST(self) -> None:
        self.path = self.__class__._path_override
        super().do_POST()


@pytest.fixture(scope="module")
def streaming_server() -> Generator[int, None, None]:
    server = ThreadingHTTPServer(("127.0.0.1", 0), _StreamingHandler)
    port: int = server.server_address[1]
    t = threading.Thread(target=server.serve_forever, daemon=True)
    t.start()
    yield port
    server.shutdown()


def test_chunks_arrive_progressively(streaming_server: int) -> None:
    settings = _make_settings(streaming_server)
    chunks = list(stream_speak(settings, "hello", "req-1"))
    payloads = b"".join(chunks)
    for i in range(_CHUNK_COUNT):
        assert _CHUNK_BYTES + str(i).encode() in payloads


def test_chunk_count(streaming_server: int) -> None:
    settings = _make_settings(streaming_server)
    chunks = list(stream_speak(settings, "hello", "req-2"))
    assert len(chunks) == _CHUNK_COUNT


def test_connection_refused_raises_server_unavailable() -> None:
    port = _free_port()
    settings = _make_settings(port)
    with pytest.raises(ServerUnavailableError) as exc_info:
        list(stream_speak(settings, "hello", "req-err"))
    assert "tagarela serve" in str(exc_info.value)


def test_error_response_raises_server_error(streaming_server: int) -> None:
    class ErrorHandler(_StreamingHandler):
        def do_POST(self) -> None:
            self.path = "/speak_error"
            super().do_POST()

    err_server = ThreadingHTTPServer(("127.0.0.1", 0), ErrorHandler)
    err_port = err_server.server_address[1]
    t = threading.Thread(target=err_server.serve_forever, daemon=True)
    t.start()
    try:
        err_settings = _make_settings(err_port)
        with pytest.raises(ServerError) as exc_info:
            list(stream_speak(err_settings, "", "req-err2"))
        assert exc_info.value.code == "EMPTY_TEXT"
        assert "no text" in exc_info.value.message
    finally:
        err_server.shutdown()


def test_stream_speak_with_spans(streaming_server: tuple[int, object]) -> None:
    class SpanHandler(_StreamingHandler):
        def do_POST(self) -> None:
            self.path = "/speak_with_spans"
            super().do_POST()

    span_server = ThreadingHTTPServer(("127.0.0.1", 0), SpanHandler)
    span_port = span_server.server_address[1]
    t = threading.Thread(target=span_server.serve_forever, daemon=True)
    t.start()
    try:
        settings = _make_settings(span_port)
        spans, audio_iter = stream_speak_with_spans(settings, "hi", "req-spans")
        assert len(spans) == 1
        assert spans[0].language == "english"
        audio = b"".join(audio_iter)
        assert audio == b"spandata"
    finally:
        span_server.shutdown()


def test_generator_close_does_not_hang(streaming_server: int) -> None:
    settings = _make_settings(streaming_server)
    gen = stream_speak(settings, "hello", "req-close")
    next(gen)
    gen.close()


def test_stream_speak_with_spans_connection_refused() -> None:
    port = _free_port()
    settings = _make_settings(port)
    with pytest.raises(ServerUnavailableError) as exc_info:
        stream_speak_with_spans(settings, "hello", "req-refused")
    assert "tagarela serve" in str(exc_info.value)


def test_stream_speak_with_spans_error_response() -> None:
    class ErrorHandler(_StreamingHandler):
        def do_POST(self) -> None:
            self.path = "/speak_error"
            super().do_POST()

    err_server = ThreadingHTTPServer(("127.0.0.1", 0), ErrorHandler)
    err_port = err_server.server_address[1]
    t = threading.Thread(target=err_server.serve_forever, daemon=True)
    t.start()
    try:
        err_settings = _make_settings(err_port)
        with pytest.raises(ServerError) as exc_info:
            stream_speak_with_spans(err_settings, "", "req-err-spans")
        assert exc_info.value.code == "EMPTY_TEXT"
    finally:
        err_server.shutdown()


def test_stream_speak_with_spans_missing_header_returns_empty_spans() -> None:
    class NoSpanHeaderHandler(_StreamingHandler):
        def do_POST(self) -> None:
            self.send_response(200)
            self.send_header("Content-Type", "application/octet-stream")
            self.send_header("Transfer-Encoding", "chunked")
            self.end_headers()
            data = b"audiodata"
            self.wfile.write(f"{len(data):x}\r\n".encode())
            self.wfile.write(data + b"\r\n")
            self.wfile.write(b"0\r\n\r\n")
            self.wfile.flush()

    srv = ThreadingHTTPServer(("127.0.0.1", 0), NoSpanHeaderHandler)
    srv_port = srv.server_address[1]
    t = threading.Thread(target=srv.serve_forever, daemon=True)
    t.start()
    try:
        settings = _make_settings(srv_port)
        spans, audio_iter = stream_speak_with_spans(settings, "hello", "req-nospans")
        assert spans == []
        assert b"audiodata" in b"".join(audio_iter)
    finally:
        srv.shutdown()


def test_stream_speak_terminal_error_raises_server_error() -> None:
    class StatusErrorHandler(_StreamingHandler):
        statuses = {
            "req-terminal-oom": {
                "request_id": "req-terminal-oom",
                "state": "error",
                "error": {"code": "GPU_OOM", "message": "CUDA out of memory"},
            }
        }

    srv = ThreadingHTTPServer(("127.0.0.1", 0), StatusErrorHandler)
    srv_port = srv.server_address[1]
    t = threading.Thread(target=srv.serve_forever, daemon=True)
    t.start()
    try:
        settings = _make_settings(srv_port)
        with pytest.raises(ServerError) as exc_info:
            list(stream_speak(settings, "hello", "req-terminal-oom"))
        assert exc_info.value.code == "GPU_OOM"
        assert "out of memory" in exc_info.value.message
    finally:
        srv.shutdown()


def test_stream_speak_with_spans_terminal_cancelled_raises_server_error() -> None:
    class StatusCancelledHandler(_StreamingHandler):
        statuses = {
            "req-terminal-cancelled": {
                "request_id": "req-terminal-cancelled",
                "state": "cancelled",
                "error": {"code": "CANCELLED", "message": "request cancelled"},
            }
        }

        def do_POST(self) -> None:
            self.path = "/speak_with_spans"
            super().do_POST()

    srv = ThreadingHTTPServer(("127.0.0.1", 0), StatusCancelledHandler)
    srv_port = srv.server_address[1]
    t = threading.Thread(target=srv.serve_forever, daemon=True)
    t.start()
    try:
        settings = _make_settings(srv_port)
        spans, audio_iter = stream_speak_with_spans(settings, "hello", "req-terminal-cancelled")
        assert len(spans) == 1
        with pytest.raises(ServerError) as exc_info:
            b"".join(audio_iter)
        assert exc_info.value.code == "CANCELLED"
    finally:
        srv.shutdown()


def test_stream_speak_with_spans_terminal_generic_error_raises_server_error() -> None:
    class StatusGenericErrorHandler(_StreamingHandler):
        statuses = {
            "req-terminal-unknown": {
                "request_id": "req-terminal-unknown",
                "state": "error",
                "error": {"code": "UNKNOWN", "message": "boom"},
            }
        }

        def do_POST(self) -> None:
            self.path = "/speak_with_spans"
            super().do_POST()

    srv = ThreadingHTTPServer(("127.0.0.1", 0), StatusGenericErrorHandler)
    srv_port = srv.server_address[1]
    t = threading.Thread(target=srv.serve_forever, daemon=True)
    t.start()
    try:
        settings = _make_settings(srv_port)
        _spans, audio_iter = stream_speak_with_spans(settings, "hello", "req-terminal-unknown")
        with pytest.raises(ServerError) as exc_info:
            b"".join(audio_iter)
        assert exc_info.value.code == "UNKNOWN"
        assert exc_info.value.message == "boom"
    finally:
        srv.shutdown()


def test_stream_speak_terminal_completed_does_not_raise() -> None:
    class StatusCompletedHandler(_StreamingHandler):
        statuses = {
            "req-terminal-completed": {
                "request_id": "req-terminal-completed",
                "state": "completed",
                "error": None,
            }
        }

    srv = ThreadingHTTPServer(("127.0.0.1", 0), StatusCompletedHandler)
    srv_port = srv.server_address[1]
    t = threading.Thread(target=srv.serve_forever, daemon=True)
    t.start()
    try:
        settings = _make_settings(srv_port)
        chunks = list(stream_speak(settings, "hello", "req-terminal-completed"))
        assert chunks
    finally:
        srv.shutdown()


def test_stream_speak_missing_terminal_status_does_not_raise(streaming_server: int) -> None:
    settings = _make_settings(streaming_server)
    chunks = list(stream_speak(settings, "hello", "req-status-missing"))
    assert chunks


def test_stream_speak_with_spans_header_failure_closes_client(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """If span-header processing fails, the response and client must be closed.

    Regression for a resource leak where an exception raised after the eager
    ``client.send(stream=True)`` (but before returning the audio iterator) left
    the httpx connection open because nothing closed it.
    """
    import httpx

    from tagarela.client import http_client

    class SpanHandler(_StreamingHandler):
        def do_POST(self) -> None:
            self.path = "/speak_with_spans"
            super().do_POST()

    srv = ThreadingHTTPServer(("127.0.0.1", 0), SpanHandler)
    srv_port = srv.server_address[1]
    t = threading.Thread(target=srv.serve_forever, daemon=True)
    t.start()

    created: list[httpx.Client] = []
    real_client_cls = httpx.Client

    class _TrackingClient(real_client_cls):  # type: ignore[misc, valid-type]
        def __init__(self, *args: object, **kwargs: object) -> None:
            super().__init__(*args, **kwargs)
            created.append(self)

    def _boom(_raw: str) -> list[SpanInfo]:
        raise ValueError("malformed spans header")

    monkeypatch.setattr(http_client.httpx, "Client", _TrackingClient)
    monkeypatch.setattr(http_client, "decode_spans_header", _boom)

    try:
        settings = _make_settings(srv_port)
        with pytest.raises(ValueError, match="malformed spans header"):
            stream_speak_with_spans(settings, "hello", "req-leak")
        assert created, "expected an httpx.Client to be constructed"
        assert all(c.is_closed for c in created)
    finally:
        srv.shutdown()
