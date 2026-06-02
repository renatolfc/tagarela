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
