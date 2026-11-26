"""Dictionary forms for the reader, computed by a helper program.

Loading a language's dictionary takes a few seconds and ~400 MB (Finnish). In the reader's own process it
would starve the interface of Python time while loading (stalled animations, a sluggish window), so the
reader starts a small helper program and asks it, one line per question::

    python -m finnreader.lemmas        (the standalone builds: finnreader --lemma-server)

Each question is ``["word", "fi"]`` in JSON on one line; the answer is the dictionary form, in JSON on one
line. The command line, with no interface to keep responsive, calls
:func:`finnreader.document.dictionary_form` directly.
"""
from __future__ import annotations

import io
import json
import subprocess
import sys
import threading
from concurrent.futures import Future, ThreadPoolExecutor

SERVER_FLAG = "--lemma-server"

_helper: subprocess.Popen[str] | None = None
_lock = threading.Lock()
_queue = ThreadPoolExecutor(1)   # one question at a time, away from the interface thread


def _command() -> list[str]:
    """Return the command starting the helper program.

    Returns
    -------
    list of str
        A standalone build runs itself with :data:`SERVER_FLAG`; otherwise this module is run.
    """
    if getattr(sys, "frozen", False):
        return [sys.executable, SERVER_FLAG]
    return [sys.executable, "-m", "finnreader.lemmas"]


def lookup(text: str, lang: str) -> str:
    """Ask the helper program for a dictionary form, starting it if needed; waits for the answer.

    Parameters
    ----------
    text : str
        A word or a short phrase (a mark's ``lookup``).
    lang : str
        Language code.

    Returns
    -------
    str
        The dictionary form, see :func:`finnreader.document.dictionary_form`.

    Raises
    ------
    RuntimeError
        If the helper program stopped.
    """
    global _helper
    with _lock:
        if _helper is None or _helper.poll() is not None:
            _helper = subprocess.Popen(_command(), stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                       stderr=subprocess.DEVNULL, text=True, encoding="ascii",
                                       creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        assert _helper.stdin and _helper.stdout
        _helper.stdin.write(json.dumps([text, lang]) + "\n")   # JSON escapes non-ASCII: the pipes stay ASCII
        _helper.stdin.flush()
        answer = _helper.stdout.readline()
    if not answer:
        raise RuntimeError("the dictionary-form helper stopped")
    return json.loads(answer)


def submit(text: str, lang: str) -> Future[str]:
    """Ask for a dictionary form without waiting.

    Parameters
    ----------
    text : str
        A word or a short phrase.
    lang : str
        Language code.

    Returns
    -------
    Future of str
        Resolves to the dictionary form (see :func:`lookup`).
    """
    return _queue.submit(lookup, text, lang)


def warm_up(lang: str) -> None:
    """Start the helper and load a language's dictionary ahead of the first mark, without waiting.

    Parameters
    ----------
    lang : str
        Language code.
    """
    submit("a", lang)


def shutdown() -> None:
    """Stop the helper program, if it was started."""
    global _helper
    if _helper is not None:
        _helper.terminate()
        _helper = None


def serve() -> None:
    """Be the helper program: answer the questions read on standard input until it closes."""
    from .document import dictionary_form
    for line in io.TextIOWrapper(sys.stdin.buffer, encoding="ascii"):
        text, lang = json.loads(line)
        print(json.dumps(dictionary_form(text, lang)), flush=True)


if __name__ == "__main__":
    serve()
