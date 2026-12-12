# SPDX-License-Identifier: AGPL-3.0-or-later
"""Closing the app from the Import page with nothing to release: the close asked for after Import is done must not be
made inside the close that started it (Qt drops it). The page went blank and the app kept running (2026-12-10)."""
import inspect
from app2.qt import shell


def test_the_close_after_import_waits_for_the_next_turn_of_the_loop():
    for name, flag in (('projects_done', '_projects_quit'), ('captures_done', '_captures_quit')):
        src = inspect.getsource(getattr(shell.MainWindow, name)); body = src[src.index('if self.' + flag):]
        line = next(l for l in body.splitlines() if '_really' in l).replace(' ', '')
        assert 'singleShot(0,self.close)' in line and ';self.close()' not in line, name


def test_a_quit_from_import_still_closes_an_open_scan_session():
    """Import shown with the scan session untouched (remembered list, nothing connected): quitting must save and stop
    that session before the window goes, or its worker keeps the app alive with no window (2026-12-10)."""
    class Win: _really = True; _crashed = False; session = None
    class Session: _stop = False
    w = Win(); still = shell.MainWindow._session_still_open
    assert still(w) is False                                   # no session: nothing to save
    w.session = Session(); assert still(w) is True              # running session: it closes first
    w.session._stop = True; assert still(w) is False            # already saved and stopped: the window may go
    w.session._stop = False; w._crashed = True; assert still(w) is False
    w._crashed = False; w._really = False; assert still(w) is False
    src = inspect.getsource(shell.MainWindow.closeEvent)
    assert src.index('_session_still_open()') < src.index('if self._really or self.session is None or self._crashed')
