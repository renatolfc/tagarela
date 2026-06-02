from __future__ import annotations

from typing import Any

from tagarela.client.read_epub import run_read_epub

TITLES = ["Intro", "Middle", "End"]
TEXTS = [
    "intro one\n\nintro two",
    "middle one\n\nmiddle two\n\nmiddle three",
    "end one",
]


def test_list_mode_prints_titles_without_speaking(tmp_settings: Any, capsys: Any) -> None:
    speak_calls: list[str] = []

    result = run_read_epub(
        tmp_settings,
        "book.epub",
        list_chapters_fn=lambda _file: TITLES,
        chapter_text_fn=lambda _file, _idx: "unused",
        speak_fn=lambda _settings, paragraph: speak_calls.append(paragraph) or 0,
    )

    assert result == 0
    assert speak_calls == []
    assert capsys.readouterr().out.splitlines() == [
        "0: Intro",
        "1: Middle",
        "2: End",
    ]


def test_single_chapter_speaks_each_paragraph_only_for_that_chapter(
    tmp_settings: Any,
) -> None:
    read_indices: list[int] = []
    speak_calls: list[str] = []

    def chapter_text_fn(_file: str, idx: int) -> str:
        read_indices.append(idx)
        return TEXTS[idx]

    result = run_read_epub(
        tmp_settings,
        "book.epub",
        chapter=1,
        list_chapters_fn=lambda _file: TITLES,
        chapter_text_fn=chapter_text_fn,
        speak_fn=lambda _settings, paragraph: speak_calls.append(paragraph) or 0,
    )

    assert result == 0
    assert read_indices == [1]
    assert speak_calls == ["middle one", "middle two", "middle three"]


def test_from_chapter_reads_to_end_in_order(tmp_settings: Any) -> None:
    read_indices: list[int] = []
    speak_calls: list[str] = []

    def chapter_text_fn(_file: str, idx: int) -> str:
        read_indices.append(idx)
        return TEXTS[idx]

    result = run_read_epub(
        tmp_settings,
        "book.epub",
        from_chapter=1,
        list_chapters_fn=lambda _file: TITLES,
        chapter_text_fn=chapter_text_fn,
        speak_fn=lambda _settings, paragraph: speak_calls.append(paragraph) or 0,
    )

    assert result == 0
    assert read_indices == [1, 2]
    assert speak_calls == ["middle one", "middle two", "middle three", "end one"]


def test_early_stop_returns_code_and_skips_remaining_text(tmp_settings: Any) -> None:
    speak_calls: list[str] = []
    read_indices: list[int] = []

    def chapter_text_fn(_file: str, idx: int) -> str:
        read_indices.append(idx)
        return TEXTS[idx]

    def speak_fn(_settings: object, paragraph: str) -> int:
        speak_calls.append(paragraph)
        return 1 if len(speak_calls) == 2 else 0

    result = run_read_epub(
        tmp_settings,
        "book.epub",
        from_chapter=0,
        list_chapters_fn=lambda _file: TITLES,
        chapter_text_fn=chapter_text_fn,
        speak_fn=speak_fn,
    )

    assert result == 1
    assert read_indices == [0]
    assert speak_calls == ["intro one", "intro two"]


def test_out_of_range_chapter_returns_one_with_friendly_message(
    tmp_settings: Any,
    capsys: Any,
) -> None:
    speak_calls: list[str] = []

    result = run_read_epub(
        tmp_settings,
        "book.epub",
        chapter=3,
        list_chapters_fn=lambda _file: TITLES,
        chapter_text_fn=lambda _file, _idx: "unused",
        speak_fn=lambda _settings, paragraph: speak_calls.append(paragraph) or 0,
    )

    assert result == 1
    assert speak_calls == []
    assert "chapter index 3 out of range" in capsys.readouterr().err
