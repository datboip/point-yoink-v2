# SPDX-License-Identifier: AGPL-3.0-or-later
"""The no-depth hint is readable whole, action and all, on a window 1280 px wide and up, while a side records too. The
note chip does not repeat beside the hint what the hint opens with."""
import os, sys, tempfile, time
from pathlib import Path
os.environ.setdefault('POINTYOINK_CONFIG', str(Path(tempfile.mkdtemp(prefix='pointyoink-hint-fits-')) / 'config.json'))
os.environ['POINTYOINK_NO_DEVICE'] = '1'
os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
os.environ.setdefault('XMODIFIERS', '@im=none')
import pytest
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QApplication
from app2.scan import no_depth, ui_model


@pytest.fixture(scope='module')
def app():
    a = QApplication.instance() or QApplication([])
    from app2.qt import theme; theme.install(a)
    return a


def line(app, width, hint, note, kind='lost', lost='734'):
    from app2.qt import widgets
    sl = widgets.StatusLine(); sl.setFixedWidth(width)
    stats = [("{} frames", "12734", None), ("{} lost", lost, "lost"), ("{} fps", " 9.8", None), ("bed: {}", "looking for it", None)]
    sl.set_view(ui_model.StatusView(kind=kind, pill="Side 12 scanning", stats=stats, hint=hint, banner=None, auto_msg="", note=note))
    sl.show(); end = time.time() + 2.6                              # the pill and the note are held about 2 s
    while time.time() < end: app.processEvents(); time.sleep(.02)
    return sl


def whole(sl, hint):
    fm = sl.hint.fontMetrics()
    return fm.elidedText(sl.hint.text(), Qt.TextElideMode.ElideRight, sl.hint.contentsRect().width()) == hint


def test_the_texts_are_short_and_keep_the_action():
    assert no_depth.HINT_STAYS.endswith('unplug the scanner and plug it back in.') and 'in range' in no_depth.HINT_STAYS
    assert 'wait' in no_depth.HINT_WAIT
    for text in (no_depth.HINT_WAIT, no_depth.HINT_STAYS): assert text.startswith(no_depth.SHORT + '.') and len(text) <= 92


@pytest.mark.parametrize('width', [1688, 1366, 1280])
@pytest.mark.parametrize('hint', [no_depth.HINT_STAYS, no_depth.HINT_WAIT])
def test_the_hint_is_whole_while_a_side_records(app, width, hint):
    sl = line(app, width, hint, no_depth.SHORT)
    try:
        assert sl.hint.text() == hint and whole(sl, hint)
        assert not sl.note.isVisible()                             # the same words twice would take the hint's room
    finally: sl.close()


def test_a_note_that_says_something_else_is_still_shown(app):
    sl = line(app, 1688, 'Turn the part slowly.', 'Lost: turn back to where it was green')
    try: assert sl.note.isVisible() and sl.note.text() == 'Lost: turn back to where it was green'
    finally: sl.close()
    sl = line(app, 1688, 'Turn the part slowly.', no_depth.SHORT)   # another hint won the line: the chip says it
    try: assert sl.note.isVisible() and sl.note.text() == no_depth.SHORT
    finally: sl.close()
