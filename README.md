# FinnReader

A PDF reader for books in a language you are learning. Tap a word to see its translation right above it. Keep the
words you want to learn, then export the book with their translations to org-mode or Markdown.

It works offline, and it can turn a film's subtitles into a book you can read.

## Install

You need [uv](https://docs.astral.sh/uv/). In this folder:

```bash
uv sync
```

```bash
uv run finnreader book.pdf
```

The first translation downloads the translation model (about 300 MB, kept as 150 MB). After that, FinnReader works
without internet.

Prefer a ready-made app? For Windows, macOS and Linux there are versions that run without installing (double-click
and read) and installers, all working offline from the first start: see
[packaging/README.md](packaging/README.md).

## Reading

| Do this | To |
|---|---|
| Click a word | See its translation in a bubble |
| Hold, then drag over some text | Translate the whole passage (Shift+drag with a mouse) |
| Hold a word for 2 seconds | Highlight it and keep it in your vocabulary, with its dictionary form (again to remove it) |
| Click a highlighted word | Fix its dictionary form or translation in the bottom bar (Enter to save) |
| Click the left or right margin, or swipe | Turn the page |

All of these can be changed in **Settings → Interactions**. The toolbar switches between one page at a time and
continuous scrolling, and opens the vocabulary panel. For reading at night, the moon button switches to a dark look (the sun
switches back); **Settings → Appearance** can also follow the system.

**Search** (Ctrl+F) finds text in the whole book, ignoring case: Enter goes to the next hit, Shift+Enter to the previous one,
Esc closes it. The `.*` button searches for a
[regular expression](https://docs.python.org/3/library/re.html#regular-expression-syntax), e.g. `\btalo\w*` for every
word starting with *talo*; `(?-i:Matti)` respects case.

Your translation of a word also shows wherever that word appears in the same book.

Marked the wrong word, or changed a translation by mistake? **Undo** (Ctrl+Z) and **Redo** (Ctrl+Shift+Z, or the
toolbar arrows) step back and forth through your changes to the book's vocabulary and highlights.

Ready to read with less help? Switch the translator off in the toolbar: only the words you marked still show a
translation. You can keep marking words and type their translations yourself.

## Your highlights

Highlights are saved into the PDF itself, so other PDF readers show them too. The translations are saved in
`book.json`, next to `book.pdf`.

Everything is saved as you go. **Save** (Ctrl+S) writes it all at once, the dictionary of a shared copy included.
**Save as** (Ctrl+Shift+S) makes a copy of the book with its highlights and vocabulary, and you continue in that
copy; the original keeps what you did before. With **Sharing** on (below), the copy also gets a dictionary at the end, for
other PDF readers.

Want to share a book with its vocabulary? Turn on **Sharing** (the share button in the toolbar): the translations are then saved
inside the PDF too, so the PDF alone is enough. Other PDF readers ignore them and show the book as usual. If a
PDF's own vocabulary differs from the `book.json` next to it, FinnReader asks which one to keep.

Already highlighted a book in another app? **Import** (toolbar) turns the highlights of your colour into
vocabulary and translates them.

## Export

**Export** (the toolbar button) asks for a format and writes the export next to the PDF. Ctrl+E exports again in the
last format chosen. **org** and **markdown** write `book.org` or `book.md`: the chapters become headings, there is one
sentence per line, and your words appear as `talo[house]`. Edit their templates in **Settings → Export**.

For flashcards, choose **tsv**: it writes `book.tsv`, a table with one row per marked word, in reading order:

| Word | Translated Word | Category | Example | Translated Example |
|---|---|---|---|---|
| kahvi | coffee | text | Matti joi kahvia keittiössä. | Matti had coffee in the kitchen. |

The word is its dictionary form (*kahvi* for *kahvia*), and the example is the sentence it is in, both translated with
your translators. When you marked the dictionary form itself, its translation is yours, even one you fixed by hand. The
category is always `text`. The word and its translation are written in lower case; to keep their capitals (names, German
nouns), turn on **Capitals** in **Settings → Export**. It
takes a moment for a long vocabulary (one translation per sentence), so it runs in the background.

To share a book with someone who uses any PDF reader, choose **pdf-dictionary**: it writes `book.shared.pdf`, a copy
with your highlights and a dictionary at the end. Clicking a highlighted word jumps to its dictionary form and
translation; the page numbers there lead back to each place you marked it.

The dictionary is only for other PDF readers: FinnReader never shows it. When you open such a copy in FinnReader and
change its vocabulary, its dictionary is replaced a few seconds later, or when you close the book. There is only
ever one.

## Films

Open a subtitle file (`.srt`, `.vtt`, `.ass`) or a video in FinnReader: it makes a PDF of the dialogue, one line
per speaker, and opens it. Videos and formats other than `.srt` need [ffmpeg](https://ffmpeg.org/).

## Command line

```bash
uv run finnreader import *.pdf              # import the highlights of many books
uv run finnreader export *.pdf              # export them (-f markdown for Markdown)
uv run finnreader subtitles film.mkv        # make film.pdf, without opening the reader
```

## Settings

Everything is in **Settings**, and saved in `~/.config/finnreader/config.yaml`, which you can also edit by hand.

- **Languages**: Finnish to English by default. The lists only offer what your translators can do, and mark
  the pairs that work offline. Type a few letters to find a language.
- **Translators**: those that can translate the chosen pair, tried from the top. Tick the ones to use and
  reorder them. For a new pair FinnReader suggests the offline model when there is one, else the online
  services. Your choice is remembered for each pair.
- **Offline model**: some pairs have several, e.g. a larger, better one for Finnish to English.
- Your own dictionary or program can be a translator too: see [PLUGINS.md](PLUGINS.md).

## Development

```bash
QT_QPA_PLATFORM=offscreen uv run python tests/test_document.py
QT_QPA_PLATFORM=offscreen uv run python tests/test_backend.py
QT_QPA_PLATFORM=offscreen uv run python tests/test_subtitles.py
uv run python tests/test_languages.py
QT_QPA_PLATFORM=offscreen uv run python tests/ui_check.py /tmp/shot.png
```

A new export format is one entry in `FORMATS` in [finnreader/export.py](finnreader/export.py).
