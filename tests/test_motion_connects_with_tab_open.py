"""Motion connects by itself while its tab is open, not only while the scanner streams (user, 2026-12-04)."""
from types import SimpleNamespace as NS
from app2.qt.shell import MainWindow


def test_motion_wanted_while_the_tab_is_open():
    def shell(streaming, visible, crashed=False, motion=True, dialog=False):
        return NS(_streaming=streaming, _crashed=crashed, has_motion=lambda: motion, motion_panel=NS(isVisible=lambda: visible, window=lambda: NS(isVisible=lambda: dialog)))
    want = MainWindow.motion_wanted
    assert want(shell(True, False)) and want(shell(False, True))
    assert want(shell(False, False, dialog=True))        # the Scanner window is open on its Status tab
    assert not want(shell(False, False)) and not want(shell(True, True, crashed=True)) and not want(shell(False, True, motion=False))
