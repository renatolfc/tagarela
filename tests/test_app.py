from __future__ import annotations

import threading
import time

from fastapi.testclient import TestClient

from tagarela.config import Settings
from tagarela.protocol import decode_spans_header
from tagarela.server.app import _resolve_bind, create_app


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


def test_empty_text_returns_400(monkeypatch, tmp_settings: Settings) -> None:
    monkeypatch.setenv("TAGARELA_FAKE_ENGINE", "1")
    client = TestClient(create_app(tmp_settings))

    response = client.post("/speak", json={"text": "   ", "request_id": "req-1"})

    assert response.status_code == 400
    assert response.json()["code"] == "EMPTY_TEXT"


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
