"""A dictionary of the marked words at the end of a PDF, for readers who use another PDF viewer.

Each marked word links to its dictionary entry, and each entry links back to every place the word
is marked. A shared copy also carries the vocabulary inside it, so FinnReader reads it like the
original. FinnReader itself never shows the dictionary (:func:`finnreader.document.book_pages`) and
does not follow the links: clicking a word there still shows its translation.

A PDF has at most one dictionary: it is replaced, never added to.
"""
from __future__ import annotations

import hashlib
import io
import os
from collections import Counter
from collections.abc import Mapping
from html import escape
from itertools import groupby
from pathlib import Path
from typing import Any

import pymupdf

from . import document as d
from .document import Mark, PathLike

# The dictionary is laid out as HTML by MuPDF, whose built-in Noto fonts cover every script: the
# characters used are embedded in the PDF, and nothing needs installing or downloading.
MARGIN, GAP, COLUMN = 48, 28, 145  # page margin, space between columns, narrowest column
ACCENT, RULE = "#00796b", (0.85, 0.87, 0.87)
CSS = f"""
body {{ margin: 0; font-family: sans-serif; font-size: 9.5pt; line-height: 1.3; color: #1f2328; }}
p {{ margin: 0; }}
p.title {{ font-size: 20pt; font-weight: bold; }}
p.count {{ font-size: 9pt; color: #6b7280; }}
p.letter {{ font-size: 12pt; font-weight: bold; color: {ACCENT}; margin: 0 0 2pt 0; }}
p.entry {{ margin: 0 0 3pt 10pt; text-indent: -10pt; }}
span.refs {{ font-size: 8pt; color: {ACCENT}; }}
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


def _entry_html(head: str, translation: str, marks: list[Mark]) -> str:
    """Write an entry: headword, translations, then the pages of its marks (ids ``r0``, ``r1``…)."""
    total, seen = Counter(m["page"] for m in marks), Counter[int]()
    refs = []
    for j, m in enumerate(marks):
        page = m["page"]
        letter = chr(ord("a") + seen[page] % 26) if total[page] > 1 else ""  # 3a, 3b: twice on page 3
        seen[page] += 1
        refs.append(f'<span id="r{j}">{page + 1}{letter}</span>')
    return (f'<p class="entry"><span id="e"><b>{escape(head)}</b></span>&nbsp; {escape(translation or "–")}&nbsp; '
            f'<span class="refs">{", ".join(refs)}</span></p>')


def _layout(found: list[tuple[str, str, list[Mark]]], size: pymupdf.Rect
            ) -> tuple[pymupdf.Document, list[dict[str, tuple[int, pymupdf.Rect]]]]:
    """Lay the entries out in columns, an entry never cut between two of them.

    Parameters
    ----------
    found : list
        The entries, see :func:`entries`.
    size : pymupdf.Rect
        The page size.

    Returns
    -------
    pages : pymupdf.Document
        The dictionary pages.
    places : list of dict
        For each entry, the page and box of its headword (``"e"``) and of its references (``"r0"``…).
    """
    box = pymupdf.Rect(0, 0, size.width, size.height)
    if box.width < 200 or box.height < 250:  # too small for an entry to fit: A5 pages instead
        box = pymupdf.Rect(0, 0, 420, 595)
    inner = box + (MARGIN, MARGIN, -MARGIN, -MARGIN)
    columns = min(2, max(1, int((inner.width + GAP) // (COLUMN + GAP))))
    width = (inner.width - GAP * (columns - 1)) / columns
    buffer = io.BytesIO()
    writer = pymupdf.DocumentWriter(buffer)
    device = writer.begin_page(box)
    page, column, top, y = 0, 0, inner.y0, inner.y0

    def story(html: str) -> pymupdf.Story:
        return pymupdf.Story(html, user_css=CSS)

    title = story(f'<p class="title">Dictionary</p><p class="count">{len(found)} word{"s" * (len(found) != 1)}</p>')
    _, filled = title.place(inner)
    title.draw(device)
    rule = filled[3] + 6
    top = y = rule + 10

    places: list[dict[str, tuple[int, pymupdf.Rect]]] = []
    for letter, group in groupby(found, key=lambda e: e[0][0].upper() if e[0][0].isalpha() else "#"):
        for i, (head, translation, marks) in enumerate(group):
            # a letter goes with its first entry, so it is never left alone at the end of a column
            html = (f'<p class="letter">{escape(letter)}</p>' if i == 0 else "") + _entry_html(head, translation, marks)
            where: dict[str, tuple[int, pymupdf.Rect]] = {}
            places.append(where)
            text, more = story(html), 1
            if i == 0 and y > top:
                y += 8  # space above a letter, except at the top of a column
            while more:
                x = inner.x0 + column * (width + GAP)
                more, filled = text.place(pymupdf.Rect(x, y, x + width, inner.y1))
                if more and y > top:  # does not fit under the previous entry: next column
                    text = story(html)
                else:
                    def position(pos: Any) -> None:  # an element is reported in pieces: join them
                        if pos.id:
                            known = where.get(pos.id, (page, pymupdf.Rect(pos.rect)))
                            if known[0] == page:
                                where[pos.id] = (page, known[1] | pymupdf.Rect(pos.rect))
                    text.element_positions(position)
                    text.draw(device)
                    y = filled[3]
                if more:
                    column += 1
                    if column == columns:
                        writer.end_page()
                        device = writer.begin_page(box)
                        page, column, top = page + 1, 0, inner.y0
                    y = top
    writer.end_page()
    writer.close()
    pages = pymupdf.open("pdf", buffer.getvalue())
    pages[0].draw_line((inner.x0, rule), (inner.x1, rule), color=RULE, width=0.8)
    pages.subset_fonts()  # whole fonts would add megabytes
    return pages, places


def _digest(found: list[tuple[str, str, list[Mark]]]) -> str:
    """Return a fingerprint of a dictionary: the same one means it need not be written again."""
    content = [CSS, [(head, tr, [(m["page"], m["rects"]) for m in ms]) for head, tr, ms in found]]
    return hashlib.sha256(repr(content).encode()).hexdigest()[:16]


def add_dictionary(doc: pymupdf.Document, marks: Mapping[str, Mark]) -> None:
    """Write the dictionary pages and the links between words and entries, in memory.

    Parameters
    ----------
    doc : pymupdf.Document
        The PDF; the dictionary it already has is replaced.
    marks : mapping of str to Mark
        Its marks, by id.
    """
    first = d.book_pages(doc)
    if first < len(doc):
        for page in doc.pages(0, first):  # the word → entry links of the old dictionary
            for link in page.get_links():
                if link["kind"] == pymupdf.LINK_GOTO and link["page"] >= first:
                    page.delete_link(link)
        doc.delete_pages(from_page=first)
    doc.xref_set_key(doc.pdf_catalog(), d.DICTIONARY_KEY, "null")  # how the first version found its pages

    found = entries(marks)
    pages, places = _layout(found, doc[first - 1].rect)
    doc.insert_pdf(pages)
    for i in range(first, len(doc)):
        doc.xref_set_key(doc.page_xref(i), d.DICTIONARY_KEY, f"({_digest(found)})")

    def link(page: int, box: pymupdf.Rect, to_page: int, to: pymupdf.Point) -> None:
        doc[page].insert_link({"kind": pymupdf.LINK_GOTO, "from": box, "page": to_page, "to": to})

    for (_, _, ms), where in zip(found, places):
        entry_page, entry = where["e"]
        for j, m in enumerate(ms):
            x, y = m["rects"][0][:2]
            ref_page, ref = where[f"r{j}"]
            link(first + ref_page, ref + (-1, -1, 1, 1), m["page"], pymupdf.Point(x, max(y - 40, 0)))
            for rect in m["rects"]:
                link(m["page"], pymupdf.Rect(rect), first + entry_page, pymupdf.Point(MARGIN, max(entry.y0 - 20, 0)))


def _save(doc: pymupdf.Document, out: Path) -> Path:
    """Save to a temporary file next to `out`, keeping the xrefs (the marks' ids), and return it."""
    tmp = out.with_name(out.name + ".tmp")
    # garbage=1 drops the old dictionary without renumbering.
    # shortcut: its table entries stay, a few bytes per word once compressed (objstms); renumber them
    # (garbage=3) if that ever matters, remapping the marks' ids
    doc.save(tmp, garbage=1, deflate=True, use_objstms=1)
    return tmp


def write(pdf_path: PathLike, marks: Mapping[str, Mark], out: Path, **info: Any) -> None:
    """Write a PDF for sharing: highlights, vocabulary inside, dictionary and links.

    Parameters
    ----------
    pdf_path : str or os.PathLike
        The PDF, as saved (its highlights are in the file).
    marks : mapping of str to Mark
        Its marks, by id.
    out : Path
        The PDF to write; it may be `pdf_path` if nothing has it open.
    **info
        Extra metadata fields, e.g. ``source`` and ``target``.
    """
    with pymupdf.open(pdf_path) as doc:
        d.embed_metadata(doc, d.metadata(out, marks, **info))
        add_dictionary(doc, marks)
        tmp = _save(doc, out)
    os.replace(tmp, out)


def refresh(doc: pymupdf.Document, path: PathLike, marks: Mapping[str, Mark],
            create: bool = False) -> pymupdf.Document:
    """Bring the dictionary of a PDF up to date; nothing happens if it has none (unless `create`), or an up-to-date one.

    Parameters
    ----------
    doc : pymupdf.Document
        The open PDF, saved.
    path : str or os.PathLike
        Its path.
    marks : mapping of str to Mark
        Its marks, by id.
    create : bool
        Add a dictionary if the PDF has none.

    Returns
    -------
    pymupdf.Document
        The document to use from now on: it is reopened when the PDF is written.
    """
    if d.book_pages(doc) == len(doc) and not create:
        return doc
    if doc.xref_get_key(doc.page_xref(len(doc) - 1), d.DICTIONARY_KEY)[1] == _digest(entries(marks)):
        return doc
    with pymupdf.open(path) as work:  # `doc` stays usable if anything fails before the file is replaced
        add_dictionary(work, marks)
        tmp = _save(work, Path(path))
    doc.close()  # Windows cannot replace an open file
    os.replace(tmp, path)
    return pymupdf.open(path)
