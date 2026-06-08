"""Streaming speech synthesis helpers.

This module intentionally depends only on stdlib plus tagarela's shared
protocol/config types.  Concrete segmenter and engine implementations are
injected by the HTTP integration layer.
"""

from __future__ import annotations

import threading
from collections.abc import Iterator
from typing import Protocol

from tagarela.config import Settings
from tagarela.protocol import SAMPLE_RATE, SpanInfo, SpeakRequest, wav_stream_header

SILENCE_SECONDS = 0.2
BYTES_PER_SAMPLE = 2
INTER_SPAN_SILENCE = b"\x00" * int(SILENCE_SECONDS * SAMPLE_RATE) * BYTES_PER_SAMPLE


class CancelToken:
    """Cooperative cancellation token backed by :class:`threading.Event`.

    Synthesis runs on a worker thread while delivery runs on the response
    generator, so cancellation must be observable across threads; an Event
    provides that guarantee without relying on incidental GIL behaviour.
    """

    def __init__(self) -> None:
        self._event = threading.Event()

    def cancel(self) -> None:
        """Request cancellation."""

        self._event.set()

    def is_set(self) -> bool:
        """Return whether cancellation has been requested."""

        return self._event.is_set()


class SegmenterProtocol(Protocol):
    """Protocol implemented by server-side text segmenters."""

    def segment(self, text: str) -> list[SpanInfo]: ...


class EngineProtocol(Protocol):
    """Protocol implemented by server-side speech engines."""

    def synthesize_span(
        self,
        text: str,
        lang_code: str,
        voice: str,
        speed: float = 1.0,
    ) -> Iterator[bytes]: ...


def detect_spans(segmenter: SegmenterProtocol, text: str) -> list[SpanInfo]:
    """Return language/voice spans for *text* using the injected segmenter."""

    return segmenter.segment(text)


def _cancelled(cancel: CancelToken | None) -> bool:
    return cancel is not None and cancel.is_set()


def _is_fatal_synthesis_error(exc: Exception) -> bool:
    """Whether *exc* must abort the whole stream rather than skip one span.

    GPU OOM and model-load failures are process-wide: the remaining spans would
    fail identically, so they are re-raised (and recorded as terminal). Other
    errors degrade only their own span.
    """

    from tagarela.server.engine import GpuOomError, ModelNotReadyError

    return isinstance(exc, (GpuOomError, ModelNotReadyError))


def stream_speech(
    segmenter: SegmenterProtocol,
    engine: EngineProtocol,
    request: SpeakRequest,
    settings: Settings,
    cancel: CancelToken | None = None,
) -> Iterator[bytes]:
    """Yield a streaming-WAV header followed by synthesized PCM chunks.

    Audio is produced span-by-span and yielded as the engine provides it.  A
    short zero-PCM separator is inserted between spans, and cancellation is
    checked between all yielded chunks.
    """

    yield wav_stream_header()
    if _cancelled(cancel):
        return

    spans = detect_spans(segmenter, request.text)
    for index, span in enumerate(spans):
        if _cancelled(cancel):
            return

        voice_config = settings.voices[span.language]
        span_text = request.text[span.start : span.end]
        try:
            for chunk in engine.synthesize_span(
                span_text,
                voice_config.lang_code,
                span.voice,
                request.speed,
            ):
                if _cancelled(cancel):
                    return
                yield chunk
        except Exception as exc:  # noqa: BLE001
            if _is_fatal_synthesis_error(exc):
                raise

        if index < len(spans) - 1:
            if _cancelled(cancel):
                return
            yield INTER_SPAN_SILENCE


__all__ = [
    "CancelToken",
    "EngineProtocol",
    "INTER_SPAN_SILENCE",
    "SegmenterProtocol",
    "detect_spans",
    "stream_speech",
]
