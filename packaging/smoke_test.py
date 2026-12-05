"""Check a standalone build: it translates offline with its bundled model and the default settings, and
its window opens (every Qt part it needs is there).

Usage: python packaging/smoke_test.py PATH/TO/finnreader-cli
Run it with HF_HUB_OFFLINE=1 and an empty HF_HOME, so that only the bundled model can work, and with
QT_QPA_PLATFORM=offscreen where there is no screen. The reader is ``finnreader`` next to ``finnreader-cli``.
"""
from __future__ import annotations

import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

import pymupdf

ROOT = Path(__file__).resolve().parents[1]


def main(cli: str) -> None:
    """Highlight a word in the sample book, import it with the build, and check the export.

    Parameters
    ----------
    cli : str
        The build's ``finnreader-cli`` program.
    """
    tmp = Path(tempfile.mkdtemp())
    pdf = tmp / "kirja.pdf"
    shutil.copy(ROOT / "samples" / "testikirja.pdf", pdf)
    doc = pymupdf.open(pdf)
    word = next(w for w in doc[0].get_text("words") if w[4] == "ikkunat")
    page = doc[0]
    annot = page.add_highlight_annot(pymupdf.Rect(word[:4]))
    annot.set_colors(stroke=(1, 0.835, 0.31))  # the default highlight colour, #ffd54f
    annot.update()
    doc.saveIncr()
    doc.close()
    config = ["--config", str(tmp / "config.yaml")]  # created with the defaults: fi -> en with opus-mt
    for command in ("import", "export"):
        subprocess.run([cli, *config, command, str(pdf)], check=True)
    org = pdf.with_suffix(".org").read_text(encoding="utf-8")
    assert "ikkunat[windows]" in org, org
    print("ok: translated offline with the bundled model (ikkunat -> windows)")
    window(Path(cli).with_name(Path(cli).name.replace("-cli", "")), pdf, tmp)


def window(app: Path, pdf: Path, home: Path, seconds: int = 20) -> None:
    """Open a book with the reader and check it is still running a while later, with no QML error.

    Parameters
    ----------
    app : Path
        The build's ``finnreader`` program.
    pdf : Path
        A book.
    home : Path
        Used as the home folder, so the reader's settings stay out of the real one.
    seconds : int
        How long the reader must run.
    """
    env = {**os.environ, "HOME": str(home), "USERPROFILE": str(home), "QT_FORCE_STDERR_LOGGING": "1"}
    with subprocess.Popen([app, pdf], env=env, stderr=subprocess.PIPE, text=True) as proc:
        try:
            proc.wait(seconds)
            running = False
        except subprocess.TimeoutExpired:  # still running: what we want
            running = True
            proc.kill()
        log = proc.stderr.read()
    broken = [line for line in log.splitlines() if "is not installed" in line or "Cannot load library" in line
              or "Could not load the Qt platform plugin" in line or "Traceback" in line]
    assert running and not broken, log
    print(f"ok: the window opened and ran {seconds} s")


if __name__ == "__main__":
    main(sys.argv[1])
