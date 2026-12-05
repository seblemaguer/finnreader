"""Prepare the translation model bundled with the standalone builds, so they work offline from the start.

The default model (Finnish -> English) is downloaded once and converted for CTranslate2 (see
:mod:`finnreader.marian`): about 150 MB, the same translations as the original.

Run from the project folder, before PyInstaller::

    uv run python packaging/fetch_model.py

It writes ``packaging/models/<model>/``, which the PyInstaller spec bundles.
"""
from __future__ import annotations

import sys
from pathlib import Path

from finnreader import marian
from finnreader.translators import DEFAULT_OPUS_MODEL

MODELS = Path(__file__).with_name("models")


def fetch(name: str) -> Path:
    """Download an opus-mt model and convert it.

    Parameters
    ----------
    name : str
        Hugging Face model name, e.g. ``"Helsinki-NLP/opus-mt-fi-en"``.

    Returns
    -------
    Path
        The folder the model was saved to (skipped when it already exists).
    """
    out = MODELS / name.split("/")[-1]
    return out if (out / "model.bin").exists() else marian.download(name, MODELS)


if __name__ == "__main__":
    model = sys.argv[1] if len(sys.argv) > 1 else DEFAULT_OPUS_MODEL.replace("{SRC}", "fi").replace("{TGT}", "en")
    print(f"{model} -> {fetch(model)}")
