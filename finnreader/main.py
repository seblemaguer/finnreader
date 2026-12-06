"""The reader: a Qt backend for the QML interface, and the program's entry point.

Running ``finnreader`` with ``import``, ``export`` or ``subtitles`` runs the batch commands of
:mod:`finnreader.cli` instead of opening the reader.
"""
from __future__ import annotations

import copy
import itertools
import os
import re
import shutil
import sys
import threading
from collections import OrderedDict
from concurrent.futures import Future, ThreadPoolExecutor
from pathlib import Path

import pymupdf
from PySide6.QtCore import Property, QObject, QSize, QTimer, QUrl, Signal, Slot
from PySide6.QtGui import QGuiApplication, QIcon, QImage
from PySide6.QtQml import QQmlApplicationEngine
from PySide6.QtQuick import QQuickImageProvider
from PySide6.QtQuickControls2 import QQuickStyle

from . import config
from . import dictionary
from . import document as d
from . import export
from . import languages
from . import lemmas
from . import subtitles
from .config import Config
from .document import Mark, Word
from .translators import DEFAULT_OPUS_MODEL, ENGINES, OPUS, load_plugins, translate

DOC_LOCK = threading.Lock()  # MuPDF documents are not thread-safe

CacheKey = tuple[tuple[str, ...], str, str, str, str]
"""``(engines, opus model, source, target, word)``: what a cached translation depends on."""


class PageProvider(QQuickImageProvider):
    """Render PDF pages for QML as ``image://page/<page>/<scale>/<revision>``.

    The revision only changes the URL after a highlight change, so that Qt asks again.

    Parameters
    ----------
    backend : Backend
        Holds the open document.
    """

    CACHE_SIZE = 12  # rendered pages kept (~5 MB each on a high-DPI screen)

    def __init__(self, backend: Backend) -> None:
        super().__init__(QQuickImageProvider.ImageType.Image)
        self.backend = backend
        # Qt re-requests pages whose delegates were recycled: don't re-render them
        self._cache: OrderedDict[str, QImage] = OrderedDict()
        self._book = 0  # Backend.book of the cached pages

    def requestImage(self, id_: str, size: QSize, requested: QSize) -> QImage:
        """Render a page, or return it from the cache.

        Parameters
        ----------
        id_ : str
            ``<page>/<scale>/<revision>``.
        size : QSize
            Unused.
        requested : QSize
            Unused: the scale is in the id.

        Returns
        -------
        QImage
            The page.
        """
        page, scale = int(id_.split("/")[0]), float(id_.split("/")[1])
        with DOC_LOCK:
            doc = self.backend.doc
            if doc is None or page >= d.book_pages(doc):  # a late request for the previous book
                return QImage()
            if self._book != self.backend.book:  # another book: drop its pages (not after a save, same pages)
                self._cache.clear()
                self._book = self.backend.book
            if id_ in self._cache:
                self._cache.move_to_end(id_)
                return self._cache[id_]
            pix = doc[page].get_pixmap(matrix=pymupdf.Matrix(scale, scale))
            img = QImage(pix.samples, pix.width, pix.height, pix.stride, QImage.Format.Format_RGB888).copy()
            self._cache[id_] = img
            while len(self._cache) > self.CACHE_SIZE:
                self._cache.popitem(last=False)
        return img


class Backend(QObject):
    """State of the reader, exposed to QML as ``backend``.

    Translation and import run in a thread pool; their results reach the GUI thread through
    signals.

    Parameters
    ----------
    config_path : str or os.PathLike
        The YAML configuration; its ``plugins`` folder holds the translator plugins.

    Attributes
    ----------
    doc : pymupdf.Document or None
        The open PDF.
    path : str or None
        Its path.
    book : int
        Incremented each time a book is opened (``doc`` also changes after each save).
    cfg : Config
        The configuration in use.
    problems : list of str
        Configuration and plugin problems found by the last :meth:`_apply`.
    """

    docChanged = Signal()
    pathChanged = Signal()         # also after "save as": same document, another file
    marksChanged = Signal()
    translated = Signal(str, str)  # word, translation
    message = Signal(str)
    pageModified = Signal(int)     # highlights of that page changed: re-render it
    busyChanged = Signal()
    configChanged = Signal()
    searchChanged = Signal()
    _searched = Signal(int, object, str)  # search number, hits, error
    _imported = Signal()
    _converted = Signal(str, str)  # pdf path, error
    _lemmaFound = Signal(int, str, str)  # book, mark id, dictionary form (from the lemmas helper)
    metadataConflict = Signal(int, int)  # marks next to the PDF, marks inside it: answer with chooseMetadata

    def __init__(self, config_path: str | os.PathLike[str] = config.PATH) -> None:
        super().__init__()
        self.doc: pymupdf.Document | None = None
        self.path: str | None = None
        self.book = 0  # counts the books opened: the page cache belongs to one
        self._pending_open: tuple[str, pymupdf.Document, dict, dict] | None = None
        self._marks: dict[str, Mark] = {}
        self._undo: list[dict[str, Mark]] = []  # earlier states of the marks, latest last
        self._redo: list[dict[str, Mark]] = []
        # a mark is saved several times as its answers arrive: rewrite the dictionary once, after the last
        self._dictionary_timer = QTimer(self, singleShot=True, interval=3000)
        self._dictionary_timer.timeout.connect(self.updateDictionary)
        self._cache: dict[CacheKey, str] = {}
        self._pending: set[CacheKey] = set()
        self._words: dict[int, list[Word]] = {}
        self.pool = ThreadPoolExecutor(4)
        self._busy = ""
        self._import_result: list[Mark] = []
        self._search = 0  # number of the latest search: the answers to earlier ones are dropped
        self._hits: list[dict[str, object]] = []
        self._search_error = ""
        self._searched.connect(self._set_hits)
        self.docChanged.connect(lambda: self.search("", False))
        self.docChanged.connect(self.pathChanged)
        self.translated.connect(self._fill_marks)
        self._imported.connect(self._add_imported)
        self._converted.connect(self._open_converted)
        self._lemmaFound.connect(self._set_found_lemma)
        self.config_path, self._config_error = config_path, ""
        self.plugin_dir = Path(config_path).parent / "plugins"
        try:
            cfg = config.load(config_path)
        except ValueError as e:  # broken YAML: run on defaults, never overwrite the user's file
            self._config_error = str(e)
            cfg = dict(config.DEFAULTS)
        self._apply(cfg)

    # ---- configuration --------------------------------------------------
    def _apply(self, cfg: Config) -> None:
        """Use a configuration: plugins, languages, translators and highlight style.

        Problems are emitted as messages and kept in :attr:`problems`.

        Parameters
        ----------
        cfg : Config
            The configuration.
        """
        self.problems = load_plugins(self.plugin_dir, cfg.get("commands")) + config.problems(cfg)
        unknown = [e for e in cfg["translators"] if e not in ENGINES]
        if unknown:
            self.problems.append(f"unknown translator(s) {unknown}; available: {', '.join(ENGINES)}")
        for p in self.problems:
            self.message.emit(p)
        self._cache.clear()  # a translator name may now mean something else
        self.cfg = cfg
        self.source, self.target = cfg["source"] or "auto", cfg["target"] or "en"
        self.engines = [e for e in cfg["translators"] if e in ENGINES] or ["opus-mt"]
        self.color, self.opacity = cfg["highlight_color"], float(cfg["highlight_opacity"])
        OPUS.template = cfg["opus_model"] or DEFAULT_OPUS_MODEL
        if hasattr(ENGINES[self.engines[0]], "load"):
            self.pool.submit(self._preload)  # load the model now, not on the first word
        lemmas.warm_up(self.source)  # same for the dictionary forms (~4 s, in the helper program)

    def _preload(self) -> None:
        """Load the first translator's model, in a worker thread."""
        name = self.engines[0]
        try:
            ENGINES[name].load(self.source, self.target)  # type: ignore[attr-defined]
        except Exception as e:  # noqa: BLE001
            self.message.emit(f"{name}: {e}")

    @Property(list, notify=configChanged)
    def translatorNames(self) -> list[str]:
        """Every translator name available, built-in or plugin."""
        return list(ENGINES)

    @Property("QVariantMap", notify=configChanged)
    def config(self) -> Config:
        """The configuration in use."""
        return self.cfg

    @Property(str, constant=True)
    def configError(self) -> str:
        """Why the configuration file could not be read; empty when it was."""
        return self._config_error

    @Slot("QVariantMap")
    def saveConfig(self, changes: Config) -> None:
        """Change some settings and save the configuration.

        The file is not written when it could not be read, so a broken file is never overwritten.

        Parameters
        ----------
        changes : Config
            The settings to change; the others keep their value.
        """
        cfg = {**self.cfg, **changes}
        if not self._config_error:
            try:
                config.save(cfg, self.config_path)
            except OSError as e:
                self.message.emit(f"Could not save the configuration: {e}")
        mode_changed = cfg["save_mode"] != self.cfg["save_mode"]  # before _apply, which sets self.cfg
        relevant = ("source", "target", "translators", "opus_model", "highlight_color", "highlight_opacity")
        if any(cfg[k] != self.cfg[k] for k in relevant):
            self._apply(cfg)
        self.cfg = cfg
        if mode_changed and self.doc:
            self._save_metadata()  # the open book gets its vocabulary in the new place at once
        self.configChanged.emit()

    @Property("QVariantMap", constant=True)
    def gestures(self) -> dict[str, list[str]]:
        """The actions allowed for each gesture."""
        return {g: list(a) for g, a in config.GESTURES.items()}

    @Property("QVariantMap", constant=True)
    def defaultTemplates(self) -> dict[str, str]:
        """The default template of each export format."""
        return {name: f.template for name, f in export.FORMATS.items()}

    @Property(list, constant=True)
    def exportFormats(self) -> list[str]:
        """The names of the export formats."""
        return list(export.FORMATS)

    @Property(str, constant=True)
    def defaultOpusModel(self) -> str:
        """The default opus-mt model name."""
        return DEFAULT_OPUS_MODEL

    @Property(list, constant=True)
    def sourceLanguages(self) -> list[dict[str, object]]:
        """The languages something can translate from, see :func:`finnreader.languages.sources`."""
        return languages.sources()

    @Slot(str, result=list)
    def targetLanguages(self, source: str) -> list[dict[str, object]]:
        """List the languages something can translate a language into.

        Parameters
        ----------
        source : str
            Language code.

        Returns
        -------
        list of dict
            See :func:`finnreader.languages.targets`.
        """
        return languages.targets(source, ENGINES)

    @Slot(str, str, result="QVariantMap")
    def pairInfo(self, source: str, target: str) -> dict[str, object]:
        """Describe the tools of a language pair and the choice to show for it.

        The choice saved for the pair wins; the pair in use falls back on the current settings;
        any other pair gets a suggestion.

        Parameters
        ----------
        source, target : str
            Language codes.

        Returns
        -------
        dict
            See :func:`finnreader.languages.pair`.
        """
        remembered = self.cfg["pairs"].get(f"{source}-{target}")
        if not remembered and (source, target) == (self.cfg["source"], self.cfg["target"]):
            model = (self.cfg["opus_model"] or DEFAULT_OPUS_MODEL).replace("{SRC}", source).replace("{TGT}", target)
            remembered = {"translators": self.cfg["translators"], "opus_model": model}
        return languages.pair(source, target, ENGINES, remembered)

    # ---- document -------------------------------------------------------
    @Slot(str)
    def open(self, url: str) -> None:
        """Open a PDF, or a subtitle file or video as a dialogue PDF.

        A subtitle file or video is converted in the background into a PDF next to it; an existing
        PDF of the same name is reused, since its highlights and metadata belong to it.

        Parameters
        ----------
        url : str
            A path or a ``file:`` URL.
        """
        path = QUrl(url).toLocalFile() if url.startswith("file:") else url
        if Path(path).suffix.lower() != ".pdf":
            pdf = Path(path).with_suffix(".pdf")
            if pdf.exists():
                path = str(pdf)
            elif not self._busy:
                self._set_busy("Making a PDF from the subtitles…")
                self.pool.submit(self._convert, path, str(pdf))
                return
        self.flushDictionary()  # first: reopening the same file must see it as rewritten
        try:
            doc = pymupdf.open(path)
            adjacent, embedded = d.load_metadata(path), d.load_embedded(doc)
        except Exception as e:  # noqa: BLE001 - show any open/parse error to the user
            self.message.emit(f"Cannot open {path}: {e}")
            return
        if adjacent and embedded and not d.same_marks(adjacent, embedded):
            self._pending_open = (path, doc, adjacent, embedded)  # wait for chooseMetadata()
            self.metadataConflict.emit(len(adjacent.get("marks", [])), len(embedded.get("marks", [])))
            return
        self._finish_open(path, doc, adjacent or embedded, sync=False)

    @Slot(str)
    def chooseMetadata(self, which: str) -> None:
        """Open the PDF waiting for a choice between its two differing vocabularies.

        The other copy is then overwritten, so the question is not asked again.

        Parameters
        ----------
        which : str
            ``"adjacent"`` for the JSON file next to the PDF, ``"embedded"`` for the copy inside it,
            anything else to cancel opening.
        """
        if not self._pending_open:
            return
        path, doc, adjacent, embedded = self._pending_open
        self._pending_open = None
        if which in ("adjacent", "embedded"):
            self._finish_open(path, doc, adjacent if which == "adjacent" else embedded, sync=True)

    def _finish_open(self, path: str, doc: pymupdf.Document, meta: dict[str, object], sync: bool) -> None:
        """Make an opened PDF the current document, with its marks.

        Parameters
        ----------
        path : str
            The PDF.
        doc : pymupdf.Document
            The PDF, open.
        meta : dict
            The metadata to use.
        sync : bool
            Save the metadata at once (after a choice between two differing copies).
        """
        try:  # the current book stays open until the new one is ready
            marks, migrated = d.open_marks(doc, meta, self.color, self.opacity, source=self.source, target=self.target)
        except Exception as e:  # noqa: BLE001 - e.g. metadata of another PDF
            self.message.emit(f"Cannot read the vocabulary of {path}: {e}")
            doc.close()
            return
        if path != self.path:
            self.flushDictionary()  # of the book being left
        self._dictionary_timer.stop()
        with DOC_LOCK:
            if self.doc:
                self.doc.close()
            self.doc = doc
            self.book += 1
        self.path, self._words, self._marks = path, {}, marks
        self._undo, self._redo = [], []
        if self.cfg["last_file"] != path:  # reopened at the next start, however it was opened
            self.saveConfig({"last_file": path})
        if migrated:
            with DOC_LOCK:
                self._save_pdf()
            self.message.emit(f"Restored {migrated} highlight(s) in the PDF")
        for m in marks.values():
            if "lemma" not in m:  # marked by an older version
                self._find_lemma(m)
        if migrated or sync:
            self._save_metadata()
        self.docChanged.emit()
        self.marksChanged.emit()

    @Property(int, notify=docChanged)
    def pageCount(self) -> int:
        """Number of pages, without the dictionary made for other viewers; 0 without a document."""
        return d.book_pages(self.doc) if self.doc else 0

    @Property(list, notify=docChanged)
    def pageSizes(self) -> list[list[float]]:
        """Width and height of each page, in PDF points."""
        return [[p.rect.width, p.rect.height] for p in self.doc.pages(0, self.pageCount)] if self.doc else []

    @Property(QUrl, notify=pathChanged)
    def fileUrl(self) -> QUrl:
        """The PDF's location; empty without a document."""
        return QUrl.fromLocalFile(self.path) if self.path else QUrl()

    @Property(str, notify=pathChanged)
    def title(self) -> str:
        """The PDF's title metadata, else its file name; empty without a document."""
        return (self.doc.metadata.get("title") or Path(self.path).stem) if self.doc and self.path else ""

    @Slot(int, result=list)
    def pageWords(self, page: int) -> list[Word]:
        """Return the words of a page, computed once per document.

        Parameters
        ----------
        page : int
            0-based page number.

        Returns
        -------
        list of Word
            See :func:`finnreader.document.page_words`.
        """
        if page not in self._words:
            assert self.doc
            with DOC_LOCK:
                self._words[page] = d.page_words(self.doc[page])
        return self._words[page]

    @Slot(int, float, float, float, float, result="QVariantMap")
    def area(self, page: int, x0: float, y0: float, x1: float, y1: float) -> dict[str, object]:
        """Describe the text in an area of a page, to translate it as a whole.

        Parameters
        ----------
        page : int
            0-based page number.
        x0, y0, x1, y1 : float
            Two opposite corners of the area, in PDF points.

        Returns
        -------
        dict
            Shaped like a word (``key``, ``lookup``, ``x0 y0 x1 y1`` = the box around the words
            found, ``page``) so QML shows it like one; empty when the area holds no word.
        """
        text, inside = d.area_text(self.pageWords(page), x0, y0, x1, y1)
        if not inside:
            return {}
        return dict(key=f"area:{page}:{inside[0]['key']}:{inside[-1]['key']}", lookup=text, text=text, page=page,
                    x0=min(w["x0"] for w in inside), y0=min(w["y0"] for w in inside),
                    x1=max(w["x1"] for w in inside), y1=max(w["y1"] for w in inside))

    # ---- search ---------------------------------------------------------
    SEARCH_LIMIT = 1000  # hits kept: a pattern like "." matches everything

    @Slot(str, bool)
    def search(self, text: str, regex: bool) -> None:
        """Search the book in the background; the result is in :attr:`searchHits` and :attr:`searchError`.

        Parameters
        ----------
        text : str
            What to look for; empty to clear the search.
        regex : bool
            Whether it is a regular expression.
        """
        self._search += 1
        hits: list[dict[str, object]] = []
        try:
            pattern = d.search_pattern(text, regex)
        except re.error as e:
            self._set_hits(self._search, hits, f"Not a valid expression: {e}")
            return
        if not text.strip() or not self.doc:
            self._set_hits(self._search, hits, "")
            return
        self.pool.submit(self._search_worker, self._search, self.book, pattern, self._words)

    def _search_worker(self, number: int, book: int, pattern: re.Pattern[str], cache: dict[int, list[Word]]) -> None:
        """Search all pages, in a worker thread; stops when another search or book replaces this one.

        Parameters
        ----------
        number, book : int
            :attr:`_search` and :attr:`book` when it was asked.
        pattern : re.Pattern
            What to look for.
        cache : dict
            The book's words, by page.
        """
        # shortcut: Python cannot interrupt a regular expression that explodes, e.g. (a+)+$, and the window waits
        # for it; search in a helper process if that ever happens
        hits: list[dict[str, object]] = []
        page, error = 0, ""
        try:
            while len(hits) < self.SEARCH_LIMIT:
                with DOC_LOCK:
                    if number != self._search or book != self.book:
                        return
                    if page >= self.pageCount:
                        break
                    if page not in cache:
                        cache[page] = d.page_words(self.doc[page])
                hits += [{"n": n, "page": page, "rects": rects} for n, rects in enumerate(
                         itertools.islice(d.find_text(cache[page], pattern), self.SEARCH_LIMIT - len(hits)), len(hits))]
                page += 1
        except Exception as e:  # noqa: BLE001
            error = f"Search failed: {e}"
        self._searched.emit(number, hits, error)

    @Slot(int, object, str)
    def _set_hits(self, number: int, hits: list[dict[str, object]], error: str) -> None:
        """Publish the result of a search, unless a later one was started."""
        if number == self._search:
            self._hits, self._search_error = hits, error
            self.searchChanged.emit()

    @Property(list, notify=searchChanged)
    def searchHits(self) -> list[dict[str, object]]:
        """Where the search text is, in reading order: ``n``, ``page`` and ``rects``; at most :attr:`SEARCH_LIMIT`."""
        return self._hits

    @Property(int, constant=True)
    def searchLimit(self) -> int:
        """How many hits a search stops at."""
        return self.SEARCH_LIMIT

    @Property(str, notify=searchChanged)
    def searchError(self) -> str:
        """Why the search could not be done; empty when it was."""
        return self._search_error

    def _save_pdf(self) -> bool:
        """Save the highlights into the PDF; the caller holds :data:`DOC_LOCK`. A failure is a message and False."""
        assert self.doc and self.path
        try:
            self.doc = d.save_pdf(self.doc, self.path)
        except Exception as e:  # noqa: BLE001
            self.message.emit(f"Could not save highlights into the PDF: {e}")
            return False
        return True

    # ---- save / save as -------------------------------------------------
    @Slot()
    def save(self) -> None:
        """Save everything now. Changes are saved as they are made: this retries what failed, and reassures."""
        if self.doc and self._save_all():
            self.message.emit(f"Saved {self.path}")

    def _save_all(self, add_dictionary: bool = False) -> bool:
        """Save the highlights, the vocabulary and the dictionary; tell whether all of it worked."""
        assert self.doc
        with DOC_LOCK:
            highlights = not self.doc.is_dirty or self._save_pdf()
        vocabulary = self._save_metadata()
        return self.updateDictionary(add_dictionary) and highlights and vocabulary

    @Slot(QUrl)
    def saveAs(self, url: QUrl) -> None:
        """Save the book under another name and continue in that copy; the original keeps its last save.

        With sharing on, the copy gets a dictionary for other PDF viewers, kept up to date from then on.

        Parameters
        ----------
        url : QUrl
            The PDF to write; the file dialog has asked before replacing one.
        """
        out = Path(url.toLocalFile())
        if not self.doc or not self.path or not out.name:
            return
        if out.suffix.lower() != ".pdf":
            out = out.with_name(out.name + ".pdf")
            if out.exists():  # not the name the dialog asked about
                self.message.emit(f"{out} already exists: choose another name")
                return
        if out.exists() and out.samefile(self.path):
            self._saved_as()
            return
        if d.metadata_path(out).exists() and not out.exists():  # the vocabulary would overwrite it
            self.message.emit(f"{d.metadata_path(out)} already exists: choose another name")
            return
        self.flushDictionary()
        tmp = out.with_name(out.name + ".tmp")
        try:
            with DOC_LOCK:
                if self.doc.is_dirty:  # the original could not be saved, e.g. it is read-only
                    self.doc.save(tmp, encryption=pymupdf.PDF_ENCRYPT_KEEP)  # garbage=0: the marks' ids stay right
                else:
                    shutil.copyfile(self.path, tmp)
                os.replace(tmp, out)
                doc = pymupdf.open(out)
                self.doc.close()
                self.doc, self.path = doc, str(out)
        except Exception as e:  # noqa: BLE001 - disk full, no permission, …
            tmp.unlink(missing_ok=True)
            self.message.emit(f"Could not save as {out}: {e}")
            return
        self.saveConfig({"last_file": self.path})
        self.pathChanged.emit()
        self._saved_as()

    def _saved_as(self) -> None:
        """Finish :meth:`saveAs`: save everything, with a dictionary if sharing is on."""
        if self._save_all(add_dictionary=self.cfg["save_mode"] == "embedded"):
            self.message.emit(f"Saved {self.path}")

    # ---- translation ----------------------------------------------------
    def _key(self, word: str) -> CacheKey:
        """Return the cache key of a word with the current settings.

        Parameters
        ----------
        word : str
            Word to translate.

        Returns
        -------
        CacheKey
            The key.
        """
        return (tuple(self.engines), OPUS.template, self.source, self.target, word)

    @Slot(str)
    def translate(self, word: str) -> None:
        """Translate a word; the result arrives through :attr:`translated`.

        A translation fixed by the user on a mark of the same word wins over the translators. With the
        translator off (``translate: false``), only those translations are emitted.

        Parameters
        ----------
        word : str
            Word to translate.
        """
        if not word or not (self.cfg["translate"] or self._mine(word)):
            return  # translator off: only the translations of marks are shown
        key = self._key(word)
        if self._mine(word) or key in self._cache:
            self.translated.emit(word, self.cached(word))
        elif key not in self._pending:
            self._pending.add(key)
            self.pool.submit(self._translate_worker, key)

    def _translate_sync(self, key: CacheKey) -> str:
        """Translate now, in the calling thread.

        Parameters
        ----------
        key : CacheKey
            What to translate, and with which settings.

        Returns
        -------
        str
            The translation, or ``"⚠ <error>"`` (errors are never cached), also when the translator
            is off.
        """
        if not self.cfg["translate"]:
            return "⚠ translator off"
        if key not in self._cache:
            engines, _, source, target, word = key
            try:
                self._cache[key] = translate(engines, source, target, word)
            except RuntimeError as e:
                return f"⚠ {e}"
        return self._cache[key]

    def _translate_worker(self, key: CacheKey) -> None:
        """Translate in a worker thread and emit the result.

        Parameters
        ----------
        key : CacheKey
            What to translate, and with which settings.
        """
        tr = self._translate_sync(key)
        self._pending.discard(key)
        self.translated.emit(key[-1], tr)  # queued to the GUI thread

    @Slot(str, result=str)
    def cached(self, word: str) -> str:
        """Return the translation of a word if it is known, without translating.

        Parameters
        ----------
        word : str
            The word.

        Returns
        -------
        str
            The user's translation from a mark, else the cached one (none with the translator off),
            else an empty string.
        """
        return self._mine(word) or (self._cache.get(self._key(word), "") if self.cfg["translate"] else "")

    def _mine(self, word: str) -> str:
        """Return the translation of a marked occurrence of a word; the last one edited wins.

        Parameters
        ----------
        word : str
            The word.

        Returns
        -------
        str
            The translation, or an empty string when no mark of that word has one.
        """
        return next((m["translation"] for m in reversed(self._marks.values())
                     if m["lookup"] == word and m["translation"] and not m["translation"].startswith("⚠")), "")

    # ---- marks ----------------------------------------------------------
    @Property(list, notify=marksChanged)
    def marks(self) -> list[Mark]:
        """The marks, in reading order."""
        return sorted(self._marks.values(), key=lambda m: d._key_tuple(m["keys"][0]))

    @Slot("QVariantMap")
    def toggleMark(self, w: Word) -> None:
        """Mark a word (with its other half if hyphenated), or unmark it if it is marked.

        The highlight is saved into the PDF and the metadata next to it.

        Parameters
        ----------
        w : Word
            The word.
        """
        hit = next((m for m in self._marks.values() if w["key"] in m["keys"]), None)
        if hit:
            self.removeMark(hit["id"])
            return
        assert self.doc
        page = int(w["key"].split(":")[0])
        words = d.with_hyphen_partner(self.pageWords(page), w)
        self._step()
        with DOC_LOCK:
            m = d.add_mark(self.doc, page, words, self.color, self.opacity, source=self.source, target=self.target)
            self._save_pdf()
        self._marks[m["id"]] = m
        self._find_lemma(m)
        m["translation"] = self.cached(m["lookup"])
        if not m["translation"]:
            self.translate(m["lookup"])
        self.pageModified.emit(page)
        self._changed()

    @Slot(str, str)
    def setTranslation(self, mid: str, tr: str) -> None:
        """Set a mark's translation by hand.

        Parameters
        ----------
        mid : str
            The mark's id.
        tr : str
            The new translation.
        """
        if mid in self._marks and self._marks[mid]["translation"] != tr:
            self._step()
            self._marks[mid] = self._marks.pop(mid)  # move to the end: the latest fix is the one reused
            self._marks[mid]["translation"] = tr
            self._changed()

    def _find_lemma(self, m: Mark) -> None:
        """Ask the helper process for a mark's dictionary form; it arrives through :meth:`_set_found_lemma`.

        Parameters
        ----------
        m : Mark
            The mark; it has no ``lemma`` until the answer comes.
        """
        book, mid = self.book, m["id"]

        def found(future: Future[str]) -> None:  # runs in the helper's thread: the signal reaches the GUI thread
            self._lemmaFound.emit(book, mid, "" if future.cancelled() or future.exception() else future.result())
        lemmas.submit(m["lookup"], m.get("source") or self.source).add_done_callback(found)

    @Slot(int, str, str)
    def _set_found_lemma(self, book: int, mid: str, lemma: str) -> None:
        """Store a dictionary form found in the background, unless the reader already typed one.

        Parameters
        ----------
        book : int
            :attr:`book` when it was asked: an answer for a book closed since is dropped (mark ids are only
            unique within a book).
        mid : str
            The mark's id.
        lemma : str
            Its dictionary form.
        """
        if book == self.book and mid in self._marks and "lemma" not in self._marks[mid]:
            self._marks[mid]["lemma"] = lemma
            self._changed()

    @Slot(str, str)
    def setLemma(self, mid: str, lemma: str) -> None:
        """Set a mark's dictionary form by hand.

        Parameters
        ----------
        mid : str
            The mark's id.
        lemma : str
            The new dictionary form.
        """
        if mid in self._marks and self._marks[mid].get("lemma") != lemma:
            self._step()
            self._marks[mid]["lemma"] = lemma
            self._changed()

    @Slot(str)
    def removeMark(self, mid: str) -> None:
        """Remove a mark and its highlight from the PDF.

        Parameters
        ----------
        mid : str
            The mark's id; nothing happens if it does not exist.
        """
        if mid not in self._marks or not self.doc:
            return
        self._step()
        m = self._marks.pop(mid)
        with DOC_LOCK:
            d.remove_highlight(self.doc[m["page"]], m["xref"])
            self._save_pdf()
        self.pageModified.emit(m["page"])
        self._changed()

    @Slot(str, str)
    def _fill_marks(self, word: str, tr: str) -> None:
        """Give a new translation to the marks of that word that have none.

        Parameters
        ----------
        word : str
            The word translated.
        tr : str
            Its translation; an error (``"⚠ …"``) is not stored.
        """
        hits = [m for m in self._marks.values() if m["lookup"] == word and not m["translation"]]
        if hits and not tr.startswith("⚠"):
            for m in hits:
                m["translation"] = tr
            self._changed()

    # ---- undo / redo ----------------------------------------------------
    UNDO_LIMIT = 200

    def _step(self) -> None:
        """Remember the marks before a change made by the reader, so it can be undone."""
        self._undo = [*self._undo[-self.UNDO_LIMIT + 1:], copy.deepcopy(self._marks)]
        self._redo = []

    @Property(bool, notify=marksChanged)
    def canUndo(self) -> bool:
        """Whether there is a change to undo."""
        return bool(self._undo)

    @Property(bool, notify=marksChanged)
    def canRedo(self) -> bool:
        """Whether there is an undone change to redo."""
        return bool(self._redo)

    @Slot()
    def undo(self) -> None:
        """Undo the last change to the marks: marking, unmarking, or fixing a translation or dictionary form."""
        if self._undo and self.doc:
            self._redo.append(copy.deepcopy(self._marks))
            self._restore(self._undo.pop())

    @Slot()
    def redo(self) -> None:
        """Redo the last undone change."""
        if self._redo and self.doc:
            self._undo.append(copy.deepcopy(self._marks))
            self._restore(self._redo.pop())

    def _restore(self, target: dict[str, Mark]) -> None:
        """Make the marks and the PDF's highlights those of an earlier state.

        A mark whose highlight is still in the PDF keeps it; the others get a new highlight, hence a new
        id, and the highlights of marks not in `target` are deleted.

        Parameters
        ----------
        target : dict of str to Mark
            The state to restore; its marks are modified (new ids).
        """
        assert self.doc
        cur = self._marks
        # same id is not enough: a deleted highlight's xref can be reused by a new one elsewhere
        kept = {mid for mid, m in target.items()
                if mid in cur and (cur[mid]["page"], cur[mid]["rects"]) == (m["page"], m["rects"])}
        pages: set[int] = set()
        marks: dict[str, Mark] = {}
        with DOC_LOCK:
            for mid, m in cur.items():
                if mid not in kept:
                    d.remove_highlight(self.doc[m["page"]], m["xref"])
                    pages.add(m["page"])
            for mid, m in target.items():
                if mid not in kept:
                    m["xref"] = d.add_highlight(self.doc[m["page"]], m["rects"], m["color"], self.opacity)
                    m["id"] = mid = str(m["xref"])
                    pages.add(m["page"])
                marks[mid] = m
            if pages:
                self._save_pdf()
        self._marks = marks
        for m in marks.values():  # answers that came after the state was saved, or were dropped with a new id
            if "lemma" not in m:
                self._find_lemma(m)
            if not m["translation"]:
                m["translation"] = self.cached(m["lookup"])
        for page in pages:
            self.pageModified.emit(page)
        self._changed()

    def _save_metadata(self) -> bool:
        """Save the metadata as the save mode says; a failure is reported as a message, and False.

        ``save_mode: embedded`` (sharing) saves it inside the PDF, ``adjacent`` (default) next to it;
        an existing copy in the other place is kept up to date.
        """
        assert self.doc and self.path
        saved = True
        try:
            with DOC_LOCK:
                self.doc = d.write_metadata(self.doc, self.path, self._marks, self.cfg["save_mode"] == "embedded",
                                            source=self.source, target=self.target, engines=self.engines)
        except Exception as e:  # noqa: BLE001 - disk full, read-only file, …
            self.message.emit(f"Could not save the vocabulary: {e}")
            saved = False
        if self.pageCount < len(self.doc):
            self._dictionary_timer.start()
        return saved

    def flushDictionary(self) -> None:
        """Rewrite the dictionary now if that is due: the book is being closed."""
        if self._dictionary_timer.isActive():
            self.updateDictionary()

    @Slot()
    def updateDictionary(self, create: bool = False) -> bool:
        """Rewrite the dictionary at the end of the PDF, if it has one or `create`; False on failure."""
        self._dictionary_timer.stop()
        if not self.doc or not self.path:
            return True
        try:
            with DOC_LOCK:
                self.doc = dictionary.refresh(self.doc, self.path, self._marks, create)
        except Exception as e:  # noqa: BLE001 - disk full, read-only file, …
            if self.doc.is_closed:
                self.doc = pymupdf.open(self.path)
            self.message.emit(f"Could not update the dictionary: {e}")
            return False
        return True

    def _changed(self) -> None:
        """Save the metadata and tell QML that the marks changed."""
        self._save_metadata()
        self.marksChanged.emit()

    def _convert(self, src: str, pdf: str) -> None:
        """Make the dialogue PDF of a subtitle file or video, in a worker thread.

        Parameters
        ----------
        src : str
            Subtitle file or video.
        pdf : str
            The PDF to write.
        """
        try:
            subtitles.make_pdf(src, pdf)
            self._converted.emit(pdf, "")
        except Exception as e:  # noqa: BLE001
            self._converted.emit(pdf, str(e))

    @Slot(str, str)
    def _open_converted(self, pdf: str, error: str) -> None:
        """Open the PDF made by :meth:`_convert`, or report why it failed.

        Parameters
        ----------
        pdf : str
            The PDF.
        error : str
            Empty on success.
        """
        self._set_busy("")
        if error:
            self.message.emit(f"Cannot read subtitles: {error}")
        else:
            self.open(pdf)

    # ---- import of existing highlights ------------------------------------
    @Property(str, notify=busyChanged)
    def busy(self) -> str:
        """What a background task is doing; empty when idle."""
        return self._busy

    def _set_busy(self, text: str) -> None:
        """Set :attr:`busy`.

        Parameters
        ----------
        text : str
            The task's progress, or an empty string when it is over.
        """
        self._busy = text
        self.busyChanged.emit()

    @Slot()
    def importHighlights(self) -> None:
        """Turn the highlights of the configured colour into translated marks, in the background."""
        if self.doc and not self._busy:
            self._set_busy("Importing highlights…")
            self.pool.submit(self._import_worker)

    def _import_worker(self) -> None:
        """Find and translate the new highlights, in a worker thread."""
        found: list[Mark] = []
        assert self.doc
        try:
            with DOC_LOCK:  # only the scan holds the lock: pages keep rendering while we translate
                found = d.find_new_highlights(self.doc, dict(self._marks), self.color,
                                              source=self.source, target=self.target)
            for i, m in enumerate(found, 1):
                self._set_busy(f"Translating imported highlights {i}/{len(found)}…")
                tr = self._translate_sync(self._key(m["lookup"]))
                m["translation"] = "" if tr.startswith("⚠") else tr
                m["lemma"] = lemmas.submit(m["lookup"], self.source).result()  # a worker thread: it may wait
        except Exception as e:  # noqa: BLE001
            self.message.emit(f"Import failed: {e}")
        self._import_result = found
        self._imported.emit()  # finish in the GUI thread

    @Slot()
    def _add_imported(self) -> None:
        """Add the marks found by :meth:`_import_worker`, in the GUI thread."""
        found, self._import_result = self._import_result, []
        for m in found:
            self._marks[m["id"]] = m
        if found:  # undoing past an import would delete highlights made in another app
            self._undo, self._redo = [], []
        self._set_busy("")
        self.message.emit(f"Imported {len(found)} highlight(s) of colour {self.color}" if found
                          else f"No new highlights of colour {self.color} found")
        if found:
            self._changed()

    # ---- export ---------------------------------------------------------
    @Slot()
    def exportDocument(self) -> None:
        """Write the export next to the PDF, in the configured format and template."""
        if not self.path:
            return
        fmt = self.cfg["export_format"] if self.cfg["export_format"] in export.FORMATS else "org"
        info = dict(source=self.source, target=self.target, engines=self.engines, keep_case=self.cfg["tsv_keep_case"])
        if fmt == "pdf-dictionary":
            if self.doc and self.pageCount < len(self.doc):
                self._save_metadata()  # already has a dictionary: it is its own export
                self.updateDictionary()
                self.message.emit(f"Dictionary updated in {self.path}")
                return
            try:
                with DOC_LOCK:  # it writes a PDF: not while a save writes one
                    out = export.write(self.path, self._marks, fmt, **info)
                self.message.emit(f"Exported to {out}")
            except Exception as e:  # noqa: BLE001
                self.message.emit(f"Export failed: {e}")
        elif not self._busy:  # the others only read the PDF, and the TSV translates sentences: in the background
            self._set_busy(f"Exporting to {fmt}…")
            self.pool.submit(self._export_worker, self.path, copy.deepcopy(self._marks), fmt,
                             self.cfg["templates"].get(fmt), info)

    def _export_worker(self, path: str, marks: dict[str, Mark], fmt: str, template: str | None,
                       info: dict[str, object]) -> None:
        """Write an export in a worker thread, see :meth:`exportDocument`.

        Parameters
        ----------
        path : str
            The PDF.
        marks : dict of str to Mark
            A copy of its marks.
        fmt : str
            A name in :data:`finnreader.export.FORMATS`.
        template : str or None
            For text formats.
        info : dict
            ``source``, ``target`` and ``engines``.
        """
        try:
            self.message.emit(f"Exported to {export.write(path, marks, fmt, template, **info)}")
        except Exception as e:  # noqa: BLE001
            self.message.emit(f"Export failed: {e}")
        self._set_busy("")


def load_ui(backend: Backend) -> QQmlApplicationEngine:
    """Load the QML interface.

    Parameters
    ----------
    backend : Backend
        Exposed to QML as ``backend``.

    Returns
    -------
    QQmlApplicationEngine
        The engine; it has no root object if the QML failed to load.
    """
    QQuickStyle.setStyle("Material")
    engine = QQmlApplicationEngine()
    engine.addImageProvider("page", PageProvider(backend))
    engine.rootContext().setContextProperty("backend", backend)
    engine.load(Path(__file__).with_name("qml") / "Main.qml")
    return engine


def main() -> None:
    """Open the reader (with the file given as argument), or run a batch command."""
    # an option (--config, --help) is for the commands too: the reader takes only a file
    if len(sys.argv) > 1 and (sys.argv[1] in ("import", "export", "subtitles") or sys.argv[1].startswith("-")):
        from . import cli
        sys.exit(cli.run(sys.argv[1:]))
    app = QGuiApplication(sys.argv)
    app.setOrganizationName("finnreader")
    app.setApplicationName("finnreader")
    app.setWindowIcon(QIcon(str(Path(__file__).with_name("qml") / "icons" / "app.png")))
    backend = Backend()
    engine = load_ui(backend)
    if not engine.rootObjects():
        sys.exit(1)
    if backend.configError:
        backend.message.emit(f"Config not loaded (using defaults, file left untouched): {backend.configError}")
    elif backend.problems:  # reported again: the window did not exist yet when they were found
        backend.message.emit("Config: " + "; ".join(backend.problems))
    if len(sys.argv) > 1:
        backend.open(str(Path(sys.argv[1]).resolve()))
    ret = app.exec()
    backend.flushDictionary()
    del engine  # tear QML down before the backend it binds to
    lemmas.shutdown()
    sys.exit(ret)


if __name__ == "__main__":
    main()
