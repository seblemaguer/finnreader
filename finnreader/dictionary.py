"""A copy of a PDF for sharing, with a dictionary of its marked words at the end.

Each marked word links to its dictionary entry, and each entry links back to every place the word
is marked. The copy also carries the vocabulary inside it, so FinnReader reads it like the original.
FinnReader does not follow links: clicking a word there still shows its translation.
"""
from __future__ import annotations

from collections.abc import Mapping
from html import escape
from pathlib import Path
from typing import Any

import pymupdf

from . import document as d
from .document import Mark, PathLike

# Catalog key holding the first dictionary page: a shared copy exported again gets its dictionary
# replaced, not a second one. Kept apart from the embedded vocabulary, which FinnReader rewrites.
PAGE_KEY = "FinnReaderDictionary"

# The dictionary is laid out as HTML by MuPDF, whose built-in Noto fonts cover every script: the
# fonts used are embedded in the PDF, and nothing needs installing or downloading.
MARGIN = 56
CSS = """
h1 { font-family: sans-serif; font-size: 20pt; margin: 0 0 12pt 0; }
p { font-family: sans-serif; font-size: 11pt; color: #1f2328; margin: 0; }
p.entry { margin-top: 9pt; }
b { font-weight: bold; }
p.refs { font-size: 10pt; color: #00786b; margin-left: 18pt; }
"""


def entries(marks: Mapping[str, Mark]) -> list[tuple[str, str, list[Mark]]]:
    """Group marks by dictionary form, in alphabetical order.

    Parameters
    ----------
    marks : mapping of str to Mark
        The marks, by id.

    Returns
    -------
    list of (str, str, list of Mark)
        Headword (the dictionary form, else the word as marked), its translations joined by
        ``"; "``, and its marks in reading order.
    """
    groups: dict[str, list[Mark]] = {}
    for m in sorted(marks.values(), key=lambda m: d._key_tuple(m["keys"][0])):
        if head := (m.get("lemma") or m["lookup"]).strip().lower():
            groups.setdefault(head, []).append(m)
    return [(head, "; ".join(dict.fromkeys(m["translation"] for m in ms if m["translation"])), ms)
            for head, ms in sorted(groups.items(), key=lambda g: g[0].casefold())]


def add_dictionary(doc: pymupdf.Document, marks: Mapping[str, Mark]) -> int:
    """Append the dictionary pages and the links between words and entries, in memory.

    Parameters
    ----------
    doc : pymupdf.Document
        The PDF; a dictionary added by an earlier export is replaced.
    marks : mapping of str to Mark
        Its marks, by id.

    Returns
    -------
    int
        The number of entries.
    """
    kind, value = doc.xref_get_key(doc.pdf_catalog(), PAGE_KEY)
    if kind == "int":
        old = int(value)
        for page in doc.pages(0, old):  # the word → entry links of the earlier export
            for link in page.get_links():
                if link["kind"] == pymupdf.LINK_GOTO and link["page"] >= old:
                    page.delete_link(link)
        doc.delete_pages(from_page=old)
    first = doc.page_count
    doc.xref_set_key(doc.pdf_catalog(), PAGE_KEY, str(first))

    found = entries(marks)
    parts = ["<h1>Dictionary</h1>"]
    for i, (head, translation, ms) in enumerate(found):
        refs = " &nbsp; ".join(f'<span id="r{i}_{j}">{_nobreak(m["lookup"])}&nbsp;p.&nbsp;{m["page"] + 1}</span>'
                               for j, m in enumerate(ms))
        parts.append(f'<p class="entry" id="e{i}"><b>{escape(head)}</b> &nbsp;{escape(translation or "–")}</p>'
                     f'<p class="refs">{refs}</p>')
    where: dict[str, tuple[int, pymupdf.Rect]] = {}  # id -> (page in the dictionary, its box)

    def position(pos: Any) -> None:  # an element is reported in pieces: join them
        if pos.id:
            page, rect = where.get(pos.id, (pos.page_num - 1, pymupdf.Rect(pos.rect)))
            where[pos.id] = (page, rect | pymupdf.Rect(pos.rect))
    size = doc[first - 1].rect
    pages = pymupdf.Story("".join(parts), user_css=CSS).write_with_links(
        lambda n, filled: (size, size + (MARGIN, MARGIN, -MARGIN, -MARGIN), None), position)
    doc.insert_pdf(pages)

    for i, (_, _, ms) in enumerate(found):
        entry_page, entry = where[f"e{i}"]
        for j, m in enumerate(ms):
            ref_page, ref = where[f"r{i}_{j}"]
            r = m["rects"][0]  # the entry -> this place of the word
            doc[first + ref_page].insert_link({"kind": pymupdf.LINK_GOTO, "from": ref, "page": m["page"],
                                               "to": pymupdf.Point(r[0], max(r[1] - 40, 0))})
            for rect in m["rects"]:  # the word -> this entry
                doc[m["page"]].insert_link({"kind": pymupdf.LINK_GOTO, "from": pymupdf.Rect(rect),
                                            "page": first + entry_page,
                                            "to": pymupdf.Point(MARGIN, max(entry.y0 - 20, 0))})
    return len(found)


def _nobreak(text: str) -> str:
    """Escape text for HTML and keep it on one line."""
    return escape(text).replace(" ", "&nbsp;")


def write(pdf_path: PathLike, marks: Mapping[str, Mark], out: Path, **info: Any) -> None:
    """Write the shared copy of a PDF: highlights, vocabulary inside, dictionary and links.

    Parameters
    ----------
    pdf_path : str or os.PathLike
        The PDF, as saved (its highlights are in the file).
    marks : mapping of str to Mark
        Its marks, by id.
    out : Path
        The copy to write; it must not be `pdf_path`.
    **info
        Extra metadata fields, e.g. ``source`` and ``target``.
    """
    with pymupdf.open(pdf_path) as doc:
        d.embed_metadata(doc, d.metadata(out, marks, **info))
        add_dictionary(doc, marks)
        tmp = out.with_suffix(".tmp")
        doc.save(tmp, garbage=1, deflate=True)
    tmp.replace(out)
