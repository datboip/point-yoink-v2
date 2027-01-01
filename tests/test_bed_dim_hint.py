# SPDX-License-Identifier: AGPL-3.0-or-later
"""A learned bed that stays lost before Start while the IR gain is under the scanner's usual step: the page adds that
the gain may be why. Only words: no gain is changed. With the usual gain it says how to go on instead, and with no bed,
freehand, or a side recording the words are as they were.

Made-up frames with made-up times, so nothing here waits on the clock. No scanner, no GPU."""
import os, sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import test_bed_lost_before_start as lost
from test_bed_lost_before_start import Page, SEEN, GEO, STEP, LOST_FRAMES
from app2.scan.session_framing import DIM_DOTS_HINT, DIM_DOTS_AFTER_S, LOST_BED_HINT

SHORT = 'Finding the bed'
guides_back_on_the_default_scanner = lost.guides_back_on_the_default_scanner


def page(scanner='range', gain=2, **kw):
    """The framing half of a session on a scanner model at an IR gain step (a RANGE starts at 9, a MIRACO at 1)."""
    p = Page(**kw); p.model = scanner; p.gain = gain
    return p


def test_the_words():
    assert DIM_DOTS_HINT == 'Finding the bed. If the dots look dark, raise IR gain.' and DIM_DOTS_AFTER_S == 5.0


def test_a_bed_lost_for_five_seconds_at_a_low_gain_says_the_gain_may_be_why():
    p = page(); p.look(SEEN, 4); said = []
    for k in range(int(8 / STEP)):
        view, guide = p.look(None); said.append(view['hint'])
        assert view['finding_bed'] and view['rect'] is None and guide['finding_bed'] and p.gain == 2
    first = said.index(DIM_DOTS_HINT)
    assert set(said[:first]) == {SHORT} and set(said[first:]) == {DIM_DOTS_HINT}
    assert DIM_DOTS_AFTER_S < first * STEP <= DIM_DOTS_AFTER_S + 2 * STEP          # lost since the first look without it
    view, _ = p.look(SEEN)
    assert view['hint'] not in (SHORT, DIM_DOTS_HINT)
    view, _ = p.look(None)                                                         # lost again: the five seconds start again
    assert view['hint'] == SHORT


def test_a_bed_never_found_at_a_low_gain_says_it_too():
    p = page(); view, _ = p.look(None, int(4 / STEP))
    assert view['hint'] == SHORT
    view, _ = p.look(None, int(2 / STEP))
    assert view['hint'] == DIM_DOTS_HINT


def test_raising_the_gain_takes_the_words_back():
    p = page(); view, _ = p.look(None, int(7 / STEP))
    assert view['hint'] == DIM_DOTS_HINT
    p.gain = 9; view, _ = p.look(None)
    assert view['hint'] == LOST_BED_HINT


def test_at_the_usual_gain_or_over_it_the_gain_is_never_named():
    for scanner, gain in (('range', 9), ('range', 12), ('miraco', 1), ('miraco', 6), ('a scanner we do not know', 1)):
        p = page(scanner, gain)
        for k in range(LOST_FRAMES):
            view, _ = p.look(None)
            assert view['hint'] in (SHORT, LOST_BED_HINT), (scanner, gain, k)


def test_with_no_bed_freehand_or_a_side_recording_nothing_is_added():
    none = page(model=None); none._overlay_last = GEO; none.look(None, 4)
    none._overlay_last = None; none._last_framing_geo = None
    free = page(); free.bed.freehand = True; free._overlay_last = GEO; free.look(None, 4)
    free._overlay_last = None; free._last_framing_geo = None
    rec = page(); rec.look(SEEN, 4); rec.recording = True
    learning = page(); learning.bed.learning = True
    replay = page(); replay.source.kind = 'replay'
    for p in (none, free, rec, learning, replay):
        for k in range(LOST_FRAMES):
            view, _ = p.look(None)
            assert view['hint'] != DIM_DOTS_HINT, k


def test_the_words_fit_the_line_under_the_distance_bar():
    from PySide6.QtWidgets import QApplication
    from app2.qt.widgets import DistanceBar
    app = QApplication.instance() or QApplication([])
    bar = DistanceBar(); bar.resize(520, bar.sizeHint().height()); bar.frame_hint = DIM_DOTS_HINT
    bar.set_guide(dict(center_mm=634, zones=[], working_range=[100, 1000], edges=[100, 1000], counts=[1], finding_bed=True), (320, 645), (0, 1000))
    layout = bar.text_layout()
    assert layout['status'][0] == DIM_DOTS_HINT and layout['distance'][0] == SHORT          # whole, not cut off
    assert not layout['status'][1].intersects(layout['distance'][1])
    import shiboken6; bar.close(); shiboken6.delete(bar)     # here and now: with its timer running it must not go on another thread
