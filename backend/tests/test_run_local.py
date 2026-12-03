"""The dev launcher reloads on code changes WITHOUT losing the venv.

2026-12-03. The backend used to read the code once at startup, so a fix sat
on disk unread until someone restarted it by hand — which cost most of a day
when a Spotrac fix and an upload fix were both live in git and both invisible
to the running server. run_local.py now passes the app as an IMPORT STRING so
Uvicorn can watch app/ and reload.

That is the exact thing the file previously existed to avoid: an import
string makes Uvicorn serve from a SUBPROCESS, and `python -m uvicorn
app.main:app` had been starting the server under the BASE interpreter, which
has neither playwright (PDF export) nor anthropic (extraction). Both are
imported LAZILY, so a wrong interpreter still answers /docs and only fails
later, at the first export or extraction — which is why it took four separate
investigations to pin down.

Uvicorn spawns through multiprocessing's "spawn" context, which launches
sys.executable. These lock that: the spawned child must land in the SAME venv
and must be able to import the lazy, venv-only packages.
"""

import multiprocessing
import os
import sys

import pytest


def _report(queue) -> None:
    """Runs in the spawned child — the same way Uvicorn starts its server."""
    import sys
    try:
        import anthropic                       # noqa: F401 - extraction
        import playwright                      # noqa: F401 - PDF export
        packages = "ok"
    except Exception as exc:                   # noqa: BLE001
        packages = f"FAILED: {exc}"
    queue.put({"executable": sys.executable, "prefix": sys.prefix,
               "packages": packages})


@pytest.mark.skipif(".venv" not in sys.prefix.lower(),
                    reason="only meaningful when the suite runs in the venv")
def test_a_spawned_child_keeps_the_venv_and_its_lazy_packages():
    ctx = multiprocessing.get_context("spawn")
    queue = ctx.Queue()
    child = ctx.Process(target=_report, args=(queue,))
    child.start()
    try:
        got = queue.get(timeout=120)
    finally:
        child.join(timeout=30)

    # The venv is what carries playwright and anthropic.
    assert got["prefix"] == sys.prefix, (
        f"the spawned server would run in {got['prefix']}, not this venv — "
        f"PDF export and extraction would fail at the first use")
    assert got["packages"] == "ok", got["packages"]


def test_reload_is_on_by_default_and_can_be_turned_off(monkeypatch):
    # Imported fresh each time: the module reads the environment at import.
    import importlib

    monkeypatch.delenv("CMB_NO_RELOAD", raising=False)
    import run_local
    assert importlib.reload(run_local).RELOAD is True

    monkeypatch.setenv("CMB_NO_RELOAD", "1")
    assert importlib.reload(run_local).RELOAD is False


def test_the_port_can_be_moved_off_8000(monkeypatch):
    # So a second instance can be started for testing without disturbing the
    # one the user has open.
    import importlib

    import run_local
    monkeypatch.setenv("CMB_PORT", "8010")
    assert importlib.reload(run_local).PORT == 8010
    monkeypatch.delenv("CMB_PORT")
    assert importlib.reload(run_local).PORT == 8000


def test_the_watch_list_does_not_include_the_venv():
    # Watching backend/ would mean thousands of files under .venv and a
    # reload on every byte-compile; app/ is the code that matters.
    source = (os.path.join(os.path.dirname(os.path.dirname(__file__)),
                           "run_local.py"))
    with open(source, encoding="utf-8") as fh:
        text = fh.read()
    assert 'reload_dirs=["app"]' in text
