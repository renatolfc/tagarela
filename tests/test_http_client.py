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
    def log_message(self, *args: object) -> None:  # noqa: ANN002
        pass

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
