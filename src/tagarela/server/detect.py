from __future__ import annotations

from typing import Any

from tagarela.config import Settings
from tagarela.protocol import SpanInfo


def _language_key(lang: Any) -> str:
    name = getattr(lang, "name", str(lang))
    return name.lower()


class Segmenter:
    def __init__(self, settings: Settings, *, detector: Any = None) -> None:
        self._settings = settings
        if detector is None:
            from lingua import (  # pyright: ignore[reportMissingImports]
                Language,
                LanguageDetectorBuilder,
            )

            supported_enums = []
            for lang_name in settings.voices:
                try:
                    enum_val = getattr(Language, lang_name.upper())
                    supported_enums.append(enum_val)
                except AttributeError:
                    pass

            builder = LanguageDetectorBuilder.from_languages(*supported_enums)
            if settings.detection.min_relative_distance > 0:
                builder.with_minimum_relative_distance(settings.detection.min_relative_distance)
            if settings.detection.low_accuracy:
                builder.with_low_accuracy_mode()
            self._detector = builder.build()
        else:
            self._detector = detector

    def segment(self, text: str) -> list[SpanInfo]:
        if not text.strip():
            return []

        results = self._detector.detect_multiple_languages_of(text)
        if not results:
            return []

        text_len = len(text)
        spans: list[dict[str, Any]] = []
        prev_end = 0
        for r in results:
            start = r.start_index
            end = r.end_index
            if not isinstance(start, int) or not isinstance(end, int):
                continue
            start = max(0, min(start, text_len))
            end = max(0, min(end, text_len))
            if start < prev_end:
                start = prev_end
            if end <= start:
                continue
            prev_end = end

            lang_key = _language_key(r.language)
            if lang_key not in self._settings.voices:
                lang_key = self._settings.default_language

            voice_cfg = self._settings.voices[lang_key]
            span_text = text[start:end]
            word_count = len(span_text.split())

            spans.append({
                "language": lang_key,
                "voice": voice_cfg.voice,
                "start": start,
                "end": end,
                "word_count": word_count,
            })

        if not spans:
            return []

        min_words = self._settings.detection.min_span_words
        merged_spans: list[dict[str, Any]] = []

        for current in spans:
            if current["word_count"] < min_words:
                if merged_spans:
                    merged_spans[-1]["end"] = current["end"]
                    merged_spans[-1]["word_count"] += current["word_count"]
                else:
                    merged_spans.append(current)
            else:
                if merged_spans and merged_spans[-1]["word_count"] < min_words:
                    current["start"] = merged_spans[0]["start"]
                    current["word_count"] += merged_spans[0]["word_count"]
                    merged_spans = [current]
                else:
                    merged_spans.append(current)

        if not merged_spans:
            return []

        merged_spans[0]["start"] = 0
        for i in range(1, len(merged_spans)):
            merged_spans[i]["start"] = merged_spans[i-1]["end"]
        merged_spans[-1]["end"] = len(text)

        return [
            SpanInfo(
                language=s["language"],
                voice=s["voice"],
                start=s["start"],
                end=s["end"],
            )
            for s in merged_spans
        ]
