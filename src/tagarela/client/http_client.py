"""Streaming HTTP client for the tagarela TTS server.

BASE-safe: only depends on httpx (base dep), stdlib, and tagarela protocol/config.
No torch or server/GPU imports.
"""

from __future__ import annotations

from collections.abc import Generator, Iterator
from typing import TYPE_CHECKING

import httpx

from tagarela.config import Settings
from tagarela.protocol import (
    ErrorResponse,
    SpanInfo,
    SpeakRequest,
    decode_spans_header,
)

if TYPE_CHECKING:
    pass

__all__ = [
    "ServerError",
    "ServerUnavailableError",
    "stream_speak",
    "stream_speak_with_spans",
]

_SPANS_HEADER = "X-Tagarela-Spans"


class ServerUnavailableError(OSError):
    """Raised when the tagarela server is not reachable."""


class ServerError(Exception):
    """Raised for non-2xx responses from the tagarela server."""

    def __init__(self, code: str, message: str) -> None:
        super().__init__(f"[{code}] {message}")
        self.code = code
        self.message = message


def _build_url(settings: Settings) -> str:
    host = settings.server.host
    port = settings.server.port
    return f"http://{host}:{port}/speak"


def stream_speak(
    settings: Settings,
    text: str,
    request_id: str,
    speed: float = 1.0,
    *,
    timeout: float | None = None,
) -> Generator[bytes, None, None]:
    """POST *text* to the server and yield raw audio bytes incrementally.

    Closing/breaking the generator cancels in-flight synthesis because the
    httpx stream context managers are closed in the finally block.

    Raises:
        ServerUnavailableError: When the server is not running / connection refused.
        ServerError: For non-2xx responses carrying an ErrorResponse JSON body.
    """
    url = _build_url(settings)
    payload = SpeakRequest(text=text, request_id=request_id, speed=speed).model_dump()

    try:
        with httpx.Client(timeout=timeout) as client:
            with client.stream("POST", url, json=payload) as response:
                if response.status_code >= 300:
                    body = response.read()
                    try:
                        err = ErrorResponse.model_validate_json(body)
                        raise ServerError(err.code, err.message)
                    except Exception as exc:
                        if isinstance(exc, ServerError):
                            raise
                        raise ServerError(
                            "UNKNOWN",
                            f"HTTP {response.status_code}",
                        ) from exc
                try:
                    for chunk in response.iter_bytes():
                        if chunk:
                            yield chunk
                finally:
                    pass
    except httpx.ConnectError as exc:
        raise ServerUnavailableError(
            f"Cannot connect to tagarela server at {url}. "
            "Is it running? Start it with: tagarela serve"
        ) from exc
    except (ServerUnavailableError, ServerError):
        raise
    except httpx.TimeoutException as exc:
        raise ServerUnavailableError(
            f"Connection to tagarela server timed out ({url}). "
            "Is it running? Start it with: tagarela serve"
        ) from exc


def stream_speak_with_spans(
    settings: Settings,
    text: str,
    request_id: str,
    speed: float = 1.0,
    *,
    timeout: float | None = None,
) -> tuple[list[SpanInfo], Iterator[bytes]]:
    """Like :func:`stream_speak` but also returns decoded span metadata.

    The spans are extracted from the ``X-Tagarela-Spans`` response header.
    The header may not be present if the server has not yet emitted any spans
    or does not support the feature; in that case an empty list is returned.

    Returns:
        A ``(spans, audio_iterator)`` tuple.  The audio iterator streams bytes
        incrementally, identical to :func:`stream_speak`.

    Raises:
        ServerUnavailableError: When the server is not running.
        ServerError: For non-2xx responses.
    """
    url = _build_url(settings)
    payload = SpeakRequest(text=text, request_id=request_id, speed=speed).model_dump()

    try:
        client = httpx.Client(timeout=timeout)
        response = client.send(
            client.build_request("POST", url, json=payload),
            stream=True,
        )
    except httpx.ConnectError as exc:
        raise ServerUnavailableError(
            f"Cannot connect to tagarela server at {url}. "
            "Is it running? Start it with: tagarela serve"
        ) from exc
    except httpx.TimeoutException as exc:
        raise ServerUnavailableError(
            f"Connection to tagarela server timed out ({url}). "
            "Is it running? Start it with: tagarela serve"
        ) from exc

    if response.status_code >= 300:
        body = response.read()
        client.close()
        try:
            err = ErrorResponse.model_validate_json(body)
            raise ServerError(err.code, err.message)
        except Exception as exc:
            if isinstance(exc, ServerError):
                raise
            raise ServerError("UNKNOWN", f"HTTP {response.status_code}") from exc

    raw_spans = response.headers.get(_SPANS_HEADER, "")
    spans: list[SpanInfo] = decode_spans_header(raw_spans) if raw_spans else []

    def _iter() -> Iterator[bytes]:
        try:
            for chunk in response.iter_bytes():
                if chunk:
                    yield chunk
        finally:
            response.close()
            client.close()

    return spans, _iter()
