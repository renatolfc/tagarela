from __future__ import annotations

import os
import threading
import time
from collections.abc import Iterator
from typing import Any

from fastapi import FastAPI, Response, status
from fastapi.responses import JSONResponse, StreamingResponse

from tagarela.config import Settings
from tagarela.protocol import ErrorCode, ErrorResponse, SpanInfo, SpeakRequest, encode_spans_header
from tagarela.server.synth import (
    CancelToken,
    EngineProtocol,
    SegmenterProtocol,
    detect_spans,
    stream_speech,
)


class _FakeEngine:
    ready = True
    device = "cpu"

    def synthesize_span(
        self,
        text: str,
        lang_code: str,
        voice: str,
        speed: float = 1.0,
    ) -> Iterator[bytes]:
        del text, lang_code, voice, speed
        for _ in range(40):
            time.sleep(0.01)
            yield b"\x00" * 4096


class _FakeSegmenter:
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


def _resolve_bind(settings: Settings, host: str | None, port: int | None) -> tuple[str, int]:
    bind_host = host or settings.server.host or "127.0.0.1"
    if bind_host == "0.0.0.0" and host is None:
        bind_host = "127.0.0.1"
    return bind_host, port or settings.server.port


def create_app(
    settings: Settings | None = None,
    *,
    engine: EngineProtocol | None = None,
    segmenter: SegmenterProtocol | None = None,
) -> FastAPI:
    if settings is None:
        from tagarela.config import load_settings

        settings = load_settings()

    if engine is None or segmenter is None:
        if os.environ.get("TAGARELA_FAKE_ENGINE") == "1":
            engine = engine or _FakeEngine()
            segmenter = segmenter or _FakeSegmenter(settings)
        else:
            if engine is None:
                from tagarela.server.engine import Engine

                engine = Engine(settings)
            if segmenter is None:
                from tagarela.server.detect import Segmenter

                segmenter = Segmenter(settings)

    app = FastAPI()
    active_tokens: dict[str, CancelToken] = {}
    registry_lock = threading.Lock()
    synth_lock = threading.Lock()

    def unregister(request_id: str, token: CancelToken) -> None:
        with registry_lock:
            if active_tokens.get(request_id) is token:
                del active_tokens[request_id]

    @app.get("/health")
    def health() -> dict[str, Any]:
        return {
            "ready": bool(getattr(engine, "ready", False)),
            "device": str(getattr(engine, "device", "")),
        }

    @app.post("/speak", response_model=None)
    def speak(request: SpeakRequest) -> Response:
        if not request.text.strip():
            error = ErrorResponse(
                code=ErrorCode.EMPTY_TEXT.value,
                message="text must not be empty",
            )
            return JSONResponse(
                status_code=status.HTTP_400_BAD_REQUEST,
                content=error.model_dump(),
            )

        spans = detect_spans(segmenter, request.text)

        token = CancelToken()
        with registry_lock:
            for active in active_tokens.values():
                active.cancel()
            active_tokens[request.request_id] = token

        def body() -> Iterator[bytes]:
            try:
                with synth_lock:
                    yield from stream_speech(segmenter, engine, request, settings, token)
            finally:
                token.cancel()
                unregister(request.request_id, token)

        return StreamingResponse(
            body(),
            media_type="audio/wav",
            headers={"X-Tagarela-Spans": encode_spans_header(spans)},
        )

    return app


def run_server(host: str | None = None, port: int | None = None) -> None:
    from tagarela.config import load_settings

    settings = load_settings()
    bind_host, bind_port = _resolve_bind(settings, host, port)
    app = create_app(settings)
    print("tagarela server ready")

    import uvicorn

    uvicorn.run(app, host=bind_host, port=bind_port)


def warmup_models() -> None:
    from tagarela.config import load_settings
    from tagarela.server.engine import Engine

    settings = load_settings()
    engine = Engine(settings)
    warmed = 0
    for language, voice_cfg in settings.voices.items():
        print(f"warming {language} ({voice_cfg.voice})...")
        for _chunk in engine.synthesize_span("ok", voice_cfg.lang_code, voice_cfg.voice):
            pass
        warmed += 1
    print(f"warmed {warmed} language(s) on {engine.device}")


__all__ = [
    "_FakeEngine",
    "_FakeSegmenter",
    "_resolve_bind",
    "create_app",
    "run_server",
    "warmup_models",
]
