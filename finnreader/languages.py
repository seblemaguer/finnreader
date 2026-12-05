"""Which languages the tools support, for the language settings.

The opus-mt models come from a snapshot of the Hugging Face hub bundled with FinnReader
(``opus_models.json``), so the lists work offline. Update it with ``python -m finnreader.languages``.
"""
from __future__ import annotations

import json
import re
from collections.abc import Iterable
from functools import cache
from pathlib import Path
from typing import Any

from deep_translator.constants import GOOGLE_LANGUAGES_TO_CODES, MY_MEMORY_LANGUAGES_TO_CODES

from . import marian

SNAPSHOT = Path(__file__).with_name("opus_models.json")
GOOGLE = set(GOOGLE_LANGUAGES_TO_CODES.values())
MYMEMORY = {c.split("-")[0] for c in MY_MEMORY_LANGUAGES_TO_CODES.values()}
NAMES = {**{c.split("-")[0]: n.title() for n, c in MY_MEMORY_LANGUAGES_TO_CODES.items()},
         **{c: n.title() for n, c in GOOGLE_LANGUAGES_TO_CODES.items()}}
"""Language code -> English name."""

KINDS = {"opus-mt": "offline", "google": "online", "mymemory": "online"}
"""Built-in translator -> where it runs; any other translator is a plugin or a command."""


@cache
def opus_models() -> dict[str, list[str]]:
    """Return the opus-mt models of each language pair.

    Returns
    -------
    dict of str to list of str
        ``"fi-en" -> ["Helsinki-NLP/opus-mt-fi-en", "Helsinki-NLP/opus-mt-tc-big-fi-en"]``: the
        standard model first, then the larger ones.
    """
    return json.loads(SNAPSHOT.read_text(encoding="utf-8"))


@cache
def _dictionary_languages() -> frozenset[str]:
    """Return the languages simplemma knows dictionary forms for."""
    from simplemma.strategies.dictionaries.dictionary_factory import SUPPORTED_LANGUAGES
    return frozenset(SUPPORTED_LANGUAGES)


def name(code: str) -> str:
    """Return the name of a language, or its code when it is unknown.

    Parameters
    ----------
    code : str
        Language code, e.g. ``"fi"``.

    Returns
    -------
    str
        e.g. ``"Finnish"``.
    """
    return NAMES.get(code, code)


def supports(translator: str, source: str, target: str) -> bool:
    """Tell whether a translator can translate a language pair.

    Parameters
    ----------
    translator : str
        A translator name; plugins and commands are assumed to support every pair.
    source, target : str
        Language codes.

    Returns
    -------
    bool
        True when it can.
    """
    if translator == "opus-mt":
        return f"{source}-{target}" in opus_models()
    if translator == "google":
        return source in GOOGLE and target in GOOGLE
    if translator == "mymemory":
        return source in MYMEMORY and target in MYMEMORY
    return True


def _entry(code: str, offline: bool) -> dict[str, Any]:
    """Describe a language for a list.

    Parameters
    ----------
    code : str
        Language code.
    offline : bool
        Whether an offline model exists for it.

    Returns
    -------
    dict
        ``code``, ``name``, ``offline`` and ``label`` (what the list shows).
    """
    label = f"{name(code)} ({code})" + ("  · offline" if offline else "")
    return {"code": code, "name": name(code), "offline": offline, "label": label}


def sources() -> list[dict[str, Any]]:
    """List the languages something can translate from, by name.

    Returns
    -------
    list of dict
        See :func:`_entry`; ``offline`` when an opus-mt model translates from it.
    """
    offline = {pair.split("-")[0] for pair in opus_models()}
    return sorted((_entry(c, c in offline) for c in GOOGLE | MYMEMORY | offline), key=lambda e: e["name"])


def targets(source: str, translators: Iterable[str] = ()) -> list[dict[str, Any]]:
    """List the languages something can translate a language into, by name.

    Parameters
    ----------
    source : str
        Language code.
    translators : iterable of str
        Every translator name; with a plugin or command among them, any known language is listed.

    Returns
    -------
    list of dict
        See :func:`_entry`; ``offline`` when an opus-mt model translates the pair.
    """
    offline = {pair.split("-")[1] for pair in opus_models() if pair.split("-")[0] == source}
    codes = set(offline)
    if source in GOOGLE:
        codes |= GOOGLE
    if source in MYMEMORY:
        codes |= MYMEMORY
    if any(t not in KINDS for t in translators):
        codes |= GOOGLE | MYMEMORY
    codes.discard(source)
    return sorted((_entry(c, c in offline) for c in codes), key=lambda e: e["name"])


def downloaded(model: str) -> bool:
    """Tell whether an opus-mt model is already on this computer, ready to use offline.

    Parameters
    ----------
    model : str
        Hub model name, e.g. ``"Helsinki-NLP/opus-mt-fi-en"``, or a folder holding a converted model.

    Returns
    -------
    bool
        True when it can be used offline.
    """
    return marian.find(model) is not None


def pair(source: str, target: str, translators: Iterable[str], remembered: dict[str, Any] | None) -> dict[str, Any]:
    """Describe the tools of a language pair, and which ones to use.

    Parameters
    ----------
    source, target : str
        Language codes.
    translators : iterable of str
        Every translator name available (built-ins, plugins, commands).
    remembered : dict, optional
        The choice saved for this pair: ``translators`` (in order) and ``opus_model``.

    Returns
    -------
    dict
        ``tools``: the translators supporting the pair, each with ``name``, ``kind`` (offline,
        online or plugin) and ``use`` (in the order they are tried, then the unused ones);
        ``models``: the opus-mt models of the pair, each with ``name``, ``label`` and
        ``downloaded``; ``opus_model``: the model to use; ``dictionary``: whether dictionary forms
        are available for the source language.
    """
    available = [t for t in translators if supports(t, source, target)]
    models = opus_models().get(f"{source}-{target}", [])
    if remembered:
        chosen = [t for t in remembered.get("translators", []) if t in available]
        model = remembered.get("opus_model") or (models[0] if models else "")
    else:  # suggested: offline only when possible (nothing leaves the computer), else the online services
        chosen = ["opus-mt"] if "opus-mt" in available else [t for t in ("google", "mymemory") if t in available]
        model = models[0] if models else ""
    order = chosen + [t for t in available if t not in chosen]
    return {
        "tools": [{"name": t, "kind": KINDS.get(t, "plugin"), "use": t in chosen} for t in order],
        "models": [{"name": m, "downloaded": downloaded(m),
                    "label": m.split("/")[-1] + ("  · larger, better" if "-tc-big-" in m else "")} for m in models],
        "opus_model": model,
        "dictionary": source in _dictionary_languages(),
    }


def update_snapshot() -> int:
    """Refresh the bundled list of opus-mt models from the Hugging Face hub (needs a network).

    Only the models translating one language into one other are kept, and only those FinnReader can
    convert (:mod:`finnreader.marian` reads their TensorFlow weights).

    Returns
    -------
    int
        Number of language pairs.
    """
    import urllib.request
    rank = {"": 0, "tc-base-": 1, "tc-big-": 2}
    pairs: dict[str, list[tuple[int, str]]] = {}
    url: str | None = "https://huggingface.co/api/models?author=Helsinki-NLP&search=opus-mt&full=true&limit=1000"
    while url:
        with urllib.request.urlopen(url, timeout=60) as r:
            for model in json.load(r):
                m = re.fullmatch(r"Helsinki-NLP/opus-mt-(tc-big-|tc-base-)?([a-z]{2,3})-([a-z]{2,3})", model["id"])
                if m and "tf_model.h5" in {f["rfilename"] for f in model.get("siblings", [])}:
                    pairs.setdefault(f"{m[2]}-{m[3]}", []).append((rank[m[1] or ""], model["id"]))
            link = r.headers.get("Link", "")  # the next page, if any
            url = link.split(";")[0].strip("<> ") if 'rel="next"' in link else None
    data = {k: [i for _, i in sorted(v)] for k, v in sorted(pairs.items())}
    SNAPSHOT.write_text(json.dumps(data, separators=(",", ":")), encoding="utf-8")
    return len(data)


if __name__ == "__main__":
    print(f"{update_snapshot()} language pairs written to {SNAPSHOT}")
