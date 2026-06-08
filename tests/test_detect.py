from __future__ import annotations

from tagarela.protocol import SpanInfo
from tagarela.server.detect import Segmenter


def _assert_contiguous(spans: list[SpanInfo], text: str) -> None:
    assert spans
    assert spans[0].start == 0
    assert spans[-1].end == len(text)
    prev = 0
    for span in spans:
        assert span.start == prev
        assert span.start < span.end
        prev = span.end


def test_segmenter_empty_and_whitespace(tmp_settings, fake_detector):
    segmenter = Segmenter(tmp_settings, detector=fake_detector)
    assert segmenter.segment("") == []
    assert segmenter.segment("   \n\t ") == []


def test_segmenter_single_sentence_no_terminator(tmp_settings, fake_detector):
    fake_detector.script_languages({"hello": "ENGLISH"})
    segmenter = Segmenter(tmp_settings, detector=fake_detector)
    text = "Hello world no terminator here"
    spans = segmenter.segment(text)
    assert spans == [SpanInfo(language="english", voice="af_heart", start=0, end=len(text))]


def test_segmenter_two_languages_exact_offsets(tmp_settings, fake_detector):
    fake_detector.script_languages({"hello": "ENGLISH", "bonjour": "FRENCH"})
    segmenter = Segmenter(tmp_settings, detector=fake_detector)
    text = "Hello world here. Bonjour le monde."
    spans = segmenter.segment(text)
    assert spans == [
        SpanInfo(language="english", voice="af_heart", start=0, end=18),
        SpanInfo(language="french", voice="ff_siwis", start=18, end=35),
    ]


def test_segmenter_three_languages_exact_offsets(tmp_settings, fake_detector):
    fake_detector.script_languages(
        {"hello": "ENGLISH", "bonjour": "FRENCH", "hola": "SPANISH"}
    )
    segmenter = Segmenter(tmp_settings, detector=fake_detector)
    text = "Hello world here. Bonjour le monde. Hola que tal."
    spans = segmenter.segment(text)
    assert spans == [
        SpanInfo(language="english", voice="af_heart", start=0, end=18),
        SpanInfo(language="french", voice="ff_siwis", start=18, end=36),
        SpanInfo(language="spanish", voice="ef_dora", start=36, end=49),
    ]


def test_segmenter_adjacent_same_language_coalesces(tmp_settings, fake_detector):
    fake_detector.script_languages({"hello": "ENGLISH"})
    segmenter = Segmenter(tmp_settings, detector=fake_detector)
    text = "Hello world here. Hello again friend."
    spans = segmenter.segment(text)
    assert spans == [SpanInfo(language="english", voice="af_heart", start=0, end=len(text))]


def test_segmenter_default_detector_all_one_language(tmp_settings, fake_detector):
    segmenter = Segmenter(tmp_settings, detector=fake_detector)
    text = "First sentence here. Second sentence here."
    spans = segmenter.segment(text)
    assert len(spans) == 1
    assert spans[0].language == "english"
    assert spans[0].start == 0
    assert spans[0].end == len(text)


def test_segmenter_interior_short_island_same_neighbors_absorbed(tmp_settings, fake_detector):
    fake_detector.script_languages({"english": "ENGLISH", "hola": "SPANISH"})
    segmenter = Segmenter(tmp_settings, detector=fake_detector)
    text = "This is english text here. Hola. This is english text too."
    spans = segmenter.segment(text)
    assert len(spans) == 1
    assert spans[0].language == "english"
    assert spans[0].start == 0
    assert spans[0].end == len(text)


def test_segmenter_interior_short_island_different_neighbors_kept(tmp_settings, fake_detector):
    fake_detector.script_languages(
        {"hello": "ENGLISH", "hola": "SPANISH", "bonjour": "FRENCH"}
    )
    segmenter = Segmenter(tmp_settings, detector=fake_detector)
    text = "Hello world here. Hola. Bonjour le monde."
    spans = segmenter.segment(text)
    assert len(spans) == 3
    assert [s.language for s in spans] == ["english", "spanish", "french"]
    _assert_contiguous(spans, text)


def test_segmenter_leading_short_foreign_sentence_kept(tmp_settings, fake_detector):
    fake_detector.script_languages({"oui": "FRENCH", "english": "ENGLISH"})
    segmenter = Segmenter(tmp_settings, detector=fake_detector)
    text = "Oui. This is a long english sentence now."
    spans = segmenter.segment(text)
    assert len(spans) == 2
    assert spans[0].language == "french"
    assert spans[1].language == "english"
    _assert_contiguous(spans, text)


def test_segmenter_trailing_short_foreign_sentence_kept(tmp_settings, fake_detector):
    fake_detector.script_languages({"english": "ENGLISH", "oui": "FRENCH"})
    segmenter = Segmenter(tmp_settings, detector=fake_detector)
    text = "This is a long english sentence now. Oui."
    spans = segmenter.segment(text)
    assert len(spans) == 2
    assert spans[0].language == "english"
    assert spans[-1].language == "french"
    _assert_contiguous(spans, text)


def test_segmenter_unsupported_language_falls_back_to_default(tmp_settings, fake_detector):
    fake_detector.script_languages({}, default="GERMAN")
    segmenter = Segmenter(tmp_settings, detector=fake_detector)
    text = "Das buch ist auf dem tisch."
    spans = segmenter.segment(text)
    assert len(spans) == 1
    assert spans[0].language == "portuguese"
    assert spans[0].voice == "pf_dora"


def test_segmenter_none_detection_falls_back_to_default(tmp_settings, fake_detector):
    fake_detector.script_languages({}, default=None)
    segmenter = Segmenter(tmp_settings, detector=fake_detector)
    text = "Some words with no detectable language here."
    spans = segmenter.segment(text)
    assert len(spans) == 1
    assert spans[0].language == "portuguese"
    assert spans[0].voice == "pf_dora"


def test_segmenter_decimal_not_split(tmp_settings, fake_detector):
    fake_detector.script_languages({"value": "ENGLISH"})
    segmenter = Segmenter(tmp_settings, detector=fake_detector)
    text = "The value is 3.14 today."
    spans = segmenter.segment(text)
    assert len(spans) == 1
    _assert_contiguous(spans, text)


def test_segmenter_bias_flips_ambiguous_short_sentence(tmp_settings, fake_detector):
    tmp_settings.detection.bias_language = "portuguese"
    tmp_settings.detection.bias_weight = 0.15
    fake_detector.script_confidences(
        {
            "FRENCH": 0.2651,
            "ENGLISH": 0.2605,
            "ITALIAN": 0.1948,
            "PORTUGUESE": 0.1537,
            "SPANISH": 0.1259,
        }
    )
    segmenter = Segmenter(tmp_settings, detector=fake_detector)
    spans = segmenter.segment("Oi, Alice.")
    assert spans == [SpanInfo(language="portuguese", voice="pf_dora", start=0, end=10)]


def test_segmenter_bias_keeps_confident_detection(tmp_settings, fake_detector):
    tmp_settings.detection.bias_language = "portuguese"
    tmp_settings.detection.bias_weight = 0.15
    fake_detector.script_confidences(
        {
            "FRENCH": 0.95,
            "PORTUGUESE": 0.02,
            "ENGLISH": 0.01,
            "ITALIAN": 0.01,
            "SPANISH": 0.01,
        }
    )
    segmenter = Segmenter(tmp_settings, detector=fake_detector)
    spans = segmenter.segment("Bonjour tout le monde, comment allez vous aujourd'hui.")
    assert spans[0].language == "french"


def test_segmenter_bias_disabled_by_default_uses_hard_detection(tmp_settings, fake_detector):
    fake_detector.script_languages({"oi": "FRENCH"})
    fake_detector.script_confidences({"PORTUGUESE": 0.9, "FRENCH": 0.1})
    segmenter = Segmenter(tmp_settings, detector=fake_detector)
    spans = segmenter.segment("Oi, Alice.")
    assert spans[0].language == "french"


def test_segmenter_bias_no_confidence_values_falls_back_to_default(tmp_settings, fake_detector):
    tmp_settings.detection.bias_language = "english"
    tmp_settings.detection.bias_weight = 0.15
    segmenter = Segmenter(tmp_settings, detector=fake_detector)
    spans = segmenter.segment("Some words with no scripted confidences here.")
    assert spans[0].language == "portuguese"
