"""Entry point of the standalone builds.

The executable named ``finnreader`` opens the reader; the one named ``finnreader-cli`` runs the
batch commands (Windows GUI programs have no console to print to). Run with ``--lemma-server``, the
reader is its own dictionary-form helper (see :mod:`finnreader.lemmas`).
"""
import sys
from pathlib import Path

if __name__ == "__main__":
    from finnreader import lemmas
    if sys.argv[1:] == [lemmas.SERVER_FLAG]:
        lemmas.serve()
        sys.exit(0)
    from finnreader import cli
    from finnreader.main import main
    if Path(sys.executable).stem.endswith("-cli"):
        sys.exit(cli.run(sys.argv[1:]))
    main()
