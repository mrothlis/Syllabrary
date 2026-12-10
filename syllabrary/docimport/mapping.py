"""Sort a syllabus's blocks into template sections.

Headings and "Label:" lines are matched against plain-English patterns for
each template section key. The patterns are generic (they describe what most
syllabi call these parts) and can be extended or replaced with a JSON file:

    {"aliases": {"ai_use": ["chatbot policy"], "schedule": ["topics by week"]},
     "replace": false}

Keys that the target template doesn't have are skipped, and their text goes to
the fallback section (by default "additional_policies") under its original
heading, so nothing is lost silently. "@sis" marks text that the student
information system already provides (meeting times, rooms), which is dropped.
"""

from __future__ import annotations

import html
import json
import re
from dataclasses import dataclass, field
from difflib import SequenceMatcher
from pathlib import Path

from .extract import Block

SIS = "@sis"

# Checked in order; the first match wins, so specific names come before broad ones.
DEFAULT_ALIASES: list[tuple[str, list[str]]] = [
    (
        SIS,
        [
            r"(class |course )?meeting (days?|times?|days and times?|place|location)( and \w+)*",
            r"(class )?(days|times?|location|room|classroom|building)( and (time|room|location))?",
            r"credit hours?",
            r"credits?",
            r"(course )?modality",
            r"delivery (mode|method)",
            r"(course )?(crn|section|term|semester)",
        ],
    ),
    ("core_impacts", [r"core impacts.*", r"impacts statement", r"orienting question", r"career[- ]ready competencies"]),
    ("ai_use", [r".*\b(ai|a\.i\.|artificial intelligence|generative ai|genai|chatgpt)\b.*"]),
    ("title_ix", [r".*\btitle ix\b.*", r"(sexual )?(harassment|misconduct|discrimination)( policy| statement)?"]),
    (
        "accessibility",
        [r".*\b(ada|section 504|disabilit(y|ies)|accommodations?)\b.*", r".*\baccessibility( statement)?"],
    ),
    (
        "academic_integrity",
        [r".*\bacademic (honesty|integrity|misconduct|dishonesty)\b.*", r"plagiarism( policy)?", r"honor code"],
    ),
    (
        "attendance",
        [
            r"(course |class )?attendance( and participation)?( policy)?",
            r"participation and attendance( policy)?",
            r"attendance and (class )?(participation|activities)( policy)?",
            r"absences?( policy)?",
        ],
    ),
    (
        "instructor_info",
        [
            r"instructors?('s?|’s?)?( information| contact( information)?| details)?",
            r"(professor|faculty|contact)( information)?",
            r"(student |virtual )?office hours",
            r"(drop-in|student) hours",
        ],
    ),
    (
        "learning_outcomes",
        [
            r"(course |student |expected )?learning (outcomes|objectives|goals)",
            r"(overall )?course (outcomes|objectives|goals)",
            r"(expected |intended )?(outcomes|objectives)",
            r"slos?",
        ],
    ),
    (
        "required_materials",
        [
            r"(required |course )?(materials|texts?|textbooks?|textbook\(s\)|readings)",
            r"required (text|textbook|lab manual|readings?)( and materials)?",
            r"(online readings|course packs?|equipment( / supplies| and supplies)?|supplies)",
            r"(texts?|textbooks?) and materials",
            r"(required|recommended|required and recommended)( learning| course)? (materials|texts?|textbooks?|resources)",
        ],
    ),
    (
        "grading",
        [
            r"grading( policy| scale| criteria| procedures?| system)?",
            r"(course )?grades?( distribution| scale)?",
            r"(course )?(evaluation|assessment)( process| and grading| methods?)?",
            r"how you will be graded",
            r"(final )?grade (breakdown|calculation|distribution)",
            r"methods? (and frequency )?of evaluations?",
            r"grading and (coursework|assignments)",
        ],
    ),
    (
        "schedule",
        [
            r"((tentative|weekly|course|class) )*(schedule|calendar)( of (topics|activities|assignments))?",
            r"important dates",
            r"(tentative )?weekly (progression|outline|topics)",
            r"course (outline|topics)",
            r"topics( covered)?",
        ],
    ),
    (
        "description",
        [
            r"(course |catalog )?description( \(catalog\))?",
            r"course (information|overview)",
            r"about (this|the) course",
            r"prerequisites?( and corequisites)?",
            r"co-?requisites?",
            r"(why this course matters|course purpose)",
        ],
    ),
    (
        "additional_policies",
        [
            r".*\bpolic(y|ies)\b.*",
            r"(institution|university|college)[- ]wide( policies)?",
            r"(student )?(resources|support services)",
            r"late (work|assignments?|submissions?)",
            r"make-?ups?( exams?| work)?",
            r"communication( expectations)?",
            r"netiquette",
            r"technology( requirements)?",
            r"withdrawals?( statement)?",
            r"professionalism",
            r"(student )?conduct",
            r"respectful conduct",
            r"disclaimer",
        ],
    ),
]

# Headings that are the title block or say nothing on their own.
_SKIP_HEADINGS = [r"syllabus", r"course syllabus", r"(spring|summer|fall|winter)( semester| term)? \d{4}"]

# A label that only repeats the section's name ("Course Description:" in the description) is dropped.
REDUNDANT_LABELS = {
    "description": r"(course |catalog )?description.*",
    "attendance": r"(course |class )?attendance( and participation)?( policy)?",
    "ai_use": r"((use of )?(ai|artificial intelligence|generative ai)( use)?( policy| statement)?)",
    "core_impacts": r"core impacts( statement)?",
    "title_ix": r"title ix( statement| policy)?",
    "academic_integrity": r"academic (honesty|integrity)( statement| policy)?",
    "schedule": r"(tentative |course |class )?(schedule|calendar)",
}
_LABEL = re.compile(r"^([A-Z][^:.?!]{1,60}):\s*(.*)$", re.S)
_PLACEHOLDER = re.compile(r"^\((?=[^)]*\b(include|if applicable|insert|delete|remove|optional)\b)[^)]*\)$", re.I)


def normalize(text: str) -> str:
    text = html.unescape(text or "").lower()
    text = re.sub(r"^\s*(\(?(\d{1,2}|[ivx]{1,4}|[a-h])[.)]\s*)+", "", text)  # "2. Grading", "IV) Policies"
    text = re.sub(r"\((if applicable|optional|required)\)", "", text)
    text = re.sub(r"^[a-z]{2,5} ?\d{4}[a-z]{0,2}\b", "", text)  # "ENGL 1101 Course Schedule"
    text = re.sub(r"[–—:*]+", " ", text).replace("&", " and ").replace("/", " and ")
    return re.sub(r"\s+", " ", text).strip(" .")


@dataclass
class Aliases:
    patterns: list[tuple[str, re.Pattern]]

    @classmethod
    def load(cls, path: str | Path | None = None) -> Aliases:
        entries = [(key, list(pats)) for key, pats in DEFAULT_ALIASES]
        if path:
            data = json.loads(Path(path).read_text(encoding="utf-8"))
            extra = [(key, list(pats)) for key, pats in data.get("aliases", {}).items()]
            entries = extra if data.get("replace") else extra + entries  # custom patterns first
        compiled = [(key, re.compile(p, re.I)) for key, pats in entries for p in pats]
        return cls(compiled)

    def match(self, text: str) -> str | None:
        name = normalize(text)
        if not name or len(name) > 80:
            return None
        for key, pattern in self.patterns:
            if pattern.fullmatch(name):
                return key
        return None


@dataclass
class Chunk:
    """Text headed by one heading (or label), headed for one section."""

    key: str | None
    heading: str = ""
    blocks: list[Block] = field(default_factory=list)
    from_label: bool = False


@dataclass
class Mapped:
    chunks: list[Chunk]
    title_block: list[Block]


def split(blocks: list[Block], aliases: Aliases) -> Mapped:
    """Cut the blocks into chunks at headings and recognized labels."""
    chunks: list[Chunk] = []
    title: list[Block] = []
    current: Chunk | None = None
    container: str | None = None  # the key of the last top-level heading
    container_level = 1

    def start(key, heading, from_label=False):
        nonlocal current
        current = Chunk(key, heading, from_label=from_label)
        chunks.append(current)

    for block in blocks:
        if _PLACEHOLDER.match(block.text.strip()):
            continue
        heading_text = None
        if block.kind == "heading" and block.level >= 1:
            heading_text = block.text
        elif block.kind in ("para", "item") and len(block.text.split()) <= 6 and not block.text.endswith((".", ",")):
            if (
                aliases.match(block.text)
                and ":" not in block.text
                and not (block.kind == "item" and re.search(r"[#\d]", block.text))
            ):
                heading_text = block.text  # a PDF heading line
        elif block.kind == "heading":  # title / subtitle
            if current is None:
                title.append(block)
                continue
            heading_text = block.text

        if heading_text is not None:
            if any(re.fullmatch(p, normalize(heading_text)) for p in _SKIP_HEADINGS) and current is None:
                title.append(block)
                continue
            key = aliases.match(heading_text)
            level = block.level if block.kind == "heading" and block.level else 1
            if key == SIS:
                start(SIS, heading_text)  # dropped; the schedule data comes from the SIS
                continue
            if key is None and current is not None and level > container_level:
                current.blocks.append(Block("heading", heading_text, level=level))  # a sub-heading
                continue
            if key is None and current is None and not block.styled:
                title.append(block)
                continue
            if level <= container_level or key is not None:
                if level <= container_level:
                    container, container_level = key, level
            start(key, heading_text)
            continue

        if current is None:
            title.append(block)
            continue

        label = _LABEL.match(block.text) if block.kind in ("para", "item") else None
        if label:
            key = aliases.match(label.group(1))
            if (
                key
                and key == current.key
                and label.group(2).strip()
                and re.fullmatch(REDUNDANT_LABELS.get(key, "$^"), normalize(label.group(1)))
            ):
                current.blocks.append(
                    Block(block.kind, label.group(2).strip().lstrip(":;-\u2013 "), ordered=block.ordered)
                )
                continue
            if key and key != current.key:
                start(key, label.group(1), from_label=True)
                rest = label.group(2).strip().lstrip(":;-\u2013 ")
                if rest and not _PLACEHOLDER.match(rest):
                    current.blocks.append(Block(block.kind, rest, ordered=block.ordered))
                if key == SIS:  # only the labelled line itself is schedule data
                    start(container, "", from_label=True)
                continue
            if key is None and current.from_label and current.key not in (container, SIS):
                # An unknown label ends the labelled part. With no known section to return
                # to, the label names the text that follows (it goes to the fallback).
                start(container, "" if container else label.group(1), from_label=True)
        current.blocks.append(block)
    return Mapped(chunks=[c for c in chunks if c.blocks or c.heading], title_block=title)


# --- Turning chunks into section text ------------------------------------------------


def chunk_text(chunk: Chunk) -> str:
    return "\n".join(b.plain() for b in chunk.blocks)


def contained(part: str, whole: str) -> float:
    """How much of part (0 to 1) appears, in order, in whole: 1.0 for a copied paragraph."""
    words_a, words_b = _words(part), _words(whole)
    if len(words_a) < 8 or not words_b:
        return 0.0
    matcher = SequenceMatcher(None, words_a, words_b, autojunk=False)
    return sum(m.size for m in matcher.get_matching_blocks()) / len(words_a)


def _words(text: str) -> list[str]:
    text = re.sub(r"<[^>]+>", " ", html.unescape(text or "")).lower()
    return re.findall(r"[a-z0-9]+", text)


def to_html(blocks: list[Block], heading: str = "") -> str:
    """Formatted-text sections: paragraphs, lists, sub-headings and tables."""
    out: list[str] = []
    if heading:
        out.append(f"<h3>{html.escape(heading)}</h3>")
    i = 0
    while i < len(blocks):
        b = blocks[i]
        if b.kind == "item":
            tag = "ol" if b.ordered else "ul"
            items = []
            while i < len(blocks) and blocks[i].kind == "item" and blocks[i].ordered == b.ordered:
                items.append(f"<li>{_inline(blocks[i].text)}</li>")
                i += 1
            if len(items) == 1 and b.kind == "item" and not b.ordered:
                out.append(items[0].replace("<li>", "<p>").replace("</li>", "</p>"))
            else:
                out.append(f"<{tag}>{''.join(items)}</{tag}>")
            continue
        if b.kind == "heading":
            level = "h3" if b.level <= 2 and not heading else "h4"
            out.append(f"<{level}>{html.escape(b.text)}</{level}>")
        elif b.kind == "table":
            out.append(_table(b.rows))
        else:
            out.append(f"<p>{_inline(b.text)}</p>")
        i += 1
    return "".join(out)


def _inline(text: str) -> str:
    label = _LABEL.match(text)
    if label and label.group(2):
        return f"<strong>{html.escape(label.group(1))}:</strong> {html.escape(label.group(2))}"
    return html.escape(text)


def _table(rows: list[list[str]]) -> str:
    width = max(len(r) for r in rows)
    rows = [r + [""] * (width - len(r)) for r in rows]
    head = "".join(f'<th scope="col">{html.escape(c)}</th>' for c in rows[0])
    body = "".join("<tr>" + "".join(f"<td>{html.escape(c)}</td>" for c in r) + "</tr>" for r in rows[1:] if any(r))
    return f"<table><thead><tr>{head}</tr></thead><tbody>{body}</tbody></table>"


def to_lines(blocks: list[Block]) -> str:
    """One-item-per-line sections (lists, materials, grading)."""
    lines: list[str] = []
    for b in blocks:
        if b.kind == "table":
            rows = b.rows
            if rows and not re.search(r"\d", " ".join(rows[0])):
                rows = rows[1:]  # a header row
            for r in rows:
                cells = [c for c in r if c]
                if cells:
                    lines.append(": ".join([cells[0], " ".join(cells[1:])]) if len(cells) > 1 else cells[0])
            continue
        if _drop_line(b, b.text.strip()):
            continue
        lines += [t for t in _lines_of(b.text) if t]
    return "\n".join(lines)


_ITEM_START = re.compile(r"^\s*(\(?\d{1,2}[.)]|[\u2022\u25cf\u25aa\-\*])\s+")


def _lines_of(text: str) -> list[str]:
    """Split a paragraph into list lines: a new line only where a number or bullet starts one."""
    out: list[str] = []
    for raw in (text or "").splitlines():
        line = raw.strip()
        if not line:
            continue
        if out and not _ITEM_START.match(line):
            out[-1] = f"{out[-1]} {line}"
        else:
            out.append(line)
    return [_ITEM_START.sub("", line).strip() for line in out]


def _drop_line(b: Block, text: str) -> bool:
    if b.kind in ("para", "heading") and text.endswith(":") and len(text) < 160:
        return True  # a lead-in such as "Students will be able to:"
    if not re.search(r"\d", text) and re.search(r"\b(percent(age)?|points|weight)\b", text, re.I) and len(text) < 80:
        return True  # a table header that lost its table, e.g. "Assignment / Activity Percentage / Points"
    return False
