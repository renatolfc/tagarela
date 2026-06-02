"""Read EPUB chapters through the client-side speak pipeline."""

from __future__ import annotations

import sys
from collections.abc import Callable
from typing import Any, TypeAlias

_ListChapters: TypeAlias = Callable[[str], list[str]]
_ChapterText: TypeAlias = Callable[[str, int], str]
_SpeakText: TypeAlias = Callable[[Any, str], int]

__all__ = ["run_read_epub"]


def _paragraphs(text: str) -> list[str]:
    return [paragraph.strip() for paragraph in text.split("\n\n") if paragraph.strip()]


def _print_index_error(index: int, count: int) -> None:
    last = count - 1
    print(
        f"tagarela: chapter index {index} out of range (0–{last}).",
        file=sys.stderr,
    )


def run_read_epub(
    settings: Any,
    file: str,
    *,
    chapter: int | None = None,
    from_chapter: int | None = None,
    list_chapters_fn: _ListChapters | None = None,
    chapter_text_fn: _ChapterText | None = None,
    speak_fn: _SpeakText | None = None,
) -> int:
    """List or read EPUB chapters paragraph-by-paragraph."""

    if list_chapters_fn is None:
        from tagarela.client.epub import list_chapters as _real_list_chapters

        list_chapters_fn = _real_list_chapters
    if chapter_text_fn is None:
        from tagarela.client.epub import chapter_text as _real_chapter_text

        chapter_text_fn = _real_chapter_text
    if speak_fn is None:
        from tagarela.client.speak import speak_text as _real_speak_text

        speak_fn = _real_speak_text

    from tagarela.client.epub import EpubToolError

    try:
        titles = list_chapters_fn(file)
    except FileNotFoundError:
        print(f"tagarela: epub file not found: {file}", file=sys.stderr)
        return 1
    except EpubToolError as exc:
        print(f"tagarela: epub tool unavailable. {exc}", file=sys.stderr)
        return 1

    if chapter is None and from_chapter is None:
        for idx, title in enumerate(titles):
            print(f"{idx}: {title}")
        return 0

    chapter_count = len(titles)
    start = chapter if chapter is not None else from_chapter
    assert start is not None
    if start < 0 or start >= chapter_count:
        _print_index_error(start, chapter_count)
        return 1

    indices = [start] if chapter is not None else list(range(start, chapter_count))

    for idx in indices:
        title = titles[idx]
        try:
            text = chapter_text_fn(file, idx)
        except FileNotFoundError:
            print(f"tagarela: epub file not found: {file}", file=sys.stderr)
            return 1
        except IndexError:
            _print_index_error(idx, chapter_count)
            return 1
        except EpubToolError as exc:
            print(f"tagarela: epub tool unavailable. {exc}", file=sys.stderr)
            return 1

        paragraphs = _paragraphs(text)
        total_paragraphs = len(paragraphs)
        for paragraph_idx, paragraph in enumerate(paragraphs, start=1):
            print(
                f"[chapter {idx + 1}/{chapter_count}] "
                f"\"{title}\" — paragraph {paragraph_idx}/{total_paragraphs}"
            )
            result = speak_fn(settings, paragraph)
            if result != 0:
                return result

    return 0
