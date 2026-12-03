"""Local dev launcher for the Credit Memo Builder backend.

RELOAD (Lauren, 2026-12-03). The server used to load the code once at
startup, so every fix sat on disk unread until someone restarted the
backend by hand — and on 2026-12-02/03 that cost most of a day: a Spotrac
fix and an upload fix were both pushed, both tested, and both invisible,
because the process serving :8000 had started the morning before. It now
watches ``app/`` and reloads itself when a file changes.

THE INTERPRETER IS THE THING TO WATCH HERE. Reload needs the app passed as
an IMPORT STRING, which makes Uvicorn serve from a subprocess — exactly what
this file used to exist to prevent, because ``python -m uvicorn app.main:app``
had been starting the server under the *base* Python, which lacks the
venv-only packages (playwright for PDF export, anthropic for extraction) and
fails far away from the cause. That is safe here for a specific reason:
Uvicorn spawns the child through ``multiprocessing``'s "spawn" context, which
launches ``sys.executable`` — this interpreter — so running this file with
the venv's python keeps the server in the venv. The startup line below prints
the interpreter actually serving, so a wrong one is visible immediately in
``logs/backend.err.log`` instead of surfacing later as a broken PDF export.

Set ``CMB_NO_RELOAD=1`` to go back to the old single-process behaviour, and
``CMB_PORT`` to serve somewhere other than :8000.

Usage (from the backend/ directory, with the venv active or via its python):
    .\\.venv\\Scripts\\python.exe run_local.py
"""

import os
import sys

import uvicorn

HOST = "127.0.0.1"
PORT = int(os.environ.get("CMB_PORT", "8000"))
RELOAD = os.environ.get("CMB_NO_RELOAD") != "1"


def _announce() -> None:
    """Name the interpreter before anything imports the heavy packages.

    A server on the wrong python still answers /docs and only fails when the
    first extraction or PDF export reaches for a venv-only package, which is
    how this took four separate investigations to pin down. One line costs
    nothing and names it up front.
    """
    where = "the venv" if ".venv" in sys.executable.lower() else "NOT the venv"
    print(f"[run_local] python: {sys.executable} ({where})", flush=True)
    if where.startswith("NOT"):
        print("[run_local] WARNING: playwright (PDF export) and anthropic "
              "(extraction) live in the venv — start this with "
              r".venv\Scripts\python.exe", flush=True)


if __name__ == "__main__":
    _announce()
    if RELOAD:
        # The import string is what enables reload; reload_dirs keeps the
        # watcher off .venv/ and __pycache__, which would otherwise mean
        # thousands of files and a reload on every byte-compile.
        uvicorn.run("app.main:app", host=HOST, port=PORT, log_level="info",
                    reload=True, reload_dirs=["app"])
    else:
        from app.main import app
        uvicorn.run(app, host=HOST, port=PORT, log_level="info")
