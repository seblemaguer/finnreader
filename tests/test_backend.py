"""Backend: highlights embedded in the PDF, metadata, migration, import.
Run: QT_QPA_PLATFORM=offscreen uv run python tests/test_backend.py"""
import json
import subprocess
import sys
import tempfile
from concurrent.futures import Future
from pathlib import Path

import pymupdf
from PySide6.QtCore import QCoreApplication, QTimer

from finnreader import main as m
from finnreader import translators  # noqa: F401
from finnreader import cli, config, dictionary, export
from finnreader import document as d

ROOT = Path(__file__).resolve().parents[1]
app = QCoreApplication.instance() or QCoreApplication([])


def sample():
    pdf = Path(tempfile.mkdtemp()) / "kirja.pdf"
    subprocess.run([sys.executable, ROOT / "samples/make_sample.py", pdf], check=True)
    return pdf


m.ENGINES["fake"] = lambda s, t, w: w.upper()  # no model/network in tests
REAL_LEMMAS = m.lemmas.submit


def instant_lemma(text, lang):  # most tests: the dictionary form at once, without the helper program
    f = Future()
    f.set_result(d.dictionary_form(text, lang))
    return f


m.lemmas.submit, m.lemmas.warm_up = instant_lemma, lambda lang: None


def fake_config():
    path = Path(tempfile.mkdtemp()) / "config.yaml"
    config.save({**config.DEFAULTS, "translators": ["fake"]}, path)
    return path


def backend(pdf):
    b = m.Backend(config_path=fake_config())
    b.open(str(pdf))
    return b


def wait(cond, ms=5000):
    t = QTimer(); t.setSingleShot(True); t.start(ms)
    while not cond() and t.isActive():
        app.processEvents()
    assert cond()


def highlights(pdf):
    return [(p.number, a.xref) for p in pymupdf.open(pdf) for a in p.annots(types=[pymupdf.PDF_ANNOT_HIGHLIGHT])]


def test_mark_embeds_highlight():
    pdf = sample()
    b = backend(pdf)
    w = [w for w in b.pageWords(0) if w["text"] == "hiljai-"][0]
    b.toggleMark(w)
    wait(lambda: b.marks and b.marks[0]["translation"])
    mk = b.marks[0]
    assert mk["lookup"] == "hiljainen" and len(mk["keys"]) == 2 and mk["translation"] == "HILJAINEN"
    assert highlights(pdf) == [(0, mk["xref"])]                       # embedded in the PDF on disk
    meta = json.loads(pdf.with_suffix(".json").read_text())
    assert meta["version"] == 2 and meta["marks"][0]["xref"] == mk["xref"]
    assert backend(pdf).marks[0]["translation"] == "HILJAINEN"         # survives reopening
    b.toggleMark(w)                                                    # unmark removes it from the PDF
    assert highlights(pdf) == [] and b.marks == []


def test_every_mark_of_a_session_is_saved():
    pdf = sample()
    b = backend(pdf)
    for text in ("Talo", "vanha", "Matti"):
        b.toggleMark([w for w in b.pageWords(0) if w["text"] == text][0])
    assert sorted(x for _, x in highlights(pdf)) == sorted(m["xref"] for m in b.marks)  # none lost on disk
    b.removeMark(b.marks[0]["id"])
    assert len(highlights(pdf)) == 2 and len(backend(pdf).marks) == 2


def test_save_and_save_as():
    pdf = sample()
    b = backend(pdf)
    said = []
    b.message.connect(said.append)
    mark = lambda text: b.toggleMark([w for w in b.pageWords(0) if w["text"] == text][0])
    mark("Talo")
    wait(lambda: b.marks[0]["translation"])
    b.save()
    assert said[-1] == f"Saved {pdf}"
    copy = pdf.with_name("kopio.pdf")
    b.saveAs(m.QUrl.fromLocalFile(str(pdf.with_name("kopio"))))           # suffix added
    assert b.path == b.cfg["last_file"] == str(copy) and said[-1] == f"Saved {copy}"
    mark("vanha")                                                          # goes to the copy only
    assert len(highlights(pdf)) == 1 and len(highlights(copy)) == 2
    assert len(d.load_metadata(pdf)["marks"]) == 1 and len(d.load_metadata(copy)["marks"]) == 2
    assert d.load_metadata(copy)["pdf"] == "kopio.pdf" and len(backend(copy).marks) == 2
    b.undo()                                                               # undo continues across it
    assert len(highlights(copy)) == 1
    b.saveAs(m.QUrl.fromLocalFile(str(copy)))                              # same file: a plain save
    assert said[-1] == f"Saved {copy}"
    other = pdf.with_name("data.json")
    other.write_text("{}")
    b.saveAs(m.QUrl.fromLocalFile(str(other.with_suffix(".pdf"))))         # not ours to overwrite
    b.saveAs(m.QUrl.fromLocalFile(str(pdf.with_suffix(""))))               # kirja -> kirja.pdf exists
    b.saveAs(m.QUrl.fromLocalFile(str(pdf.parent / "missing" / "x.pdf")))
    assert b.path == str(copy) and other.read_text() == "{}" and "Could not save as" in said[-1]
    assert len(highlights(pdf)) == 1 and not list(pdf.parent.glob("*.tmp"))
    # highlights that could not be saved are kept: by saving again, or under another name
    real = d.save_pdf
    def fail(doc, path): raise OSError("read-only")
    d.save_pdf = fail
    mark("vanha")
    b.save()
    assert "Could not save highlights" in said[-1] and len(highlights(copy)) == 1
    d.save_pdf = real
    rescued = pdf.with_name("rescued.pdf")
    b.saveAs(m.QUrl.fromLocalFile(str(rescued)))
    assert {x for _, x in highlights(rescued)} == {k["xref"] for k in b.marks} and len(b.marks) == 2
    mark("Matti")
    assert {x for _, x in highlights(rescued)} == {k["xref"] for k in b.marks} and len(b.marks) == 3
    d.save_pdf = fail
    mark("Matti")
    d.save_pdf = real
    b.save()
    assert len(highlights(rescued)) == 2 and said[-1] == f"Saved {rescued}"
    # sharing: the copy gets a dictionary, even before the first mark, and only one; the original none
    plain = backend(sample())
    original = plain.path
    pages_ = plain.pageCount
    plain.saveConfig({"save_mode": "embedded"})
    plain.saveAs(m.QUrl.fromLocalFile(str(pdf.with_name("jaettu.pdf"))))
    assert len(pymupdf.open(original)) == pages_ == plain.pageCount and len(plain.doc) == pages_ + 1
    plain.toggleMark([w for w in plain.pageWords(0) if w["text"] == "Talo"][0])
    plain.save()
    for name in ("jaettu.pdf", "jaettu2.pdf"):                             # the same file, then another
        plain.saveAs(m.QUrl.fromLocalFile(str(pdf.with_name(name))))
        doc = pymupdf.open(pdf.with_name(name))
        assert len(doc) == pages_ + 1 and "talo" in doc[-1].get_text() and doc[0].get_links()
        assert len(d.load_embedded(doc)["marks"]) == 1 and plain.pageCount == pages_
    # a dictionary follows, and Save does not wait for the timer
    shared = export.write(rescued, b._marks, "pdf-dictionary")
    s = backend(shared)
    s.saveAs(m.QUrl.fromLocalFile(str(pdf.with_name("shared2.pdf"))))
    s.toggleMark([w for w in s.pageWords(0) if w["text"] == "Matti"][0])
    s.save()
    doc = pymupdf.open(s.path)
    assert "matti" in doc[-1].get_text().lower() and not s._dictionary_timer.isActive()


def test_search():
    b = backend(sample())
    def find(text, regex=False):
        done = []
        b.searchChanged.connect(lambda: done.append(1))
        b.search(text, regex)
        wait(lambda: done)
        return b.searchHits
    assert [h["page"] for h in find("matti")] == sorted(h["page"] for h in find("matti")) and find("MATTI")
    assert len(find(r"\bmat+i\b", True)) == len(find("matti")) and find("mat+i") == []
    assert find("(", True) == [] and "Not a valid" in b.searchError
    b.SEARCH_LIMIT = 5
    assert len(find(".", True)) == 5 and not b.searchError
    done = []
    b.searchChanged.connect(lambda: done.append(b.searchHits))
    b.search("talo", False); b.search("eivarmastiole", False)                # only the last one answers
    wait(lambda: done)
    b.pool.submit(lambda: None).result(); app.processEvents()
    assert done == [[]]
    find("matti")
    b.open(str(sample()))
    assert b.searchHits == []


def test_export_tsv():
    pdf = sample()
    b = backend(pdf)
    said = []
    b.message.connect(said.append)
    for text in ("Talo", "vanha", "ikkunat", "Matti"):
        b.toggleMark([w for w in b.pageWords(0) if w["text"] == text][0])
    wait(lambda: all(k["translation"] for k in b.marks))
    b.setTranslation(next(k["id"] for k in b.marks if k["lookup"] == "vanha"), "old")   # fixed by hand
    b.saveConfig({"export_format": "tsv"})
    b.exportDocument()                                                     # in the background
    wait(lambda: not b.busy and said and said[-1].startswith("Export"))
    rows = [line.split("\t") for line in pdf.with_suffix(".tsv").read_text(encoding="utf-8").splitlines()]
    assert rows[0] == list(export.TSV_HEADER) and len(rows) == 5
    assert rows[1] == ["talo", "talo", "text", "Talo oli vanha ja punainen.", "TALO OLI VANHA JA PUNAINEN."]  # lower case
    assert rows[2][:2] == ["vanha", "old"] and rows[2][3:] == rows[1][3:]   # a hand-fixed translation; same sentence
    assert rows[3][:2] == ["ikkuna", "ikkuna"]                             # the dictionary form, translated
    assert rows[4][3] == "Matti asui siellä yksin."
    shared = export.write(pdf, b._marks, "pdf-dictionary")              # a copy with a dictionary: never overwritten
    before = shared.read_bytes()
    out = export.write(shared, b._marks, "tsv", source="fi", target="en", engines=["fake"], keep_case=True)
    assert out == shared.with_suffix(".tsv") and shared.read_bytes() == before
    assert out.read_text(encoding="utf-8").splitlines()[1].split("\t")[:2] == ["talo", "TALO"]  # capitals kept
    copy = export.write(pdf, b._marks, "pdf-dictionary", keep_case=True)
    assert "keep_case" not in d.load_embedded(pymupdf.open(copy))           # not stored in the PDF


def test_lost_highlight_is_restored():
    pdf = sample()
    b = backend(pdf)
    for text in ("Talo", "vanha", "Matti"):
        b.toggleMark([w for w in b.pageWords(0) if w["text"] == text][0])
    b.setTranslation(b.marks[0]["id"], "house")
    lost = b.marks[0]["xref"]
    doc = pymupdf.open(pdf)                                            # what older versions did: highlight gone,
    d.remove_highlight(doc[0], lost); doc.saveIncr(); doc.close()     # the mark still in the JSON
    assert len(highlights(pdf)) == 2
    b = backend(pdf)
    assert len(highlights(pdf)) == 3 and sorted(x for _, x in highlights(pdf)) == sorted(m["xref"] for m in b.marks)
    assert [m["translation"] for m in b.marks if m["text"] == "Talo"] == ["house"]
    assert {m["id"] for m in json.loads(pdf.with_suffix(".json").read_text())["marks"]} == {m["id"] for m in b.marks}
    assert len(backend(pdf).marks) == 3 and len(highlights(pdf)) == 3   # nothing more to restore


def test_sharing_mode_embeds_the_vocabulary():
    pdf = sample()
    b = backend(pdf)
    b.saveConfig({"save_mode": "embedded"})
    b.toggleMark([w for w in b.pageWords(0) if w["text"] == "Talo"][0])
    wait(lambda: b.marks and b.marks[0]["translation"])
    assert not pdf.with_suffix(".json").exists()                      # sharing: nothing next to the PDF
    assert d.load_embedded(pymupdf.open(pdf))["marks"][0]["translation"] == "TALO"
    other = Path(tempfile.mkdtemp()) / "shared.pdf"                   # the PDF alone, e.g. sent to someone
    other.write_bytes(pdf.read_bytes())
    assert [m["translation"] for m in backend(other).marks] == ["TALO"]
    check = subprocess.run(["qpdf", "--check", str(pdf)], capture_output=True, text=True)
    assert check.returncode == 0, check.stdout + check.stderr       # a valid PDF for any viewer


def test_differing_vocabularies_ask():
    pdf = sample()
    b = backend(pdf)
    b.toggleMark([w for w in b.pageWords(0) if w["text"] == "Talo"][0])
    b.saveConfig({"save_mode": "embedded"})                           # both copies now, the same
    b.toggleMark([w for w in b.pageWords(0) if w["text"] == "vanha"][0])
    assert d.same_marks(d.load_metadata(pdf), d.load_embedded(pymupdf.open(pdf)))  # json kept up to date
    data = d.load_metadata(pdf)                                       # someone edits the copy next to it
    data["marks"][0]["translation"] = "home"
    pdf.with_suffix(".json").write_text(json.dumps(data))
    b = m.Backend(config_path=fake_config())
    asked = []
    b.metadataConflict.connect(lambda a, e: asked.append((a, e)))
    b.open(str(pdf))
    assert asked == [(2, 2)] and b.pageCount == 0                     # waiting for the choice
    b.chooseMetadata("adjacent")
    assert b.pageCount == 2
    assert [m["translation"] for m in b.marks if m["text"] == "Talo"] == ["home"]
    assert d.load_embedded(pymupdf.open(pdf))["marks"][0]["translation"] == "home"  # the other copy replaced
    b2 = m.Backend(config_path=fake_config())
    b2.metadataConflict.connect(lambda a, e: asked.append((a, e)))
    b2.open(str(pdf))
    assert len(asked) == 1 and len(b2.marks) == 2                     # not asked again
    data["marks"][0]["translation"] = "flat"                          # differ again, then cancel
    pdf.with_suffix(".json").write_text(json.dumps(data))
    b3 = m.Backend(config_path=fake_config())
    b3.open(str(pdf)); b3.chooseMetadata("")
    assert b3.doc is None and b3.marks == []


def test_dictionary_form_of_marks():
    m.lemmas.submit = REAL_LEMMAS                                      # this one through the helper program
    try:
        dictionary_forms()
    finally:
        m.lemmas.submit = instant_lemma
        m.lemmas.shutdown()


def dictionary_forms():
    pdf = sample()
    b = backend(pdf)
    b.toggleMark([w for w in b.pageWords(0) if w["text"] == "ikkunat"][0])
    wait(lambda: b.marks[0].get("lemma"), 30000)                        # from the helper process
    assert b.marks[0]["lemma"] == "ikkuna"
    b.setLemma(b.marks[0]["id"], "ikkuna (n.)")                        # fixed by hand
    assert [m["lemma"] for m in backend(pdf).marks] == ["ikkuna (n.)"]
    data = d.load_metadata(pdf)                                        # a mark from an older version
    del data["marks"][0]["lemma"]
    pdf.with_suffix(".json").write_text(json.dumps(data))
    b = backend(pdf)
    wait(lambda: b.marks[0].get("lemma"), 30000)
    assert [m["lemma"] for m in b.marks] == ["ikkuna"]
    assert d.load_metadata(pdf)["marks"][0]["lemma"] == "ikkuna"       # and saved


def test_fixed_translation_wins():
    b = backend(sample())
    w = [w for w in b.pageWords(0) if w["text"] == "hiljai-"][0]
    b.toggleMark(w)
    wait(lambda: b.marks and b.marks[0]["translation"])
    b.setTranslation(b.marks[0]["id"], "quiet")
    got = []
    b.translated.connect(lambda word, tr: got.append((word, tr)))
    b.translate("hiljainen")                                           # any other occurrence of the word
    assert b.cached("hiljainen") == "quiet" and got == [("hiljainen", "quiet")]
    b.removeMark(b.marks[0]["id"])                                     # no mark left: back to the engine
    assert b.cached("hiljainen") == "HILJAINEN"


def test_translator_off():
    b = backend(sample())
    words = b.pageWords(0)
    b.toggleMark([w for w in words if w["text"] == "Talo"][0])
    wait(lambda: b.marks and b.marks[0]["translation"])               # TALO, translated while on
    b.saveConfig({"translate": False})
    got = []
    b.translated.connect(lambda word, tr: got.append((word, tr)))
    b.translate("Talo"); b.translate("ikkunat")
    assert got == [("Talo", "TALO")] and b.cached("ikkunat") == ""   # marked: shown; unmarked: nothing
    b.toggleMark([w for w in words if w["text"] == "ikkunat"][0])     # marking still works, untranslated
    assert [m["translation"] for m in b.marks if m["lookup"] == "ikkunat"] == [""]
    b.saveConfig({"translate": True})
    b.translate("ikkunat")
    wait(lambda: ("ikkunat", "IKKUNAT") in got)


def test_undo_redo():
    pdf = sample()
    b = backend(pdf)
    w = [w for w in b.pageWords(0) if w["text"] == "Talo"][0]
    assert not b.canUndo and not b.canRedo
    b.toggleMark(w)
    wait(lambda: b.marks and b.marks[0]["translation"])
    mid = b.marks[0]["id"]
    b.setTranslation(mid, "house")
    b.removeMark(mid)
    assert highlights(pdf) == [] and b.canUndo
    b.undo()                                                           # unmark undone: highlight back, new id
    assert [mk["translation"] for mk in b.marks] == ["house"] and len(highlights(pdf)) == 1
    assert highlights(pdf)[0][1] == b.marks[0]["xref"]
    b.undo()                                                           # the fix undone
    assert b.marks[0]["translation"] == "TALO" and len(highlights(pdf)) == 1
    b.undo()                                                           # the mark undone
    assert b.marks == [] and highlights(pdf) == [] and not b.canUndo
    b.redo(); b.redo()
    assert b.marks[0]["translation"] == "house" and len(highlights(pdf)) == 1
    assert json.loads(pdf.with_suffix(".json").read_text())["marks"][0]["translation"] == "house"
    b.toggleMark(w)                                                    # a new change drops what could be redone
    assert not b.canRedo and b.marks == []


def test_export_pdf_with_dictionary():
    pdf = sample()
    b = backend(pdf)
    b.toggleMark([w for w in b.pageWords(0) if w["text"] == "Talo"][0])
    wait(lambda: b.marks and b.marks[0]["translation"] and b.marks[0].get("lemma"))
    b.saveConfig({"export_format": "pdf-dictionary"})
    b.exportDocument()
    out = pdf.with_suffix(".shared.pdf")
    doc = pymupdf.open(out)
    first = doc.page_count - 1                                         # the sample fits one dictionary page
    word, = doc[0].get_links()
    assert word["page"] == first and max(abs(a - c) for a, c in zip(word["from"], b.marks[0]["rects"][0])) < 0.01
    back, = doc[first].get_links()
    assert back["page"] == 0                                           # entry -> the word
    text = doc[first].get_text()
    assert "Dictionary" in text and b.marks[0]["lemma"] in text and "TALO" in text
    assert len(d.load_embedded(doc)["marks"]) == 1                     # FinnReader reads the copy too
    doc.close()
    assert highlights(pdf) == [(0, b.marks[0]["xref"])] and len(pymupdf.open(pdf)) == first  # original untouched

    text_before = export.render(pdf, b._marks, "org").split("#+STARTUP")[1]
    b.open(str(out))                                                   # FinnReader never shows the dictionary
    assert b.pageCount == first == len(b.pageSizes) and len(b.doc) == first + 1
    assert m.PageProvider(b).requestImage(f"{first}/1.0/0", None, None).isNull()
    assert not m.PageProvider(b).requestImage("0/1.0/0", None, None).isNull()
    assert export.render(out, b._marks, "org").split("#+STARTUP")[1] == text_before

    def state():
        with pymupdf.open(out) as doc:
            return (len(doc), len(doc[0].get_links()), len(doc[first].get_links()), doc[first].get_text())
    mark = b.marks[0]
    b.setTranslation(mark["id"], "house")                              # saving replaces it, a little later
    assert "TALO" in state()[3] and b._dictionary_timer.isActive()
    wait(lambda: not b._dictionary_timer.isActive())
    assert state()[:3] == (first + 1, 1, 1) and "house" in state()[3] and "TALO" not in state()[3]
    for text in ("ja", "olivat"):
        b.toggleMark([w for w in b.pageWords(0) if w["text"] == text][0])
    ids = {mk["id"] for mk in b.marks}
    b.open(str(out))                                                   # or at once when the book is closed
    assert state()[0] == first + 1 and state()[2] == 3 and len(b.marks) == 3 and {mk["id"] for mk in b.marks} == ids
    assert [xref for _, xref in highlights(out)] == [mk["xref"] for mk in b.marks]
    same = out.read_bytes()
    b.updateDictionary()
    assert out.read_bytes() == same                                    # nothing changed: not written
    b.exportDocument()                                                 # its own export: no .shared.shared.pdf
    cli.export_one(out, b.cfg, "pdf-dictionary")
    assert [f.name for f in sorted(pdf.parent.glob("*.pdf"))] == ["kirja.pdf", "kirja.shared.pdf"]
    assert state()[:3] == (first + 1, 3, 3)
    b.open(str(out))
    for mid in ids:
        b.removeMark(mid)
    b.flushDictionary()
    assert state()[:3] == (first + 1, 0, 0) and b.pageCount == first
    check = subprocess.run(["qpdf", "--check", str(out)], capture_output=True, text=True)
    assert check.returncode == 0, check.stdout + check.stderr


def test_dictionary_pages_are_tagged():
    pdf = sample()
    out = pdf.with_name("x.pdf")
    b = backend(pdf)
    b.toggleMark([w for w in b.pageWords(0) if w["text"] == "Talo"][0])
    dictionary.write(pdf, b._marks, out)
    doc = pymupdf.open(out)
    n = d.book_pages(doc)
    doc.new_page(0)                                                    # another program added a page
    assert d.book_pages(doc) == n + 1
    doc = pymupdf.open(pdf)                                            # the first version: a number in the catalog
    doc.new_page().insert_text((50, 50), "Dictionary")
    doc.xref_set_key(doc.pdf_catalog(), d.DICTIONARY_KEY, str(n))
    assert d.book_pages(doc) == n
    doc.xref_set_key(doc.pdf_catalog(), d.DICTIONARY_KEY, "1")         # wrong by now: never hide the book
    assert d.book_pages(doc) == n + 1


def test_dictionary_layout():
    """Every entry and reference gets its place: many words, an entry longer than a page, odd page sizes."""
    def mark(i, head):
        return dict(id=str(i), page=i % 30, keys=[f"{i % 30}:{i}:0:0"], rects=[[50, 60, 90, 72]], lookup=head,
                    lemma=head, translation="translation " * (i % 9))
    marks = {str(i): mark(i, f"sana{i % 200}") for i in range(600)}
    marks |= {str(i): mark(i, "pitkä") for i in range(600, 4600)}
    found = dictionary.entries(marks)
    for w, h in ((595, 842), (420, 595), (1920, 1080), (100, 100)):
        pages, places = dictionary._layout(found, pymupdf.Rect(0, 0, w, h))
        assert len(places) == len(found)
        for (_, _, ms), where in zip(found, places):
            assert set(where) == {"e", *(f"r{j}" for j in range(len(ms)))}, (w, h)
            assert all(page < len(pages) for page, _ in where.values())


def test_migrate_v1():
    pdf = sample()
    w = [w for w in d.page_words(pymupdf.open(pdf)[0]) if w["text"] == "Talo"][0]
    pdf.with_suffix(".json").write_text(json.dumps({"marks": [dict(
        page=0, block=w["block"], line=w["line"], word=w["word"], text="Talo", lookup="Talo",
        bbox=[w["x0"], w["y0"], w["x1"], w["y1"]], translation="house")]}))
    b = backend(pdf)
    assert [x["translation"] for x in b.marks] == ["house"] and len(highlights(pdf)) == 1


def test_import():
    pdf = sample()
    doc = pymupdf.open(pdf)
    words = d.page_words(doc[0])
    box = lambda ws: [[w["x0"], w["y0"], w["x1"], w["y1"]] for w in ws]
    d.add_highlight(doc[0], box([w for w in words if w["text"] in ("vanha", "ja")][:2]), "#ffd54f", 0.4)
    d.add_highlight(doc[0], box([w for w in words if w["text"] == "Matti"]), "#4caf50", 0.4)  # other colour
    doc.saveIncr(); doc.close()
    b = backend(pdf)
    b.importHighlights()
    wait(lambda: b.marks)
    assert [(x["lookup"], x["translation"]) for x in b.marks] == [("vanha ja", "VANHA JA")]
    b.importHighlights()                                               # second import adds nothing
    wait(lambda: not b.busy)
    assert len(b.marks) == 1



def test_config_roundtrip_and_broken_file():
    path = fake_config()
    b = m.Backend(config_path=path)
    b.saveConfig({"zoom": 0.7, "templates": {**b.cfg["templates"], "org": "#+TITLE: {TITLE}\n#+DATE: {DATE}\n\n{CONTENT}\n"}})
    assert config.load(path)["zoom"] == 0.7 and "{DATE}" in config.load(path)["templates"]["org"]
    assert "|" in path.read_text()                       # template stored as a readable YAML block
    path.write_text("org_template: 'old {CONTENT}'\n")             # older versions: becomes templates.org
    old = config.load(path)
    assert old["templates"]["org"] == "old {CONTENT}" and "org_template" not in old and "markdown" in old["templates"]
    path.write_text("zoom: [unclosed")
    b = m.Backend(config_path=path)
    assert b.configError and b.config["zoom"] == 1.0     # defaults...
    b.saveConfig({"zoom": 0.5})
    assert path.read_text() == "zoom: [unclosed"         # ...and the user's file is never overwritten


def test_cli_batch_import_export(capsys=None):
    pdfs = [sample(), sample()]
    for pdf in pdfs:
        doc = pymupdf.open(pdf)
        w = [w for w in d.page_words(doc[0]) if w["text"] == "Talo"][0]
        d.add_highlight(doc[0], [[w["x0"], w["y0"], w["x1"], w["y1"]]], "#ffd54f", 0.4)
        doc.saveIncr(); doc.close()
    cfg = fake_config()
    assert cli.run(["--config", str(cfg), "import", *map(str, pdfs)]) == 0
    for pdf in pdfs:
        meta = json.loads(pdf.with_suffix(".json").read_text())
        assert [(x["lookup"], x["translation"]) for x in meta["marks"]] == [("Talo", "TALO")]
    assert cli.run(["--config", str(cfg), "import", str(pdfs[0])]) == 0          # idempotent
    assert len(json.loads(pdfs[0].with_suffix(".json").read_text())["marks"]) == 1
    missing = pdfs[0].parent / "missing.pdf"
    assert cli.run(["--config", str(cfg), "export", str(missing), *map(str, pdfs)]) == 1  # bad file reported, rest done
    for pdf in pdfs:
        org = pdf.with_suffix(".org").read_text()
        assert "Talo[TALO] oli" in org and "#+DATE: " in org
    assert cli.run(["--config", str(cfg), "export", "--format", "markdown", str(pdfs[0])]) == 0
    assert "Talo[TALO] oli" in pdfs[0].with_suffix(".md").read_text()



def test_plugins_and_commands():
    path = fake_config()
    plugins = path.parent / "plugins"
    plugins.mkdir()
    (plugins / "a_upper.py").write_text(
        "class Up:\n"
        "    loaded = []\n"
        "    def load(self, s, t): self.loaded.append((s, t))\n"
        "    def __call__(self, s, t, text): return text.upper() + '!'\n"
        "TRANSLATORS = {'upper': Up(), 'opus-mt': print, 'bad': 42}\n")
    (plugins / "b_broken.py").write_text("raise ImportError('missing library')\n")
    reverse = [sys.executable, "-c", "import sys; print(sys.argv[1][::-1])", "{TEXT}"]
    fails = [sys.executable, "-c", "import sys; sys.exit(3)"]
    config.save({**config.DEFAULTS, "translators": ["failing", "upper"],
                 "commands": {"rev": reverse, "failing": fails, "wrong": "not a list"}}, path)
    b = m.Backend(config_path=path)
    probs = " | ".join(b.problems)
    for expected in ("b_broken.py: ImportError", "'opus-mt' is a built-in", "'bad' is not callable", "commands.wrong"):
        assert expected in probs, (expected, probs)
    assert {"upper", "rev", "failing"} <= set(b.translatorNames) and "bad" not in b.translatorNames
    assert m.ENGINES["opus-mt"] is m.OPUS                                 # built-in not replaced
    assert b._translate_sync(b._key("talo")) == "TALO!"                   # failing command -> next translator
    b.saveConfig({"translators": ["rev"]})
    assert b._translate_sync(b._key("talo")) == "olat"                    # command translator
    b.saveConfig({"commands": {}, "translators": ["upper"]})
    assert "rev" not in m.ENGINES                                          # removed with the config
    wait(lambda: translators._plugin_files and ("fi", "en") in next(iter(translators._plugin_files.values()))["upper"].loaded)


if __name__ == "__main__":
    for name, fn in list(globals().items()):
        if name.startswith("test_"):
            fn()
            print("ok", name)
