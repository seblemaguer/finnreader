"""A copy of a PDF for sharing, with a dictionary of its marked words at the end.

Each marked word links to its dictionary entry, and each entry links back to every place the word
is marked. The copy also carries the vocabulary inside it, so FinnReader reads it like the original.
FinnReader does not follow links: clicking a word there still shows its translation.
"""
from __future__ import annotations

from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any

import pymupdf

from . import document as d
from .document import Mark, PathLike

# Catalog key holding the first dictionary page: a shared copy exported again gets its dictionary
# replaced, not a second one. Kept apart from the embedded vocabulary, which FinnReader rewrites.
PAGE_KEY = "FinnReaderDictionary"

MARGIN, SIZE, LEADING, INDENT = 56, 11, 16, 18
# shortcut: the PDF base fonts only cover Latin-1 (Finnish, Swedish, German, French…); embed a
# Unicode font when a language outside it needs a dictionary
FONT, BOLD = "helv", "hebo"
INK, MUTED, LINK = (0.12, 0.14, 0.16), (0.42, 0.45, 0.5), (0.0, 0.47, 0.42)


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


def _wrap(text: str, font: str, width: float) -> list[str]:
    """Split text into lines no wider than `width` points (a single long word overflows)."""
    lines = [""]
    for word in text.split():
        test = f"{lines[-1]} {word}".strip()
        if lines[-1] and pymupdf.get_text_length(test, font, SIZE) > width:
            lines.append(word)
        else:
            lines[-1] = test
    return lines


class _Writer:
    """Lays out text on new pages at the end of a document, top to bottom."""

    def __init__(self, doc: pymupdf.Document, size: pymupdf.Rect) -> None:
        self.doc, self.size = doc, size
        self.page: pymupdf.Page
        self.y = 0.0
        self.new_page()

    def new_page(self) -> None:
        self.page = self.doc.new_page(width=self.size.width, height=self.size.height)
        self.y = MARGIN

    def need(self, lines: int) -> None:
        """Start a new page unless `lines` more lines fit on this one."""
        if self.y + lines * LEADING > self.size.height - MARGIN:
            self.new_page()

    def text(self, x: float, s: str, font: str = FONT, color: Sequence[float] = INK, size: float = SIZE) -> float:
        """Write `s` on the current line at `x`; return the x after it."""
        self.page.insert_text((x, self.y + size), s, fontname=font, fontsize=size, color=color)
        return x + pymupdf.get_text_length(s, font, size)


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

    out = _Writer(doc, doc[first - 1].rect)
    right = out.size.width - MARGIN
    out.text(MARGIN, "Dictionary", BOLD, size=20)
    out.y += 2 * LEADING
    found = entries(marks)
    for head, translation, ms in found:
        lines = _wrap(translation or "–", FONT, right - MARGIN - INDENT)
        out.need(2 + len(lines))
        entry_page, entry_y = out.page.number, out.y
        x = out.text(MARGIN, head, BOLD)
        out.text(x, "  " + lines[0])
        for line in lines[1:]:
            out.y += LEADING
            out.text(MARGIN + INDENT, line)
        out.y += LEADING
        x = MARGIN + INDENT
        for m in ms:  # back-references: "talossa p. 3", each a link to that place
            label = f"{m['lookup']} p. {m['page'] + 1}"  # lookup: the word without punctuation
            width = pymupdf.get_text_length(label, FONT, SIZE - 1)
            if x + width > right and x > MARGIN + INDENT:
                out.y += LEADING
                out.need(1)
                x = MARGIN + INDENT
            out.text(x, label, color=LINK, size=SIZE - 1)
            r = m["rects"][0]
            out.page.insert_link({"kind": pymupdf.LINK_GOTO, "from": pymupdf.Rect(x, out.y, x + width, out.y + LEADING),
                                  "page": m["page"], "to": pymupdf.Point(r[0], max(r[1] - 40, 0))})
            x += width + 14
            for rect in m["rects"]:  # the word → this entry
                doc[m["page"]].insert_link({"kind": pymupdf.LINK_GOTO, "from": pymupdf.Rect(rect),
                                            "page": entry_page, "to": pymupdf.Point(MARGIN, max(entry_y - 20, 0))})
        out.y += LEADING * 1.6
    return len(found)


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
