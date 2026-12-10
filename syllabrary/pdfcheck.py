"""Small, dependency-free checks on uploaded PDFs.

These are guard rails, not a full accessibility audit: they confirm a file is
a PDF and look for the structure tree that tagged (screen-reader-friendly)
PDFs carry. A PDF can have tags and still have accessibility problems.
"""

from __future__ import annotations

import re
import zlib

_STREAM = re.compile(rb"stream\r?\n(.*?)endstream", re.S)
_MAX_INFLATE = 2_000_000  # bytes inflated per stream; guards against zip bombs
MAX_TOTAL_INFLATE = 20_000_000  # bytes inflated for the whole file
MAX_STREAMS = 500  # compressed streams looked at


def is_pdf(data: bytes) -> bool:
    # The header may follow a little junk; readers accept it within the first 1 KB.
    return b"%PDF-" in data[:1024]


def looks_tagged(data: bytes) -> bool:
    """True if the PDF has a structure tree (/StructTreeRoot).

    Modern PDFs often keep their catalog in a compressed object stream, so
    Flate-compressed streams are inflated and searched too, within limits:
    at most MAX_STREAMS streams, _MAX_INFLATE bytes each and MAX_TOTAL_INFLATE
    bytes in all, so a hostile upload can't make the server inflate gigabytes.
    The search stops at the first structure tree it finds. A file that hits
    a limit counts as untagged, which only shows the faculty member a hint.
    """
    if b"/StructTreeRoot" in data:
        return True
    budget = MAX_TOTAL_INFLATE
    for count, match in enumerate(_STREAM.finditer(data)):
        if count >= MAX_STREAMS or budget <= 0:
            return False
        try:
            chunk = zlib.decompressobj().decompress(match.group(1), min(_MAX_INFLATE, budget))
        except zlib.error:
            continue
        if b"/StructTreeRoot" in chunk:
            return True
        budget -= len(chunk)
    return False
