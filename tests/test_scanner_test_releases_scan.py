# SPDX-License-Identifier: AGPL-3.0-or-later
"""Help > Test a scanner lets go of the scanner first: it opened the same cameras the scan session streams from (2026-12-01)."""
from types import SimpleNamespace as NS


def _shell(session, state=None):
    from app2.qt.shell import MainWindow
    said = []; opened = []
    w = NS(session=session, state=state, _crashed=False, _closing=False, say=lambda t, **k: said.append(t),
           _open_scanner_test=lambda: opened.append(1), device_projects=NS(isVisible=lambda: False),
           captures=NS(isVisible=lambda: False), _menu_states=lambda: {"scanner_test": True})
    return MainWindow, w, said, opened


def test_an_open_scan_session_is_closed_before_the_test_opens():
    closed = []
    MainWindow, w, said, opened = _shell(NS(close=lambda then=None: closed.append(then)))
    MainWindow._menu_action(w, "scanner_test")
    assert closed == ["scanner_test"] and opened == [] and w._closing


def test_a_running_scan_or_build_is_not_interrupted():
    closed = []
    MainWindow, w, said, opened = _shell(NS(close=lambda then=None: closed.append(then)), NS(recording=True, building=False, busy=False))
    MainWindow._menu_action(w, "scanner_test")
    assert closed == [] and opened == [] and "Pause the scan" in said[0]


def test_with_no_session_it_opens_at_once():
    MainWindow, w, said, opened = _shell(None)
    MainWindow._menu_action(w, "scanner_test")
    assert opened == [1]
