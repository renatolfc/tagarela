"""Shared client/server protocol for tagarela.

This module is BASE-safe: it only depends on the standard library and pydantic.
The spans header is compact ASCII JSON; very large span lists may exceed normal
HTTP header limits, so callers should keep it small.
"""

from __future__ import annotations

import json
import struct
from enum import Enum

from pydantic import BaseModel

SAMPLE_RATE = 24000
CHANNELS = 1
SAMPLE_FORMAT = "s16le"
BITS_PER_SAMPLE = 16


class SpeakRequest(BaseModel):
    """Request to synthesize text."""

    model_config = {"extra": "forbid"}

    text: str
    request_id: str
    speed: float = 1.0


class SpanInfo(BaseModel):
    """Metadata for an emitted speech span."""

    model_config = {"extra": "forbid"}

    language: str
    voice: str
    start: int
    end: int


class ErrorResponse(BaseModel):
    """Error payload returned by the server."""

    model_config = {"extra": "forbid"}

    code: str
    message: str


class SpeakStatusResponse(BaseModel):
    """Terminal status for a speak request."""

    model_config = {"extra": "forbid"}

    request_id: str
    state: str
    error: ErrorResponse | None = None


class ErrorCode(str, Enum):
    """Canonical error codes shared by client and server."""

    EMPTY_TEXT = "EMPTY_TEXT"
    TEXT_TOO_LONG = "TEXT_TOO_LONG"
    NO_VOICE_FOR_LANGUAGE = "NO_VOICE_FOR_LANGUAGE"
    GPU_OOM = "GPU_OOM"
    MODEL_NOT_READY = "MODEL_NOT_READY"
    CANCELLED = "CANCELLED"
    DUPLICATE_REQUEST_ID = "DUPLICATE_REQUEST_ID"


EMPTY_TEXT = ErrorCode.EMPTY_TEXT
NO_VOICE_FOR_LANGUAGE = ErrorCode.NO_VOICE_FOR_LANGUAGE
GPU_OOM = ErrorCode.GPU_OOM
MODEL_NOT_READY = ErrorCode.MODEL_NOT_READY
CANCELLED = ErrorCode.CANCELLED


def wav_stream_header(
    sample_rate: int = SAMPLE_RATE,
    channels: int = CHANNELS,
) -> bytes:
    """Return a 44-byte RIFF/WAVE PCM header for streaming s16le audio."""

    byte_rate = sample_rate * channels * (BITS_PER_SAMPLE // 8)
    block_align = channels * (BITS_PER_SAMPLE // 8)
    return struct.pack(
        "<4sI4s4sIHHIIHH4sI",
        b"RIFF",
        0xFFFFFFFF,
        b"WAVE",
        b"fmt ",
        16,
        1,
        channels,
        sample_rate,
        byte_rate,
        block_align,
        BITS_PER_SAMPLE,
        b"data",
        0xFFFFFFFF,
    )


def encode_spans_header(spans: list[SpanInfo]) -> str:
    """Encode span metadata for the X-Tagarela-Spans header.

    The payload is compact JSON. Keep the list small enough to fit within
    practical HTTP header limits.
    """

    payload = [span.model_dump() for span in spans]
    return json.dumps(payload, separators=(",", ":"), ensure_ascii=True)


def decode_spans_header(value: str) -> list[SpanInfo]:
    """Decode the X-Tagarela-Spans header into span models."""

    data = json.loads(value)
    return [SpanInfo(**item) for item in data]


__all__ = [
    "BITS_PER_SAMPLE",
    "CANCELLED",
    "CHANNELS",
    "EMPTY_TEXT",
    "ErrorCode",
    "ErrorResponse",
    "GPU_OOM",
    "MODEL_NOT_READY",
    "NO_VOICE_FOR_LANGUAGE",
    "SAMPLE_FORMAT",
    "SAMPLE_RATE",
    "SpeakRequest",
    "SpeakStatusResponse",
    "SpanInfo",
    "decode_spans_header",
    "encode_spans_header",
    "wav_stream_header",
]
