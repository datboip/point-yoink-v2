# SPDX-License-Identifier: AGPL-3.0-or-later
"""A learned bed that is not found before Start: the distance bar marks no part, because none is known, and after five
seconds the page says how to go on. The words clear on the first look that finds the bed.

Made-up frames with made-up times, so nothing here waits on the clock. No scanner, no GPU."""
import os, sys, types

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import numpy as np
import pytest
import test_bed_lost_before_start as lost
from test_bed_lost_before_start import Page, SEEN, GEO, STEP, LOST_FRAMES, PART_MM, WALL_MM
from app2.scan import session_framing as words
from app2.scan.bedhook import FREEHAND

SHORT = 'Finding the bed'
KEEP = 'Finding the bed. Keep some bed dots in view, or pick Freehand.'
guides_back_on_the_default_scanner = lost.guides_back_on_the_default_scanner


def page(scanner='range', gain=9, **kw):
    """The framing half of a session on a scanner model at an IR gain step (a RANGE starts at 9)."""
    p = Page(**kw); p.model = scanner; p.gain = gain
    return p


@pytest.fixture
def app():
    from PySide6.QtWidgets import QApplication
    from app2.qt import theme
    a = QApplication.instance() or QApplication([]); theme.install(a)
    return a


def bar_with(guide):
    from app2.qt.widgets import DistanceBar
    bar = DistanceBar(); bar.resize(600, bar.sizeHint().height()); bar.set_guide(guide, (320, 645), (0, 1000))
    return bar


def gone(widget):
    """Take a widget down here and now: one left to Python with a timer running may go on another thread, which Qt cannot take."""
    import shiboken6
    widget.close(); shiboken6.delete(widget)


def marker_at(bar, mm):
    """Is the part marker (the solid triangle over the bands) painted at this distance?"""
    from app2.qt.theme import qc
    layout = bar.text_layout(); line = layout['line']; image = bar.grab().toImage(); k = image.devicePixelRatio()
    return image.pixelColor(int(layout['x'](mm) * k), int((line + line / 9) * k)).rgb() == qc('ink').rgb()


# ---------------------------------------------------------------------------------------------------- the part marker
def test_no_part_is_marked_while_the_bed_is_being_found(app):
    p = page(); view, guide = p.look(SEEN, 4)
    bar = bar_with(guide); assert marker_at(bar, guide['center_mm']); gone(bar)
    for k in range(LOST_FRAMES):
        view, guide = p.look(None)
        assert guide['finding_bed'] and guide['center_mm'] is None and view['depth_mm'] is None, k
        assert 'distance' not in guide['label'] and sum(guide['counts']) > 0 and guide['zones'], k   # the bars and bands stay
    bar = bar_with(guide)
    assert not marker_at(bar, WALL_MM) and not marker_at(bar, PART_MM)
    assert bar.text_layout()['distance'][0] == SHORT and bar.histogram_slots(50).sum() > 0; gone(bar)
    view, guide = p.look(SEEN); bar = bar_with(guide)       # the bed is back: so is the marker, on that frame
    assert abs(guide['center_mm'] - PART_MM) < 3 and marker_at(bar, guide['center_mm']); gone(bar)


def test_what_was_in_view_without_the_bed_is_never_the_last_seen_part(monkeypatch):
    p = page(); p.look(SEEN, 4); p.look(None, 4)
    monkeypatch.setattr(lost, 'DEPTH', np.zeros_like(lost.DEPTH)); _, guide = p.look(SEEN)
    assert guide['center_source'] == 'last part' and abs(guide['center_mm'] - PART_MM) < 3


def test_the_advice_is_about_the_part_again_when_the_bed_is_back(app):
    from app2.scan.range_guide import distance_action
    p = page(); _, lost_guide = p.look(None, 4); _, back = p.look(SEEN)
    bar = bar_with(lost_guide); bar.set_guide(back, (320, 645), (0, 1000))
    assert bar.text_layout()['distance'][0] == 'Part %.0f mm: %s' % (back['center_mm'], distance_action(back)); gone(bar)


# ---------------------------------------------------------------------------------------------------- the way out
def test_the_words_name_the_choice_in_the_bed_list():
    assert words.LOST_BED_HINT == KEEP and FREEHAND.startswith('Freehand ')


@pytest.mark.parametrize('first', (SEEN, None))
def test_a_bed_lost_for_five_seconds_says_how_to_go_on(first):
    p = page(); p.look(first, 4 if first else 1); said = [SHORT] if first is None else []
    for k in range(int(8 / STEP)):
        view, guide = p.look(None); said.append(view['hint'])
        assert view['finding_bed'] and view['rect'] is None and guide['finding_bed'] and p.gain == 9
    at = said.index(KEEP)
    assert set(said[:at]) == {SHORT} and set(said[at:]) == {KEEP}
    assert words.DIM_DOTS_AFTER_S < at * STEP <= words.DIM_DOTS_AFTER_S + 2 * STEP
    view, _ = p.look(SEEN); assert view['hint'] not in (SHORT, KEEP)            # the first look that finds it
    view, _ = p.look(None); assert view['hint'] == SHORT                        # lost again: the five seconds start again


def test_a_low_gain_is_said_first():
    p = page(gain=2); view, _ = p.look(None, int(7 / STEP)); assert view['hint'] == words.DIM_DOTS_HINT
    p.gain = 9; view, _ = p.look(None); assert view['hint'] == KEEP
    p.gain = 2; view, _ = p.look(None); assert view['hint'] == words.DIM_DOTS_HINT


def test_nothing_is_added_with_no_bed_freehand_learning_recording_or_a_replay():
    none = page(model=None); free = page(); free.bed.freehand = True
    rec = page(); rec.look(SEEN, 4); rec.recording = True
    learning = page(); learning.bed.learning = True
    replay = page(); replay.source.kind = 'replay'
    for name, p in dict(none=none, free=free, rec=rec, learning=learning, replay=replay).items():
        for k in range(LOST_FRAMES):
            view, _ = p.look(None); assert view['hint'] not in (KEEP, words.DIM_DOTS_HINT), (name, k)


def test_picking_freehand_or_pressing_start_takes_the_words_away():
    for change in (lambda p: setattr(p.bed, 'freehand', True), lambda p: setattr(p, 'recording', True)):
        p = page(); view, _ = p.look(None, int(7 / STEP)); assert view['hint'] == KEEP
        change(p); view, _ = p.look(None); assert view['hint'] != KEEP


def test_a_view_that_would_pass_for_a_framed_part_still_says_it(monkeypatch):
    """A part over all the dots, alone in the middle of the picture: the page leaves the hint out for a framed part."""
    alone = np.zeros_like(lost.DEPTH); alone[120:280, 220:420] = 4500; monkeypatch.setattr(lost, 'DEPTH', alone)
    p = page(); view, _ = p.look(None, int(7 / STEP))
    assert view['hint'] == KEEP and view['state'] != 'framed'
    free = page(); free.bed.freehand = True; view, _ = free.look(None, int(7 / STEP)); assert view['state'] == 'framed'


@pytest.mark.parametrize('tall', (False, True))
@pytest.mark.parametrize('hint', (KEEP, words.DIM_DOTS_HINT))
def test_the_words_are_painted_whole_at_1280(app, tmp_path, tall, hint):
    from PySide6.QtGui import QFontMetrics
    from app2.qt.bridge import SessionBridge
    from app2.qt.scan_page import ScanPage
    from test_app2_workflow_fixes import state
    p = page(); view, guide = p.look(None, 4); view = dict(view, hint=hint)
    s = ScanPage(SessionBridge(), False); s.tall_pictures = tall; s.resize(1280, 800); s.show()
    try:
        s.on_state(state(str(tmp_path), scan_mode='near', range_guide=guide, framing=view)); s.relayout(1280, 800)
        for _ in range(6): app.processEvents()
        bar = s.distance_bar; layout = bar.text_layout(); fm = QFontMetrics(bar.font())
        assert bar.isVisible() and layout['status'][0] == hint and layout['distance'][0] == SHORT
        # the mark before the words takes a line's height and a half, the end half of one
        assert fm.horizontalAdvance(hint) <= layout['status'][1].width() - 2 * fm.lineSpacing()
    finally: gone(s); app.processEvents()
