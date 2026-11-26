"""Check a standalone build: it translates offline with its bundled model and the default settings.

Usage: python packaging/smoke_test.py PATH/TO/finnreader-cli
Run it with HF_HUB_OFFLINE=1 and an empty HF_HOME, so that only the bundled model can work.
"""
from __future__ import annotations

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


if __name__ == "__main__":
    main(sys.argv[1])
