from __future__ import annotations

from typing import Any

from tagarela.config import Settings
from tagarela.protocol import SpanInfo

_SENTENCE_TERMINATORS = frozenset(".!?\u2026\u3002\uff01\uff1f\u061f")


def _language_key(lang: Any) -> str:
    name = getattr(lang, "name", str(lang))
    return name.lower()


def _split_sentences(text: str) -> list[tuple[int, int]]:
    """Split *text* into contiguous, gap-free ``(start, end)`` sentence offsets.

    A boundary is placed after a run of terminator characters only when it is
    followed by whitespace or end-of-text, so ``3.14`` or ``U.S.`` stay intact.
    Trailing whitespace attaches to the sentence it follows, so concatenating
    every slice reproduces *text* exactly.
    """

    sentences: list[tuple[int, int]] = []
    n = len(text)
    start = 0
    i = 0
    while i < n:
        if text[i] not in _SENTENCE_TERMINATORS:
            i += 1
            continue
        run_end = i
        while run_end < n and text[run_end] in _SENTENCE_TERMINATORS:
            run_end += 1
        after = run_end
        while after < n and text[after].isspace():
            after += 1
        if after >= n or after > run_end:
            sentences.append((start, after))
            start = after
            i = after
        else:
            i = run_end
    if start < n:
        sentences.append((start, n))
    return sentences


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

        runs = self._detect_runs(text)
        if not runs:
            return []

        runs = self._absorb_short_islands(runs)
        self._tile(runs, len(text))

        return [
            SpanInfo(
                language=run["language"],
                voice=run["voice"],
                start=run["start"],
                end=run["end"],
            )
            for run in runs
        ]

    def _language_of(self, sentence: str) -> str:
        detection = self._settings.detection
        if detection.bias_language is not None and detection.bias_weight > 0:
            return self._biased_language_of(
                sentence, detection.bias_language, detection.bias_weight
            )
        detected = self._detector.detect_language_of(sentence)
        if detected is None:
            return self._settings.default_language
        key = _language_key(detected)
        if key not in self._settings.voices:
            return self._settings.default_language
        return key

    def _biased_language_of(self, sentence: str, bias_language: str, bias_weight: float) -> str:
        """Pick the language whose score wins after *bias_weight* is added to
        *bias_language*'s confidence.

        lingua over-detects rare languages on very short input, returning a
        confident-but-wrong guess that the ``None`` fallback never catches.
        Adding an absolute bonus to the preferred language only changes the
        winner when the top scores are already close (a 2-word greeting), so
        clearly-detected longer text is left untouched.
        """

        best_key = self._settings.default_language
        best_score = float("-inf")
        for confidence in self._detector.compute_language_confidence_values(sentence):
            key = _language_key(confidence.language)
            if key not in self._settings.voices:
                continue
            score = confidence.value + (bias_weight if key == bias_language else 0.0)
            if score > best_score:
                best_score = score
                best_key = key
        return best_key

    def _detect_runs(self, text: str) -> list[dict[str, Any]]:
        runs: list[dict[str, Any]] = []
        for start, end in _split_sentences(text):
            language = self._language_of(text[start:end])
            words = len(text[start:end].split())
            if runs and runs[-1]["language"] == language:
                runs[-1]["end"] = end
                runs[-1]["word_count"] += words
            else:
                runs.append(
                    {
                        "language": language,
                        "voice": self._settings.voices[language].voice,
                        "start": start,
                        "end": end,
                        "word_count": words,
                    }
                )
        return runs

    def _absorb_short_islands(self, runs: list[dict[str, Any]]) -> list[dict[str, Any]]:
        min_words = self._settings.detection.min_span_words
        merged = True
        while merged and len(runs) >= 3:
            merged = False
            for idx in range(1, len(runs) - 1):
                island = runs[idx]
                left = runs[idx - 1]
                right = runs[idx + 1]
                if island["word_count"] >= min_words or left["language"] != right["language"]:
                    continue
                left["end"] = right["end"]
                left["word_count"] += island["word_count"] + right["word_count"]
                del runs[idx : idx + 2]
                merged = True
                break
        return runs

    def _tile(self, runs: list[dict[str, Any]], text_len: int) -> None:
        runs[0]["start"] = 0
        for i in range(1, len(runs)):
            runs[i]["start"] = runs[i - 1]["end"]
        runs[-1]["end"] = text_len
