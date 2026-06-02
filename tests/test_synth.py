from __future__ import annotations

from collections.abc import Iterator

from tagarela.config import Settings
from tagarela.protocol import SpanInfo, SpeakRequest, wav_stream_header
from tagarela.server.synth import INTER_SPAN_SILENCE, CancelToken, detect_spans, stream_speech


class FakeSegmenter:
    def __init__(self, spans: list[SpanInfo]) -> None:
        self.spans = spans
        self.texts: list[str] = []

    def segment(self, text: str) -> list[SpanInfo]:
        self.texts.append(text)
        return self.spans


class FakeEngine:
    def __init__(self) -> None:
        self.calls: list[tuple[str, str, str, float]] = []

    def synthesize_span(
        self,
        text: str,
        lang_code: str,
        voice: str,
        speed: float = 1.0,
    ) -> Iterator[bytes]:
        self.calls.append((text, lang_code, voice, speed))
        yield f"{voice}:chunk-1".encode()
        yield f"{voice}:chunk-2".encode()


def test_detect_spans_delegates_to_segmenter() -> None:
    spans = [SpanInfo(language="english", voice="af_heart", start=0, end=5)]
    segmenter = FakeSegmenter(spans)

    assert detect_spans(segmenter, "hello") == spans
    assert segmenter.texts == ["hello"]


def test_stream_speech_yields_streaming_wav_header_first(tmp_settings: Settings) -> None:
    request = SpeakRequest(text="hello", request_id="req-1")
    segmenter = FakeSegmenter([SpanInfo(language="english", voice="af_heart", start=0, end=5)])
    engine = FakeEngine()

    first = next(stream_speech(segmenter, engine, request, tmp_settings))

    assert first == wav_stream_header()
    assert len(first) == 44
    assert first.startswith(b"RIFF")
    assert first[8:12] == b"WAVE"


def test_stream_speech_yields_pcm_and_calls_engine_with_span_data(
    tmp_settings: Settings,
) -> None:
    text = "hello mundo"
    request = SpeakRequest(text=text, request_id="req-1", speed=1.25)
    segmenter = FakeSegmenter(
        [
            SpanInfo(language="english", voice="af_heart", start=0, end=5),
            SpanInfo(language="portuguese", voice="pf_dora", start=6, end=11),
        ]
    )
    engine = FakeEngine()

    chunks = list(stream_speech(segmenter, engine, request, tmp_settings))

    assert chunks[0] == wav_stream_header()
    assert chunks[1:] == [
        b"af_heart:chunk-1",
        b"af_heart:chunk-2",
        INTER_SPAN_SILENCE,
        b"pf_dora:chunk-1",
        b"pf_dora:chunk-2",
    ]
    assert engine.calls == [
        ("hello", "a", "af_heart", 1.25),
        ("mundo", "p", "pf_dora", 1.25),
    ]


def test_stream_speech_inserts_expected_silence_between_spans(
    tmp_settings: Settings,
) -> None:
    request = SpeakRequest(text="hello mundo", request_id="req-1")
    segmenter = FakeSegmenter(
        [
            SpanInfo(language="english", voice="af_heart", start=0, end=5),
            SpanInfo(language="portuguese", voice="pf_dora", start=6, end=11),
        ]
    )
    engine = FakeEngine()

    pcm_payload = b"".join(list(stream_speech(segmenter, engine, request, tmp_settings))[1:])

    assert INTER_SPAN_SILENCE in pcm_payload
    assert len(INTER_SPAN_SILENCE) == int(0.2 * 24000) * 2


def test_stream_speech_stops_promptly_when_cancelled_after_first_chunk(
    tmp_settings: Settings,
) -> None:
    request = SpeakRequest(text="hello mundo", request_id="req-1")
    segmenter = FakeSegmenter(
        [
            SpanInfo(language="english", voice="af_heart", start=0, end=5),
            SpanInfo(language="portuguese", voice="pf_dora", start=6, end=11),
        ]
    )
    engine = FakeEngine()
    token = CancelToken()
    stream = stream_speech(segmenter, engine, request, tmp_settings, token)

    yielded = [next(stream), next(stream)]
    token.cancel()
    yielded.extend(stream)

    assert yielded == [wav_stream_header(), b"af_heart:chunk-1"]
    assert len(yielded) < 6
    assert engine.calls == [("hello", "a", "af_heart", 1.0)]


def test_stream_speech_pre_cancelled_token_stops_after_wav_header(
    tmp_settings: Settings,
) -> None:
    request = SpeakRequest(text="hello mundo", request_id="req-1")
    segmenter = FakeSegmenter(
        [
            SpanInfo(language="english", voice="af_heart", start=0, end=5),
            SpanInfo(language="portuguese", voice="pf_dora", start=6, end=11),
        ]
    )
    engine = FakeEngine()
    token = CancelToken()
    token.cancel()

    chunks = list(stream_speech(segmenter, engine, request, tmp_settings, token))

    assert chunks == [wav_stream_header()]
    assert engine.calls == []


def test_cancel_token_is_set_reflects_state() -> None:
    token = CancelToken()
    assert not token.is_set()
    token.cancel()
    assert token.is_set()
    token.cancel()
    assert token.is_set()


def test_stream_speech_single_span_no_silence(tmp_settings: Settings) -> None:
    request = SpeakRequest(text="hello", request_id="req-1")
    segmenter = FakeSegmenter([SpanInfo(language="english", voice="af_heart", start=0, end=5)])
    engine = FakeEngine()

    chunks = list(stream_speech(segmenter, engine, request, tmp_settings))

    assert INTER_SPAN_SILENCE not in chunks
    assert chunks == [wav_stream_header(), b"af_heart:chunk-1", b"af_heart:chunk-2"]
