"""EPUB chapter listing and text extraction.

Wraps ``pandoc`` (preferred) with a ``ebook-convert`` (Calibre) fallback to
extract plain-text prose from ``.epub`` files.  Stdlib only — safe to import
on the client side without any server/GPU dependencies.
"""

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import tempfile
from pathlib import Path
from typing import Any

__all__ = [
    "list_chapters",
    "chapter_text",
    "EpubToolError",
]

_SUBPROCESS_TIMEOUT = 120


def _safe_input_path(path: str) -> str:
    return os.path.abspath(path)


class EpubToolError(RuntimeError):
    """Raised when neither pandoc nor ebook-convert is available.

    Install one of:
      • pandoc:   https://pandoc.org/installing.html
      • calibre:  https://calibre-ebook.com/download
    """


_PANDOC: str | None = shutil.which("pandoc")
_EBOOK_CONVERT: str | None = shutil.which("ebook-convert")


def _require_tool() -> str:
    if _PANDOC:
        return "pandoc"
    if _EBOOK_CONVERT:
        return "ebook-convert"
    raise EpubToolError(
        "Neither 'pandoc' nor 'ebook-convert' (Calibre) was found on PATH.\n"
        "Install one of them:\n"
        "  • pandoc:   https://pandoc.org/installing.html\n"
        "  • calibre:  https://calibre-ebook.com/download"
    )


def _pandoc_json(path: str) -> dict[str, Any]:
    assert _PANDOC is not None
    result = subprocess.run(
        [_PANDOC, _safe_input_path(path), "-t", "json"],
        capture_output=True,
        check=True,
        text=True,
        timeout=_SUBPROCESS_TIMEOUT,
    )
    data: dict[str, Any] = json.loads(result.stdout)
    return data


def _pandoc_plain(path: str) -> str:
    assert _PANDOC is not None
    result = subprocess.run(
        [_PANDOC, _safe_input_path(path), "-t", "plain"],
        capture_output=True,
        check=True,
        text=True,
        timeout=_SUBPROCESS_TIMEOUT,
    )
    return result.stdout


def _ast_inline_text(inline: dict[str, Any]) -> str:
    tag = inline.get("t", "")
    content = inline.get("c", "")
    if tag == "Str":
        return str(content)
    if tag in ("Space", "SoftBreak", "LineBreak"):
        return " "
    if isinstance(content, list):
        parts: list[str] = []
        for item in content:
            if isinstance(item, dict):
                parts.append(_ast_inline_text(item))
            elif isinstance(item, list):
                for sub in item:
                    if isinstance(sub, dict):
                        parts.append(_ast_inline_text(sub))
        return "".join(parts)
    return ""


def _render_blocks_plain(
    blocks: list[dict[str, Any]],
    api_version: list[int],
    meta: dict[str, Any],
) -> str:
    assert _PANDOC is not None
    sub_doc = {"pandoc-api-version": api_version, "meta": meta, "blocks": blocks}
    proc = subprocess.run(
        [_PANDOC, "-f", "json", "-t", "plain"],
        input=json.dumps(sub_doc),
        capture_output=True,
        check=True,
        text=True,
        timeout=_SUBPROCESS_TIMEOUT,
    )
    return proc.stdout


def _flatten_blocks(blocks: list[dict[str, Any]]) -> list[dict[str, Any]]:
    result: list[dict[str, Any]] = []
    for block in blocks:
        if block.get("t") == "Div":
            children = block.get("c", [None, []])[1]
            result.extend(_flatten_blocks(children))
        else:
            result.append(block)
    return result


def _pandoc_chapters(path: str) -> tuple[list[str], list[str]]:
    doc = _pandoc_json(path)
    blocks: list[dict[str, Any]] = _flatten_blocks(doc.get("blocks", []))

    heading_levels: set[int] = {
        b["c"][0]
        for b in blocks
        if b.get("t") == "Header"
    }
    if not heading_levels:
        plain = _pandoc_plain(path)
        return ["Chapter 1"], [_normalize(plain)]

    split_level = min(heading_levels)
    api_version: list[int] = doc.get("pandoc-api-version", [])
    meta: dict[str, Any] = doc.get("meta", {})

    chapter_titles: list[str] = []
    chapter_blocks: list[list[dict[str, Any]]] = []
    current_chapter: list[dict[str, Any]] = []

    for block in blocks:
        if block.get("t") == "Header" and block["c"][0] == split_level:
            if chapter_titles:
                chapter_blocks.append(current_chapter)
                current_chapter = []
            title_inlines = block["c"][2]
            title_text = "".join(_ast_inline_text(i) for i in title_inlines).strip()
            chapter_titles.append(title_text or f"Chapter {len(chapter_titles) + 1}")
        else:
            current_chapter.append(block)

    chapter_blocks.append(current_chapter)

    if not chapter_titles:
        plain = _pandoc_plain(path)
        return ["Chapter 1"], [_normalize(plain)]

    chapter_texts: list[str] = []
    for cb in chapter_blocks:
        try:
            raw = _render_blocks_plain(cb, api_version, meta)
            chapter_texts.append(_normalize(raw))
        except (subprocess.CalledProcessError, subprocess.TimeoutExpired):
            chapter_texts.append("")

    return chapter_titles, chapter_texts


def _ebook_convert_plain(path: str) -> str:
    assert _EBOOK_CONVERT is not None
    with tempfile.TemporaryDirectory() as tmpdir:
        out = Path(tmpdir) / "out.txt"
        subprocess.run(
            [_EBOOK_CONVERT, _safe_input_path(path), str(out)],
            capture_output=True,
            check=True,
            text=True,
            timeout=_SUBPROCESS_TIMEOUT,
        )
        return out.read_text(errors="replace")


def _calibre_chapters(path: str) -> tuple[list[str], list[str]]:
    raw = _ebook_convert_plain(path)
    # Calibre inserts ruled lines (====/----) as section separators.
    sections = re.split(r"\n(?:={4,}|-{4,})\n", raw)
    titles: list[str] = []
    texts: list[str] = []
    for i, sec in enumerate(sections):
        lines = sec.strip().splitlines()
        if not lines:
            continue
        first = lines[0].strip()
        if first and len(first) <= 80 and len(lines) > 1:
            titles.append(first)
            texts.append(_normalize("\n".join(lines[1:])))
        else:
            titles.append(f"Chapter {i + 1}")
            texts.append(_normalize(sec))

    if not titles:
        return ["Chapter 1"], [_normalize(raw)]
    return titles, texts


_WS_RUN = re.compile(r"[ \t]+")
_BLANK_LINES = re.compile(r"\n{3,}")


def _normalize(text: str) -> str:
    text = _WS_RUN.sub(" ", text)
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    text = _BLANK_LINES.sub("\n\n", text)
    lines = [ln.rstrip() for ln in text.splitlines()]
    return "\n".join(lines).strip()


_cache: dict[str, tuple[list[str], list[str]]] = {}


def _load(path: str) -> tuple[list[str], list[str]]:
    if path in _cache:
        return _cache[path]
    tool = _require_tool()
    try:
        result = _pandoc_chapters(path) if tool == "pandoc" else _calibre_chapters(path)
    except subprocess.TimeoutExpired as exc:
        raise EpubToolError(
            f"epub conversion timed out after {_SUBPROCESS_TIMEOUT}s: {path}"
        ) from exc
    _cache[path] = result
    return result


def list_chapters(path: str) -> list[str]:
    """Return chapter titles for the epub at *path*.

    Always returns at least one entry for a non-empty book.  Titles are
    derived from heading structure; synthetic labels are used when headings
    are absent.

    Raises
    ------
    EpubToolError
        If neither ``pandoc`` nor ``ebook-convert`` is available.
    """
    titles, _texts = _load(path)
    return titles


def chapter_text(path: str, index: int) -> str:
    """Return normalised plain-text prose for the chapter at *index* (0-based).

    Raises
    ------
    IndexError
        If *index* is out of range.
    EpubToolError
        If neither ``pandoc`` nor ``ebook-convert`` is available.
    """
    _titles, texts = _load(path)
    if index < 0 or index >= len(texts):
        raise IndexError(
            f"Chapter index {index} out of range (0–{len(texts) - 1})."
        )
    return texts[index]
