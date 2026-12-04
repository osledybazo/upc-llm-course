"""Chunking strategies. No framework: chunking is a for-loop.

Based on the course's simple-dynamic-rag/chunking.py (chars + sections), plus
`auto`, which fixes what I saw in Exercise 3: a PDF converted by markitdown loses
its `##` headings, so `sections` returned the WHOLE document as one chunk.

  chars(size, overlap)        sliding window of `size` characters, stepping by size-overlap.
  sections(level)             split at the document's own headings of `level` (2 = ##).
  auto(level, size, overlap)  sections when the document has headings, a section bigger
                              than `size` is split again by chars (its heading repeated on
                              each piece so the piece still says what it is about), and no
                              headings at all -> chars.
"""
import re

STRATEGIES = ("auto", "sections", "chars")


def chunk_by_chars(text: str, size: int = 800, overlap: int = 100) -> list[str]:
    """Sliding window of `size` characters, stepping by size-overlap."""
    step = max(1, size - overlap)
    chunks, i = [], 0
    while i < len(text):
        piece = text[i:i + size].strip()
        if piece:
            chunks.append(piece)
        if i + size >= len(text):
            break  # the last window already reached the end; don't emit a tail that is pure overlap
        i += step
    return chunks


def _heading_re(level: int) -> re.Pattern:
    return re.compile(rf"^#{{{level}}}\s", flags=re.MULTILINE)


def chunk_by_sections(markdown: str, level: int = 2) -> list[str]:
    """Split at headings of `level`. Text before the first heading is chunk 0 (if any)."""
    starts = [m.start() for m in _heading_re(level).finditer(markdown)]
    if not starts:
        return [markdown.strip()] if markdown.strip() else []
    cuts = [0] + starts + [len(markdown)]
    return [p for a, b in zip(cuts, cuts[1:]) if (p := markdown[a:b].strip())]


def chunk_auto(markdown: str, level: int = 2, size: int = 800, overlap: int = 100) -> list[str]:
    """Sections when there are headings; oversized sections (and heading-less text) by chars."""
    if not _heading_re(level).search(markdown):
        return chunk_by_chars(markdown, size, overlap)
    chunks = []
    for section in chunk_by_sections(markdown, level):
        if len(section) <= size:
            chunks.append(section)
            continue
        first_line = section.split("\n", 1)[0]
        heading = first_line if first_line.startswith("#") else ""
        for n, piece in enumerate(chunk_by_chars(section, size, overlap)):
            chunks.append(piece if n == 0 or not heading else f"{heading} (cont.)\n{piece}")
    return chunks


def chunk(markdown: str, strategy: str, size: int, overlap: int, level: int) -> tuple[list[str], str]:
    """Returns (chunks, label). The label is stored in every chunk's metadata."""
    if strategy == "chars":
        return chunk_by_chars(markdown, size, overlap), f"chars(size={size},overlap={overlap})"
    if strategy == "sections":
        return chunk_by_sections(markdown, level), f"sections(level={level})"
    if strategy == "auto":
        return chunk_auto(markdown, level, size, overlap), f"auto(level={level},size={size},overlap={overlap})"
    raise ValueError(f"unknown chunking strategy {strategy!r}; use one of {STRATEGIES}")
