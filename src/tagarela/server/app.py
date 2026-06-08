from __future__ import annotations

import os
import queue
import threading
import time
from collections import OrderedDict
from collections.abc import Iterator
from typing import Any

from fastapi import FastAPI, Response, status
from fastapi.responses import JSONResponse, StreamingResponse

from tagarela.config import Settings
from tagarela.protocol import (
    ErrorCode,
    ErrorResponse,
    SpanInfo,
    SpeakRequest,
    SpeakStatusResponse,
    encode_spans_header,
)
from tagarela.server.synth import (
    CancelToken,
    EngineProtocol,
    SegmenterProtocol,
    detect_spans,
    stream_speech,
)

STREAM_QUEUE_MAX_CHUNKS = 8
_WAIT_TIMEOUT = 0.05
_DONE = object()


def _queue_put(
    out_q: queue.Queue[object],
    item: object,
    *,
    token: CancelToken,
    consumer_closed: threading.Event,
    abort_on_cancel: bool,
) -> bool:
    """Put *item* on *out_q*, polling so cancellation can preempt a full queue.

    Returns ``True`` if the item was enqueued, ``False`` if it was abandoned
    because the consumer went away (``consumer_closed``) or, when
    *abort_on_cancel* is set, because the request was cancelled.  The terminal
    ``_DONE`` sentinel is enqueued with ``abort_on_cancel=False`` so the
    consumer is always notified unless it has already disconnected.
    """

    while True:
        if consumer_closed.is_set():
            return False
        if abort_on_cancel and token.is_set():
            return False
        try:
            out_q.put(item, timeout=_WAIT_TIMEOUT)
            return True
        except queue.Full:
            continue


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
    active_request: tuple[str, CancelToken] | None = None
    request_status: OrderedDict[str, SpeakStatusResponse] = OrderedDict()
    registry_lock = threading.Lock()
    synth_lock = threading.Lock()
    max_status_entries = 128

    def record_status(status_response: SpeakStatusResponse) -> None:
        with registry_lock:
            request_status[status_response.request_id] = status_response
            request_status.move_to_end(status_response.request_id)
            while len(request_status) > max_status_entries:
                request_status.popitem(last=False)

    def record_error(request_id: str, code: str, message: str) -> None:
        record_status(
            SpeakStatusResponse(
                request_id=request_id,
                state="error",
                error=ErrorResponse(code=code, message=message),
            )
        )

    def record_cancelled(request_id: str) -> None:
        record_status(
            SpeakStatusResponse(
                request_id=request_id,
                state="cancelled",
                error=ErrorResponse(
                    code=ErrorCode.CANCELLED.value,
                    message="request cancelled",
                ),
            )
        )

    def record_terminal_exception(request_id: str, exc: BaseException) -> None:
        from tagarela.server.engine import GpuOomError, ModelNotReadyError

        if isinstance(exc, GpuOomError):
            record_error(request_id, ErrorCode.GPU_OOM.value, str(exc))
        elif isinstance(exc, ModelNotReadyError):
            record_error(request_id, ErrorCode.MODEL_NOT_READY.value, str(exc))
        else:
            record_error(request_id, "UNKNOWN", str(exc))

    def unregister(request_id: str, token: CancelToken) -> None:
        nonlocal active_request
        with registry_lock:
            if active_request is not None:
                active_id, active_token = active_request
                if active_id == request_id and active_token is token:
                    active_request = None

    @app.get("/health")
    def health() -> dict[str, Any]:
        return {
            "ready": bool(getattr(engine, "ready", False)),
            "device": str(getattr(engine, "device", "")),
        }

    @app.get("/requests/{request_id}", response_model=SpeakStatusResponse)
    def request_state(request_id: str) -> SpeakStatusResponse | JSONResponse:
        with registry_lock:
            status_response = request_status.get(request_id)
        if status_response is None:
            return JSONResponse(
                status_code=status.HTTP_404_NOT_FOUND,
                content={"detail": "not found"},
            )
        return status_response

    @app.post("/speak", response_model=None)
    def speak(request: SpeakRequest) -> Response:
        nonlocal active_request
        if len(request.text) > settings.server.max_text_length:
            error = ErrorResponse(
                code=ErrorCode.TEXT_TOO_LONG.value,
                message=f"text exceeds max length of {settings.server.max_text_length}",
            )
            return JSONResponse(
                status_code=status.HTTP_400_BAD_REQUEST,
                content=error.model_dump(),
            )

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
            duplicate = active_request is not None and active_request[0] == request.request_id
            if not duplicate:
                if active_request is not None:
                    active_request[1].cancel()
                active_request = (request.request_id, token)
                request_status[request.request_id] = SpeakStatusResponse(
                    request_id=request.request_id,
                    state="running",
                )
                request_status.move_to_end(request.request_id)
                while len(request_status) > max_status_entries:
                    request_status.popitem(last=False)

        if duplicate:
            error = ErrorResponse(
                code=ErrorCode.DUPLICATE_REQUEST_ID.value,
                message=f"request_id {request.request_id!r} is already in flight",
            )
            return JSONResponse(
                status_code=status.HTTP_409_CONFLICT,
                content=error.model_dump(),
            )

        def body() -> Iterator[bytes]:
            out_q: queue.Queue[object] = queue.Queue(maxsize=STREAM_QUEUE_MAX_CHUNKS)
            consumer_closed = threading.Event()
            worker_exc: BaseException | None = None
            disconnected = False

            def synth_worker() -> None:
                nonlocal worker_exc
                have_lock = False
                try:
                    while not (consumer_closed.is_set() or token.is_set()):
                        have_lock = synth_lock.acquire(timeout=_WAIT_TIMEOUT)
                        if have_lock:
                            break
                    if not have_lock:
                        return

                    for chunk in stream_speech(segmenter, engine, request, settings, token):
                        if not _queue_put(
                            out_q,
                            chunk,
                            token=token,
                            consumer_closed=consumer_closed,
                            abort_on_cancel=True,
                        ):
                            return
                except BaseException as exc:  # noqa: BLE001
                    worker_exc = exc
                finally:
                    if have_lock:
                        synth_lock.release()
                    _queue_put(
                        out_q,
                        _DONE,
                        token=token,
                        consumer_closed=consumer_closed,
                        abort_on_cancel=False,
                    )

            worker = threading.Thread(
                target=synth_worker,
                name=f"tagarela-synth-{request.request_id}",
                daemon=True,
            )
            worker.start()

            try:
                while True:
                    item = out_q.get()
                    if item is _DONE:
                        break
                    if token.is_set():
                        continue
                    yield item  # type: ignore[misc]
            except GeneratorExit:
                disconnected = True
                raise
            finally:
                was_cancelled = token.is_set()
                consumer_closed.set()
                token.cancel()
                worker.join()
                unregister(request.request_id, token)

                if worker_exc is not None:
                    record_terminal_exception(request.request_id, worker_exc)
                elif disconnected or was_cancelled:
                    record_cancelled(request.request_id)
                else:
                    record_status(
                        SpeakStatusResponse(request_id=request.request_id, state="completed")
                    )

        return StreamingResponse(
            body(),
            media_type="audio/wav",
            headers={"X-Tagarela-Spans": encode_spans_header(spans)},
        )

    return app


def _warm_engine(engine: EngineProtocol, settings: Settings) -> int:
    """Pre-load one pipeline per unique ``lang_code`` and return the count.

    Warming the *served* engine (not a throwaway) means the first real request
    skips the lazy model/pipeline load that otherwise truncates or stutters the
    first utterance.
    """

    seen: set[str] = set()
    for voice_cfg in settings.voices.values():
        if voice_cfg.lang_code in seen:
            continue
        seen.add(voice_cfg.lang_code)
        for _chunk in engine.synthesize_span("ok", voice_cfg.lang_code, voice_cfg.voice):
            pass
    return len(seen)


def run_server(host: str | None = None, port: int | None = None, *, warm: bool = True) -> None:
    from tagarela.config import load_settings
    from tagarela.server.engine import Engine

    settings = load_settings()
    bind_host, bind_port = _resolve_bind(settings, host, port)
    engine = Engine(settings)

    if warm:
        try:
            warmed = _warm_engine(engine, settings)
            print(f"warmed {warmed} pipeline(s) on {engine.device}")
        except Exception as exc:  # noqa: BLE001
            print(f"warning: model warm-up failed ({exc}); first request may be slow")

    app = create_app(settings, engine=engine)
    print("tagarela server ready")

    import uvicorn

    uvicorn.run(app, host=bind_host, port=bind_port)


def warmup_models() -> None:
    from tagarela.config import load_settings
    from tagarela.server.engine import Engine

    settings = load_settings()
    engine = Engine(settings)
    warmed = _warm_engine(engine, settings)
    print(f"warmed {warmed} pipeline(s) on {engine.device}")


__all__ = [
    "_FakeEngine",
    "_FakeSegmenter",
    "_resolve_bind",
    "create_app",
    "run_server",
    "warmup_models",
]
