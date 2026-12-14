"""Split a document snapshot into passages, keeping exact character offsets.

A passage never crosses a heading or a page. Its text is always a slice of the snapshot, so a
citation can be checked against the original characters at any time. IDs are deterministic:
the same snapshot always produces the same source IDs.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

from .domain import DocumentKind, Passage, SourceDocument

MAX_PASSAGE_CHARS = 900
MAX_PASSAGES_PER_DOCUMENT = 200

_LINE = re.compile(r"[^\n\f]*(?:\n|\f|$)")
_MD_HEADING = re.compile(r"^(#{1,6})\s+(.+?)\s*#*\s*$")
_FENCE = re.compile(r"^\s*(?:```|~~~)")
# "2. Implementation" alone on a line, as PDF text exports write headings.
_NUMBERED_HEADING = re.compile(r"^(\d+(?:\.\d+)*)\.?\s+([A-Z][^.!?]{0,60})$")
_SENTENCE_END = re.compile(r"(?<=[.!?])\s+")


@dataclass(frozen=True, slots=True)
class _Block:
    start: int
    end: int
    section: str
    page_break_before: bool


def split_document(
    document: SourceDocument, *, max_chars: int = MAX_PASSAGE_CHARS
) -> list[Passage]:
    """Passages of one narrative document. Manifests are parsed for facts, never embedded."""
    if document.kind is DocumentKind.MANIFEST:
        return []
    pieces: list[tuple[int, int, str]] = []
    current: _Block | None = None
    for block in _blocks(document.text, numbered_headings=_has_numbered_headings(document)):
        fits = (
            current is not None
            and block.section == current.section
            and not block.page_break_before
            and block.end - current.start <= max_chars
        )
        if current is not None and fits:
            current = _Block(current.start, block.end, current.section, False)
            continue
        if current is not None:
            pieces += _split_long(document.text, current, max_chars)
        current = block
    if current is not None:
        pieces += _split_long(document.text, current, max_chars)

    passages: list[Passage] = []
    for start, end, section in pieces:
        start, end = _trim(document.text, start, end)
        text = document.text[start:end]
        if sum(ch.isalpha() for ch in text) < 3:
            continue
        passages.append(
            Passage(
                source_id=f"{document.snapshot_id}#{len(passages) + 1:02d}",
                student_id=document.student_id,
                project_id=document.project_id,
                document_id=document.document_id,
                document_version=document.version,
                document_kind=document.kind,
                path=document.path,
                section=section,
                page=_page(document.text, start),
                start_char=start,
                end_char=end,
                start_line=document.text.count("\n", 0, start) + 1,
                end_line=document.text.count("\n", 0, end) + 1,
                text=text,
            )
        )
        if len(passages) >= MAX_PASSAGES_PER_DOCUMENT:
            break
    return passages


def _has_numbered_headings(document: SourceDocument) -> bool:
    """Only reports exported as plain text write headings as "2. Results".

    Elsewhere "1. Built the parser" is an item of a list. Reading a heading as text only loses a
    section name; reading an item as a heading would lose evidence.
    """
    return (
        document.kind is DocumentKind.REPORT
        and not document.path.lower().endswith((".md", ".markdown", ".mdx"))
        and not any(_MD_HEADING.match(line) for line in document.text.splitlines())
    )


def _blocks(text: str, *, numbered_headings: bool) -> list[_Block]:
    """Runs of non-blank lines, with the heading path they sit under."""
    blocks: list[_Block] = []
    headings: list[tuple[int, str]] = []
    start: int | None = None
    end = 0
    in_fence = False
    page_break = False

    def close() -> None:
        nonlocal start, page_break
        if start is not None:
            blocks.append(_Block(start, end, _section(headings), page_break))
            page_break = False
        start = None

    lines = [m for m in _LINE.finditer(text) if m.group()]
    for i, match in enumerate(lines):
        line = match.group().rstrip("\n\f")
        if _FENCE.match(line):
            in_fence = not in_fence
        heading = None if in_fence else _heading(line, lines, i, numbered_headings)
        if heading is not None:
            close()
            level, title = heading
            headings = [(lv, t) for lv, t in headings if lv < level] + [(level, title)]
        elif not line.strip() and not in_fence:
            close()
        else:
            if start is None:
                start = match.start()
            end = match.start() + len(line)
        if match.group().endswith("\f"):
            close()
            page_break = True
    close()
    return blocks


def _section(headings: list[tuple[int, str]]) -> str:
    """Heading path, without the document title when there is something more specific."""
    titles = [title for _, title in headings]
    if len(titles) > 1 and headings[0][0] == 1:
        titles = titles[1:]
    return " > ".join(titles)


def _heading(
    line: str, lines: list[re.Match[str]], i: int, numbered_headings: bool
) -> tuple[int, str] | None:
    if markdown := _MD_HEADING.match(line):
        return len(markdown.group(1)), markdown.group(2)
    numbered = _NUMBERED_HEADING.match(line.strip()) if numbered_headings else None
    if numbered is None:
        return None
    previous_blank = (
        i == 0 or not lines[i - 1].group().strip() or lines[i - 1].group().endswith("\f")
    )
    next_blank = i + 1 == len(lines) or not lines[i + 1].group().strip()
    level = numbered.group(1).count(".") + 1
    if previous_blank and next_blank and not _in_numbered_list(lines, i, level):
        return level, numbered.group(2)
    return None


def _in_numbered_list(lines: list[re.Match[str]], i: int, level: int) -> bool:
    """A heading has something under it. An item of a list is next to another item, or last."""
    after = _next_text(lines, range(i + 1, len(lines)))
    before = _next_text(lines, range(i - 1, -1, -1))
    neighbors = [_NUMBERED_HEADING.match(text) for text in (before, after)]
    return not after or any(m and m.group(1).count(".") + 1 == level for m in neighbors)


def _next_text(lines: list[re.Match[str]], positions: range) -> str:
    """The nearest line with text, in the order of `positions`."""
    for position in positions:
        if text := lines[position].group().strip():
            return text
    return ""


def _split_long(text: str, block: _Block, max_chars: int) -> list[tuple[int, int, str]]:
    """Cut an oversized block at line ends, then sentence ends, then spaces."""
    pieces: list[tuple[int, int, str]] = []
    start = block.start
    while block.end - start > max_chars:
        window = text[start : start + max_chars]
        cut = window.rfind("\n")
        if cut < max_chars // 3:
            ends = [m.start() for m in _SENTENCE_END.finditer(window)]
            cut = ends[-1] if ends and ends[-1] >= max_chars // 3 else window.rfind(" ")
        if cut <= 0:
            cut = max_chars
        pieces.append((start, start + cut, block.section))
        start += cut
        while start < block.end and text[start].isspace():
            start += 1
    if start < block.end:
        pieces.append((start, block.end, block.section))
    return pieces


def _trim(text: str, start: int, end: int) -> tuple[int, int]:
    while start < end and text[start].isspace():
        start += 1
    while end > start and text[end - 1].isspace():
        end -= 1
    return start, end


def _page(text: str, start: int) -> int | None:
    """Page number when the text came from a PDF, whose pages are separated by form feeds."""
    return text.count("\f", 0, start) + 1 if "\f" in text else None
