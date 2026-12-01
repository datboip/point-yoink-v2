# SPDX-License-Identifier: AGPL-3.0-or-later
"""While a side records, the pill says "Side N scanning" and the reason tracking is not plain sits in its own badge;
a frame or two of lost tracking does not flip the pill's color or words at once (user, 2026-11-28)."""
import types
import pytest
from app2.scan import ui_model


def _state(**kw):
    base = dict(picked=1, cam=None, slow=False, building=False, recording=True, picked_touch=False, lost_display=False,
                stream_warning=None, source_label="RANGE")
    base.update(kw); return types.SimpleNamespace(**base)


def _view(s, last, monkeypatch):
    monkeypatch.setattr(ui_model, "buttons", lambda s: {"hint": ""})
    return ui_model.status_view(s, last, (10, 9, 1), 9.5, "", "")


def test_pill_words_stay_the_same_and_the_reason_moves_to_the_note(monkeypatch):
    ok = _view(_state(), dict(ok=True, hinted=True, fit=1.0, rmse=.8), monkeypatch)
    lost = _view(_state(), dict(ok=False), monkeypatch)
    settle = _view(_state(lost_display=True), dict(ok=True, fit=1.0, rmse=.8), monkeypatch)
    assert ok.pill == lost.pill == settle.pill == "Side 1 scanning"
    assert ok.note == "" and "turn back" in lost.note and settle.note == "Tracking is settling"
    assert (ok.kind, lost.kind, settle.kind) == ("tracking", "lost", "lost")
    paused = _view(_state(recording=False), dict(ok=True), monkeypatch)
    assert paused.pill == "Side 1 paused" and paused.note == ""


def test_status_line_holds_the_pill_through_a_short_dip(qtbot=None):
    pytest.importorskip("PySide6")
    from PySide6.QtWidgets import QApplication
    app = QApplication.instance() or QApplication([])
    from app2.qt.widgets import StatusLine
    line = StatusLine()
    v = lambda kind, note: ui_model.StatusView(kind=kind, pill="Side 1 scanning", stats=[], hint="", banner=None, auto_msg="", note=note)
    line.set_view(v("tracking", "")); first = line.pill.styleSheet()
    line.set_view(v("lost", "Lost: turn back to where it was green"))      # one lost frame
    assert line.pill.styleSheet() == first and not line.note.isVisibleTo(line)   # still green, no badge yet
    line.set_view(v("noframes", ""))                                       # not a tracking dip: at once
    assert line.pill.styleSheet() != first
    line.close()


def test_the_note_comes_after_the_numbers_so_they_do_not_move():
    from PySide6.QtWidgets import QApplication
    QApplication.instance() or QApplication([])
    from app2.qt.widgets import StatusLine
    line = StatusLine(); lay = line.layout()
    order = [lay.itemAt(i).widget() for i in range(lay.count())]
    assert order.index(line.pill) < order.index(line.stats) < order.index(line.note) < order.index(line.hint)
    line.close()


def test_gain_goes_to_the_scanner_once_at_the_end_of_a_drag():
    from PySide6.QtWidgets import QApplication
    QApplication.instance() or QApplication([])
    from app2.qt.widgets import Controls
    c = Controls(); sent = []; c.gain_changed.connect(sent.append)
    for v in (4, 5, 6, 7): c.gain.changed.emit([v])               # dragging: the number follows, nothing is sent
    assert sent == [] and c.gain_row.value.text() == "7"
    c.gain.released.emit([7]); assert sent == [7]
    c.close()


def test_distance_key_is_one_slim_line_on_a_normal_view():
    from PySide6.QtWidgets import QApplication
    QApplication.instance() or QApplication([])
    from PySide6.QtGui import QFontMetrics
    from app2.qt.capture_key import layout
    from app2.qt.theme import ui_font
    line = QFontMetrics(ui_font()).lineSpacing()
    box, entries = layout(900, 600)
    assert box.height() <= 2.1 * line and len({round(r.top()) for _, _, r in entries}) == 1    # one row
    assert box.width() < 900 * 0.8                                                                  # not across the whole view
    narrow, rows = layout(220, 600)
    assert len({round(r.top()) for _, _, r in rows}) > 1                                            # still wraps when it must
