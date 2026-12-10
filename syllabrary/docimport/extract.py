"""Read Word (.docx) and PDF syllabi into a flat list of blocks.

A block is a heading, a paragraph, a list item or a table, in reading order.
Word files keep their heading styles, so headings are reliable there. PDFs
lose styles; their headings are found later by matching known heading words
(see mapping.py), so here a PDF is only split into paragraphs and list items.

The parsers are optional dependencies (python-docx and pypdf), imported only
when a file of that kind is read.
"""

from __future__ import annotations

import logging
import re
from dataclasses import dataclass, field
from pathlib import Path

SUPPORTED = {".docx", ".pdf"}

_BULLET = re.compile(r"^\s*([•●▪◦‣⁃∙·o\-\*])\s+")
_NUMBERED = re.compile(r"^\s*(\(?\d{1,2}[.)]|\(?[a-z][.)])\s+")
# A line ending like this is mid-sentence (often the last line of a page), not a heading.
_CONTINUES = re.compile(r"(\b(a|an|and|as|at|by|for|from|in|of|on|or|the|to|with)|\w-)$")
_SPACES = re.compile(r"[ \t ]+")


class UnreadableFile(Exception):
    """The file can't be read: unsupported format, damaged, or a missing parser."""


@dataclass
class Block:
    kind: str  # "heading", "para", "item", "table"
    text: str = ""
    level: int = 0  # headings: 1 (section) or 2 and deeper (sub-heading)
    ordered: bool = False  # items: numbered list
    rows: list[list[str]] = field(default_factory=list)  # tables
    styled: bool = False  # headings: from a real heading style (not guessed)

    def plain(self) -> str:
        if self.kind == "table":
            return "\n".join(" ".join(r) for r in self.rows)
        return self.text


def tidy(text: str) -> str:
    return _SPACES.sub(" ", text or "").strip()


def read_blocks(path: Path) -> list[Block]:
    suffix = path.suffix.lower()
    if suffix == ".docx":
        return _read_docx(path)
    if suffix == ".pdf":
        return _read_pdf(path)
    raise UnreadableFile(f"{suffix or 'no extension'} files are not supported; save it as .docx or .pdf")


# --- Word ------------------------------------------------------------------------


def _read_docx(path: Path) -> list[Block]:
    try:
        import docx
        from docx.table import Table
        from docx.text.paragraph import Paragraph
    except ImportError as e:  # pragma: no cover - depends on the install
        raise UnreadableFile("reading .docx needs python-docx (pip install python-docx)") from e
    try:
        document = docx.Document(str(path))
    except Exception as e:  # damaged or not really a .docx
        raise UnreadableFile(f"not a readable Word file ({e.__class__.__name__})") from e

    blocks: list[Block] = []
    body = document.element.body
    for child in body.iterchildren():
        tag = child.tag.rsplit("}", 1)[-1]
        if tag == "p":
            block = _docx_paragraph(Paragraph(child, document))
            if block and block.kind == "heading" and "\n" in block.text:
                # A line break inside a heading: the first line is the heading, the rest is text.
                first, rest = block.text.split("\n", 1)
                block.text = tidy(first)
                blocks.append(block)
                blocks.extend(_classify_line(tidy(line)) for line in rest.split("\n") if tidy(line))
            elif block:
                blocks.append(block)
        elif tag == "tbl":
            rows = []
            for row in Table(child, document).rows:
                cells = []
                for cell in row.cells:
                    text = tidy(" ".join(p.text for p in cell.paragraphs))
                    if not cells or cells[-1] != text or not text:  # merged cells repeat
                        cells.append(text)
                if any(cells):
                    rows.append(cells)
            if rows:
                blocks.append(Block("table", rows=rows))
    return blocks


def _docx_paragraph(p) -> Block | None:
    text = tidy(p.text)
    if not text:
        return None
    style = (p.style.name if p.style is not None else "") or ""
    lowered = style.lower()
    if lowered == "title" or lowered == "subtitle":
        return Block("heading", text, level=0, styled=True)
    match = re.match(r"heading (\d)", lowered)
    if match:
        return Block("heading", text, level=max(1, int(match.group(1))), styled=True)
    p_pr = p._p.pPr
    is_list = "list" in lowered or (p_pr is not None and p_pr.numPr is not None)
    if is_list:
        return Block("item", _BULLET.sub("", text), ordered="number" in lowered)
    runs = [r for r in p.runs if r.text.strip()]
    if runs and len(text) <= 80 and not text.endswith(".") and all(r.bold for r in runs):
        return Block("heading", text.rstrip(":"), level=3)
    return _classify_line(text)


# --- PDF ---------------------------------------------------------------------------


def _read_pdf(path: Path) -> list[Block]:
    try:
        import pypdf
    except ImportError as e:  # pragma: no cover - depends on the install
        raise UnreadableFile("reading .pdf needs pypdf (pip install pypdf)") from e
    logging.getLogger("pypdf").setLevel(logging.ERROR)  # damaged-but-readable files are common
    try:
        reader = pypdf.PdfReader(str(path))
        if reader.is_encrypted:
            reader.decrypt("")
        pages = [page.extract_text() or "" for page in reader.pages]
    except Exception as e:
        raise UnreadableFile(f"not a readable PDF ({e.__class__.__name__})") from e
    text = "\n".join(pages)
    if len(tidy(text)) < 40:
        raise UnreadableFile("the PDF has no text layer (scanned?); run OCR or upload the Word file")
    return lines_to_blocks(text.splitlines())


def lines_to_blocks(lines: list[str]) -> list[Block]:
    """Join wrapped lines back into paragraphs and list items.

    A new block starts after a blank line, at a bullet or number, at a line
    that looks like a heading or a "Label:" line, or after a line that ends a
    sentence and is clearly shorter than the text around it.
    """
    blocks: list[Block] = []
    current: Block | None = None
    widest = max((len(tidy(ln)) for ln in lines), default=80) or 80

    def close():
        nonlocal current
        if current and current.text:
            blocks.append(current)
        current = None

    previous_short = True
    for raw in lines:
        line = tidy(raw)
        if re.fullmatch(r"(page \d+( of \d+)?|\d{1,3}( of \d{1,3})?)", line, re.I):
            continue  # a page number: the text around it may be one paragraph
        if not line:
            close()
            previous_short = True
            continue
        starts_item = bool(_BULLET.match(raw) or _NUMBERED.match(line))
        looks_label = bool(re.match(r"^[A-Z][^.:]{1,60}:(\s|$)", line))
        short_line = len(line) <= 70 and not line.endswith((".", ",", ";"))
        if starts_item or looks_label or current is None or previous_short or (short_line and line.istitle()):
            close()
            current = _classify_line(line)
        else:
            joiner = "" if re.search(r"\w-$", current.text) and re.match(r"[\da-z]", line) else " "
            current.text = f"{current.text}{joiner}{line}"
        previous_short = len(line) < 0.6 * widest and line.endswith((".", ":", "!", "?"))
        if short_line and not starts_item and len(line.split()) <= 8 and not _CONTINUES.search(line):
            previous_short = True
    close()
    return blocks


def _classify_line(text: str) -> Block:
    if _BULLET.match(text):
        return Block("item", _BULLET.sub("", text))
    if _NUMBERED.match(text):
        return Block("item", _NUMBERED.sub("", text), ordered=True)
    return Block("para", text)
