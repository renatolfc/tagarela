from __future__ import annotations

import threading
import time
from collections.abc import Iterator

import pytest
from fastapi.testclient import TestClient

from tagarela.config import Settings
from tagarela.protocol import SpanInfo, decode_spans_header
from tagarela.server.app import _resolve_bind, create_app
from tagarela.server.engine import GpuOomError


def test_health_returns_fake_engine_status(monkeypatch, tmp_settings: Settings) -> None:
    monkeypatch.setenv("TAGARELA_FAKE_ENGINE", "1")
    client = TestClient(create_app(tmp_settings))

    response = client.get("/health")

    assert response.status_code == 200
    assert response.json() == {"ready": True, "device": "cpu"}


def test_latest_speak_cancels_previous_request(monkeypatch, tmp_settings: Settings) -> None:
    monkeypatch.setenv("TAGARELA_FAKE_ENGINE", "1")
    client = TestClient(create_app(tmp_settings))
    first_size = 0

    def read_first() -> None:
        nonlocal first_size
        with client.stream(
            "POST",
            "/speak",
            json={"text": "first", "request_id": "req-1"},
        ) as response:
            for chunk in response.iter_bytes():
                first_size += len(chunk)

    thread = threading.Thread(target=read_first)
    thread.start()
    time.sleep(0.05)

    with client.stream(
        "POST",
        "/speak",
        json={"text": "second", "request_id": "req-2"},
    ) as response:
        second = b"".join(response.iter_bytes())

    thread.join(timeout=2)

    full_size = 44 + (40 * 4096)
    assert not thread.is_alive()
    assert len(second) == full_size
    assert first_size < full_size


def test_duplicate_inflight_request_id_returns_409(
    monkeypatch, tmp_settings: Settings
) -> None:
    monkeypatch.setenv("TAGARELA_FAKE_ENGINE", "1")
    client = TestClient(create_app(tmp_settings))
    first_size = 0

    def read_first() -> None:
        nonlocal first_size
        with client.stream(
            "POST",
            "/speak",
            json={"text": "first", "request_id": "dup"},
        ) as response:
            for chunk in response.iter_bytes():
                first_size += len(chunk)

    thread = threading.Thread(target=read_first)
    thread.start()
    time.sleep(0.05)

    response = client.post("/speak", json={"text": "second", "request_id": "dup"})

    thread.join(timeout=2)

    full_size = 44 + (40 * 4096)
    assert response.status_code == 409
    assert response.json()["code"] == "DUPLICATE_REQUEST_ID"
    assert not thread.is_alive()
    assert first_size == full_size


def test_empty_text_returns_400(monkeypatch, tmp_settings: Settings) -> None:
    monkeypatch.setenv("TAGARELA_FAKE_ENGINE", "1")
    client = TestClient(create_app(tmp_settings))

    response = client.post("/speak", json={"text": "   ", "request_id": "req-1"})

    assert response.status_code == 400
    assert response.json()["code"] == "EMPTY_TEXT"


def test_oversized_text_returns_400(monkeypatch, tmp_settings: Settings) -> None:
    monkeypatch.setenv("TAGARELA_FAKE_ENGINE", "1")
    tmp_settings.server.max_text_length = 32
    client = TestClient(create_app(tmp_settings))

    response = client.post(
        "/speak",
        json={"text": "x" * 33, "request_id": "req-big"},
    )

    assert response.status_code == 400
    assert response.json()["code"] == "TEXT_TOO_LONG"


def test_text_at_limit_is_accepted(monkeypatch, tmp_settings: Settings) -> None:
    monkeypatch.setenv("TAGARELA_FAKE_ENGINE", "1")
    tmp_settings.server.max_text_length = 32
    client = TestClient(create_app(tmp_settings))

    response = client.post(
        "/speak",
        json={"text": "x" * 32, "request_id": "req-edge"},
    )

    assert response.status_code == 200


def test_speak_includes_decodable_spans_header(monkeypatch, tmp_settings: Settings) -> None:
    monkeypatch.setenv("TAGARELA_FAKE_ENGINE", "1")
    client = TestClient(create_app(tmp_settings))

    response = client.post("/speak", json={"text": "olá", "request_id": "req-1"})

    assert response.status_code == 200
    spans = decode_spans_header(response.headers["X-Tagarela-Spans"])
    assert len(spans) >= 1
    assert spans[0].start == 0
    assert spans[0].end == 3


def test_resolve_bind_defaults_to_loopback(tmp_settings: Settings) -> None:
    tmp_settings.server.host = "0.0.0.0"

    assert _resolve_bind(tmp_settings, None, None) == ("127.0.0.1", tmp_settings.server.port)
    assert _resolve_bind(tmp_settings, "0.0.0.0", 1234) == ("0.0.0.0", 1234)


class _OomEngine:
    ready = True
    device = "cpu"

    def synthesize_span(
        self,
        text: str,
        lang_code: str,
        voice: str,
        speed: float = 1.0,
    ) -> Iterator[bytes]:
        raise GpuOomError("CUDA out of memory during synthesis")
        yield b""


class _OomSegmenter:
    def __init__(self, settings: Settings) -> None:
        self._settings = settings

    def segment(self, text: str) -> list[SpanInfo]:
        voice_cfg = self._settings.voices[self._settings.default_language]
        return [
            SpanInfo(
                language=self._settings.default_language,
                voice=voice_cfg.voice,
                start=0,
                end=len(text),
            )
        ]


def test_gpu_oom_during_synthesis_stream_is_truncated(tmp_settings: Settings) -> None:
    client = TestClient(
        create_app(tmp_settings, engine=_OomEngine(), segmenter=_OomSegmenter(tmp_settings)),
        raise_server_exceptions=False,
    )
    response = client.post("/speak", json={"text": "hello", "request_id": "req-oom"})
    assert response.status_code == 200
    body = response.content
    full_size = 44 + (40 * 4096)
    assert len(body) < full_size


def test_gpu_oom_during_synthesis_records_terminal_status(tmp_settings: Settings) -> None:
    client = TestClient(
        create_app(tmp_settings, engine=_OomEngine(), segmenter=_OomSegmenter(tmp_settings)),
        raise_server_exceptions=False,
    )

    response = client.post("/speak", json={"text": "hello", "request_id": "req-oom-status"})
    status_response = client.get("/requests/req-oom-status")

    assert response.status_code == 200
    assert status_response.status_code == 200
    payload = status_response.json()
    assert payload["request_id"] == "req-oom-status"
    assert payload["state"] == "error"
    assert payload["error"]["code"] == "GPU_OOM"


def test_completed_synthesis_records_terminal_status(
    monkeypatch: pytest.MonkeyPatch, tmp_settings: Settings
) -> None:
    monkeypatch.setenv("TAGARELA_FAKE_ENGINE", "1")
    client = TestClient(create_app(tmp_settings))

    response = client.post("/speak", json={"text": "hello", "request_id": "req-done"})
    status_response = client.get("/requests/req-done")

    assert response.status_code == 200
    assert status_response.status_code == 200
    assert status_response.json() == {"request_id": "req-done", "state": "completed", "error": None}


def test_unknown_request_status_returns_404(
    monkeypatch: pytest.MonkeyPatch,
    tmp_settings: Settings,
) -> None:
    monkeypatch.setenv("TAGARELA_FAKE_ENGINE", "1")
    client = TestClient(create_app(tmp_settings))

    response = client.get("/requests/missing")

    assert response.status_code == 404


def test_cancel_token_cancels_in_flight_request_via_registry(
    monkeypatch: pytest.MonkeyPatch, tmp_settings: Settings
) -> None:
    monkeypatch.setenv("TAGARELA_FAKE_ENGINE", "1")
    app = create_app(tmp_settings)
    client = TestClient(app)
    collected: list[int] = []

    def stream_first() -> None:
        with client.stream(
            "POST", "/speak", json={"text": "long text", "request_id": "r1"}
        ) as resp:
            for chunk in resp.iter_bytes():
                collected.append(len(chunk))

    t = threading.Thread(target=stream_first)
    t.start()
    time.sleep(0.05)

    client.post("/speak", json={"text": "hi", "request_id": "r2"})
    t.join(timeout=3)

    assert not t.is_alive()
    full_chunks = 40
    assert sum(collected) < full_chunks * 4096 + 44
    status_response = client.get("/requests/r1")
    assert status_response.status_code == 200
    assert status_response.json()["state"] == "cancelled"
    assert status_response.json()["error"]["code"] == "CANCELLED"


def test_stalled_consumer_does_not_block_new_request(
    monkeypatch: pytest.MonkeyPatch, tmp_settings: Settings
) -> None:
    monkeypatch.setenv("TAGARELA_FAKE_ENGINE", "1")
    client = TestClient(create_app(tmp_settings))
    started = threading.Event()
    release = threading.Event()

    def stall_first() -> None:
        with client.stream(
            "POST", "/speak", json={"text": "first", "request_id": "slow"}
        ) as resp:
            chunks = resp.iter_bytes()
            next(chunks)
            started.set()
            release.wait(timeout=5)
            for _ in chunks:
                pass

    thread = threading.Thread(target=stall_first, daemon=True)
    thread.start()
    assert started.wait(timeout=2)
    time.sleep(0.2)

    start = time.monotonic()
    second = client.post("/speak", json={"text": "second", "request_id": "fast"})
    elapsed = time.monotonic() - start

    release.set()
    thread.join(timeout=5)

    full_size = 44 + (40 * 4096)
    assert second.status_code == 200
    assert len(second.content) == full_size
    assert elapsed < 3

