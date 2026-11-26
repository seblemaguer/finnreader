"""Prepare the translation model bundled with the standalone builds, so they work offline from the start.

The default model (Finnish -> English) is downloaded once and stored in half precision: 146 MB instead
of 288 MB, with the same translations. FinnReader loads it back in full precision.

Run from the project folder, before PyInstaller::

    uv run python packaging/fetch_model.py

It writes ``packaging/models/<model>/``, which the PyInstaller spec bundles.
"""
from __future__ import annotations

import sys
from pathlib import Path

from finnreader.translators import DEFAULT_OPUS_MODEL

MODELS = Path(__file__).with_name("models")


def fetch(name: str) -> Path:
    """Download a MarianMT model and save it in half precision.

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
    if (out / "config.json").exists():
        return out
    from transformers import MarianMTModel, MarianTokenizer
    MarianTokenizer.from_pretrained(name).save_pretrained(out)
    MarianMTModel.from_pretrained(name).half().save_pretrained(out)
    return out


if __name__ == "__main__":
    model = sys.argv[1] if len(sys.argv) > 1 else DEFAULT_OPUS_MODEL.replace("{SRC}", "fi").replace("{TGT}", "en")
    print(f"{model} -> {fetch(model)}")
