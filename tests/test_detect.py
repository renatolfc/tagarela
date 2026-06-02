from __future__ import annotations

from tagarela.protocol import SpanInfo
from tagarela.server.detect import Segmenter
from tests.conftest import FakeLanguageSpan


def test_segmenter_empty_string(tmp_settings, fake_detector):
    segmenter = Segmenter(tmp_settings, detector=fake_detector)
    assert segmenter.segment("") == []
    assert segmenter.segment("   \n ") == []


def test_segmenter_mixed_languages(tmp_settings, fake_detector):
    segmenter = Segmenter(tmp_settings, detector=fake_detector)
    
    text = "Olá para todo o mundo. Hello world how are you. Bonjour tout le monde."
    
    fake_detector.script_spans([
        FakeLanguageSpan("PORTUGUESE", 0, 23),
        FakeLanguageSpan("ENGLISH", 23, 48),
        FakeLanguageSpan("FRENCH", 48, 70),
    ])
    
    spans = segmenter.segment(text)
    assert len(spans) == 3
    assert spans[0] == SpanInfo(language="portuguese", voice="pf_dora", start=0, end=23)
    assert spans[1] == SpanInfo(language="english", voice="af_heart", start=23, end=48)
    assert spans[2] == SpanInfo(language="french", voice="ff_siwis", start=48, end=70)


def test_segmenter_tiny_span_merge(tmp_settings, fake_detector):
    segmenter = Segmenter(tmp_settings, detector=fake_detector)
    
    text = "This is an english sentence. Hola. And this continues in english."
    
    fake_detector.script_spans([
        FakeLanguageSpan("ENGLISH", 0, 29),
        FakeLanguageSpan("SPANISH", 29, 35),
        FakeLanguageSpan("ENGLISH", 35, 65),
    ])
    
    spans = segmenter.segment(text)
    
    assert len(spans) == 2
    assert spans[0] == SpanInfo(language="english", voice="af_heart", start=0, end=35)
    assert spans[1] == SpanInfo(language="english", voice="af_heart", start=35, end=65)


def test_segmenter_leading_tiny_span(tmp_settings, fake_detector):
    segmenter = Segmenter(tmp_settings, detector=fake_detector)
    
    text = "Oui. This is an english sentence that is long enough."
    
    fake_detector.script_spans([
        FakeLanguageSpan("FRENCH", 0, 5),
        FakeLanguageSpan("ENGLISH", 5, 53),
    ])
    
    spans = segmenter.segment(text)
    assert len(spans) == 1
    assert spans[0] == SpanInfo(language="english", voice="af_heart", start=0, end=53)


def test_segmenter_unsupported_language_fallback(tmp_settings, fake_detector):
    segmenter = Segmenter(tmp_settings, detector=fake_detector)
    
    text = "Das ist ein deutsches Wort."
    
    fake_detector.script_spans([
        FakeLanguageSpan("GERMAN", 0, 27),
    ])
    
    spans = segmenter.segment(text)
    assert len(spans) == 1
    assert spans[0] == SpanInfo(language="portuguese", voice="pf_dora", start=0, end=27)


def test_segmenter_trailing_tiny_span_merged_into_previous(tmp_settings, fake_detector):
    segmenter = Segmenter(tmp_settings, detector=fake_detector)
    text = "Hello world this is great. Oui."

    fake_detector.script_spans([
        FakeLanguageSpan("ENGLISH", 0, 26),
        FakeLanguageSpan("FRENCH", 26, 31),
    ])

    spans = segmenter.segment(text)
    assert len(spans) == 1
    assert spans[0].language == "english"
    assert spans[0].start == 0
    assert spans[0].end == len(text)


def test_segmenter_empty_detector_result_returns_empty(tmp_settings, fake_detector):
    segmenter = Segmenter(tmp_settings, detector=fake_detector)
    fake_detector.script_spans([])
    assert segmenter.segment("Some text that gets no spans") == []


def test_segmenter_unsupported_language_fallback_uses_default_voice(tmp_settings, fake_detector):
    segmenter = Segmenter(tmp_settings, detector=fake_detector)
    text = "Hello there my friend. Das ist echt Deutsch hier."
    fake_detector.script_spans([
        FakeLanguageSpan("ENGLISH", 0, 22),
        FakeLanguageSpan("GERMAN", 22, 49),
    ])

    spans = segmenter.segment(text)
    assert len(spans) == 2
    assert spans[0].language == "english"
    assert spans[1].language == "portuguese"
    assert spans[1].voice == "pf_dora"


def test_segmenter_adjacent_same_language_spans_remain_separate(tmp_settings, fake_detector):
    segmenter = Segmenter(tmp_settings, detector=fake_detector)
    text = "This is an english sentence. Hola. And this continues in english."

    fake_detector.script_spans([
        FakeLanguageSpan("ENGLISH", 0, 29),
        FakeLanguageSpan("SPANISH", 29, 35),
        FakeLanguageSpan("ENGLISH", 35, 65),
    ])

    spans = segmenter.segment(text)
    assert len(spans) == 2
    assert spans[0].language == "english"
    assert spans[1].language == "english"
    assert spans[0].start == 0
    assert spans[0].end == spans[1].start
    assert spans[1].end == len(text)


def _assert_contiguous_valid(spans: list[SpanInfo], text: str) -> None:
    n = len(text)
    prev = 0
    for s in spans:
        assert 0 <= s.start < s.end <= n
        assert s.start == prev
        prev = s.end
    if spans:
        assert spans[0].start == 0
        assert spans[-1].end == n


def test_segmenter_clamps_out_of_range_indices(tmp_settings, fake_detector):
    segmenter = Segmenter(tmp_settings, detector=fake_detector)
    text = "Hello world this is a long english sentence here right now today."
    fake_detector.script_spans([
        FakeLanguageSpan("ENGLISH", -100, 9999),
    ])

    spans = segmenter.segment(text)
    assert len(spans) == 1
    _assert_contiguous_valid(spans, text)


def test_segmenter_corrects_overlapping_out_of_order_spans(tmp_settings, fake_detector):
    segmenter = Segmenter(tmp_settings, detector=fake_detector)
    text = "Hello world how are you doing today my good friend over there now ok."
    fake_detector.script_spans([
        FakeLanguageSpan("ENGLISH", 0, 40),
        FakeLanguageSpan("ENGLISH", 20, 30),
        FakeLanguageSpan("ENGLISH", 35, 9999),
    ])

    spans = segmenter.segment(text)
    _assert_contiguous_valid(spans, text)


def test_segmenter_drops_inverted_and_zero_width_spans(tmp_settings, fake_detector):
    segmenter = Segmenter(tmp_settings, detector=fake_detector)
    text = "Hello world this is english text that is quite long enough here ok."
    fake_detector.script_spans([
        FakeLanguageSpan("ENGLISH", 10, 10),
        FakeLanguageSpan("ENGLISH", 30, 20),
        FakeLanguageSpan("ENGLISH", 0, 9999),
    ])

    spans = segmenter.segment(text)
    assert len(spans) == 1
    _assert_contiguous_valid(spans, text)


def test_segmenter_skips_non_integer_indices(tmp_settings, fake_detector):
    segmenter = Segmenter(tmp_settings, detector=fake_detector)
    text = "Hello world this is fine english content right here today friend."
    fake_detector.script_spans([
        FakeLanguageSpan("ENGLISH", None, 20),  # type: ignore[arg-type]
        FakeLanguageSpan("ENGLISH", 0, 9999),
    ])

    spans = segmenter.segment(text)
    assert len(spans) == 1
    _assert_contiguous_valid(spans, text)
