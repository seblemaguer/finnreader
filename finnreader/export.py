"""Export a PDF with its translated words to a text format: org-mode, Markdown and others.

Each format is a :class:`Format` in :data:`FORMATS`. Adding a text format is adding an entry: how
to write a heading, how to attach a translation to a word, a default template and a file suffix.
A format that is not a text template (the PDF with a dictionary, the TSV table) gives a ``write``
function instead.

Templates are plain text where ``{ID}`` (a new UUID), ``{TITLE}``, ``{DATE}`` (e.g.
"14 November 2026") and ``{CONTENT}`` are replaced.
"""
from __future__ import annotations

import datetime
import itertools
import uuid
from bisect import bisect_right
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import pymupdf

from . import dictionary
from . import document as d
from .document import Mark, PathLike, annotate, blocks, book_pages, split_sentences
from .translators import translate


@dataclass(frozen=True)
class Format:
    """An export format.

    Attributes
    ----------
    suffix : str
        File suffix of the export, e.g. ``".org"``.
    heading : callable, optional
        ``heading(level, title) -> str``, level 1 being the top; text formats only.
    template : str
        Default template; empty for a format that has none.
    annotate : callable
        ``annotate(word, translation) -> str``; the translation is never empty.
    write : callable, optional
        ``write(pdf_path, marks, out, **info)`` writes the export itself, for formats that are not text.
    """

    suffix: str
    heading: Callable[[int, str], str] | None = None
    template: str = ""
    annotate: Callable[[str, str], str] = annotate
    write: Callable[..., None] | None = None


ORG_TEMPLATE = """:PROPERTIES:
:ID:       {ID}
:END:
#+TITLE: {TITLE}
#+DATE: {DATE}
#+STARTUP: showall

{CONTENT}
"""

# shortcut: a title with a double quote breaks the front matter; escape it if that ever happens
MARKDOWN_TEMPLATE = """---
id: {ID}
title: "{TITLE}"
date: {DATE}
---

{CONTENT}
"""

TSV_HEADER = ("Word", "Translated Word", "Category", "Example", "Translated Example")


def examples(pdf_path: PathLike, marks: Mapping[str, Mark]) -> dict[str, str]:
    """Find the sentence each mark is in.

    Parameters
    ----------
    pdf_path : str or os.PathLike
        The PDF.
    marks : mapping of str to Mark
        Its marks, by id.

    Returns
    -------
    dict of str to str
        The sentence, by mark id, as :func:`render` writes it; a mark in a heading has none.
    """
    # each mark's id takes the place of its translation, so blocks() says which word of a paragraph it is
    _, content = blocks(pdf_path, {mid: {**m, "translation": "\0" + mid} for mid, m in marks.items()})
    found = {}
    for kind, para in content:
        if kind == "para":
            sentences = split_sentences(" ".join(word for word, _ in para))  # keeps one token per word
            ends = list(itertools.accumulate(len(s.split()) for s in sentences))
            for i, (_, tag) in enumerate(para):
                if tag:
                    found[tag[1:]] = sentences[bisect_right(ends, i)]
    return found


def write_tsv(pdf_path: PathLike, marks: Mapping[str, Mark], out: Path, *, source: str, target: str,
              engines: list[str], keep_case: bool = False, **info: Any) -> None:
    """Write the marked words as a TSV table: dictionary form, the sentence the word is in, and translations.

    Columns: see :data:`TSV_HEADER`. The word is the dictionary form (the word as marked when it has none),
    with its translation, both in lower case unless `keep_case`; the category is ``text``. Tabs and line
    breaks in a field become spaces.

    Parameters
    ----------
    pdf_path : str or os.PathLike
        The PDF.
    marks : mapping of str to Mark
        Its marks, by id.
    out : Path
        The TSV file to write.
    source, target : str
        Language codes, to translate the sentences.
    engines : list of str
        The translators to translate them with, tried in order.
    keep_case : bool
        Keep the capitals of the word and its translation, e.g. for names; the sentences always keep theirs.
    **info
        Ignored (metadata for other formats).

    Raises
    ------
    RuntimeError
        If no translator can translate a dictionary form or a sentence.
    """
    found, translated = examples(pdf_path, marks), {"": ""}

    def tr(text: str) -> str:  # each text once: a sentence or a word can come back many times
        if text not in translated:
            translated[text] = translate(engines, source, target, text)
        return translated[text]

    rows = [TSV_HEADER]
    for m in sorted(marks.values(), key=lambda m: d._key_tuple(m["keys"][0])):
        stem = m.get("lemma") or m["lookup"]
        # the word as marked is already the dictionary form: its translation is the reader's, perhaps fixed by hand
        stem_tr = m["translation"] if stem.lower() == m["lookup"].lower() and m["translation"] else tr(stem)
        if not keep_case:  # a word alone is often translated with a capital: "kahvi" -> "Coffee"
            stem, stem_tr = stem.lower(), stem_tr.lower()
        sentence = found.get(m["id"], "")
        rows.append((stem, stem_tr, "text", sentence, tr(sentence)))
    out.write_text("".join("\t".join(" ".join(field.split()) for field in row) + "\n" for row in rows), encoding="utf-8")


FORMATS: dict[str, Format] = {
    "org": Format(".org", lambda level, title: "*" * level + " " + title, ORG_TEMPLATE),
    "markdown": Format(".md", lambda level, title: "#" * level + " " + title, MARKDOWN_TEMPLATE),
    "pdf-dictionary": Format(".shared.pdf", write=dictionary.write),
    "tsv": Format(".tsv", write=write_tsv),
}

MONTHS = ("January", "February", "March", "April", "May", "June", "July", "August", "September", "October",
          "November", "December")  # not strftime("%B"): Qt sets the process locale, which would give "marraskuu"


def long_date(day: datetime.date | None = None) -> str:
    """Format a date for ``{DATE}``, in English whatever the locale.

    Parameters
    ----------
    day : datetime.date, optional
        Defaults to today.

    Returns
    -------
    str
        e.g. ``"14 November 2026"``.
    """
    day = day or datetime.date.today()
    return f"{day.day} {MONTHS[day.month - 1]} {day.year}"


def output_path(pdf_path: PathLike, fmt: str) -> Path:
    """Return the export file of a PDF: same folder and name, the format's suffix.

    Parameters
    ----------
    pdf_path : str or os.PathLike
        The PDF.
    fmt : str
        A name in :data:`FORMATS`.

    Returns
    -------
    Path
        The file next to the PDF.
    """
    return Path(pdf_path).with_suffix(FORMATS[fmt].suffix)


def render(pdf_path: PathLike, marks: Mapping[str, Mark], fmt: str = "org", template: str | None = None,
           title: str | None = None) -> str:
    """Write a PDF and the translations of its marks in an export format.

    The PDF outline becomes headings, each marked word or phrase is followed by its translation,
    and paragraphs are written one sentence per line.

    Parameters
    ----------
    pdf_path : str or os.PathLike
        The PDF.
    marks : mapping of str to Mark
        Its marks.
    fmt : str
        A name in :data:`FORMATS`.
    template : str, optional
        Defaults to the format's template.
    title : str, optional
        Defaults to the PDF's title metadata, then its file name.

    Returns
    -------
    str
        The document.

    Raises
    ------
    KeyError
        If `fmt` is not a known format.
    """
    f = FORMATS[fmt]
    assert f.heading, f"{fmt} is not a text format"
    pdf_title, content = blocks(pdf_path, marks)
    chunks = [f.heading(*value) if kind == "head" else
              "\n".join(split_sentences(" ".join(f.annotate(w, tr) if tr else w for w, tr in value)))
              for kind, value in content]
    return ((template or f.template).replace("{ID}", str(uuid.uuid4()).upper())
            .replace("{TITLE}", title or pdf_title).replace("{DATE}", long_date())
            .replace("{CONTENT}", "\n\n".join(chunks)))


def write(pdf_path: PathLike, marks: Mapping[str, Mark], fmt: str = "org", template: str | None = None,
          **info: Any) -> Path:
    """Write the export of a PDF next to it.

    A PDF that already has a dictionary is its own ``pdf-dictionary`` export: its dictionary is replaced.

    Parameters
    ----------
    pdf_path : str or os.PathLike
        The PDF.
    marks : mapping of str to Mark
        Its marks.
    fmt : str
        A name in :data:`FORMATS`.
    template : str, optional
        For text formats; defaults to the format's template.
    **info
        Metadata stored in a PDF export, e.g. ``source``, ``target`` and ``engines`` (the TSV export
        translates its sentences with them), and ``keep_case`` for the TSV export.

    Returns
    -------
    Path
        The file written.
    """
    out = output_path(pdf_path, fmt)
    if fmt != "tsv":
        info.pop("keep_case", None)  # a TSV option, not metadata of the PDF
    if (f := FORMATS[fmt]).write:
        if fmt == "pdf-dictionary":
            with pymupdf.open(pdf_path) as doc:
                if book_pages(doc) < len(doc):
                    out = Path(pdf_path)
        f.write(pdf_path, marks, out, **info)
    else:
        out.write_text(render(pdf_path, marks, fmt, template), encoding="utf-8")
    return out
