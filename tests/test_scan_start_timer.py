"""Start button arrow: pick 10-60 s and a countdown runs before the side starts; Start or Space cancels it; Pause and a
plain Start are never delayed."""
import os
os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
os.environ['POINTYOINK_NO_DEVICE'] = '1'
import pytest
from PySide6.QtWidgets import QApplication


@pytest.fixture
def page(tmp_path, monkeypatch):
    monkeypatch.setenv('POINTYOINK_CONFIG', str(tmp_path / 'config.json'))
    app = QApplication.instance() or QApplication([])
    from app2.qt.scan_page import ScanPage
    from app2.qt.bridge import SessionBridge
    from test_round25_ui import scene_state, settle
    p = ScanPage(SessionBridge(), False); p.resize(1600, 960); p.show(); calls = []

    class Session:
        def __getattr__(self, name): return lambda *a: calls.append(name)
    p.session = Session(); p.on_state(scene_state(tmp_path)); settle(app, p)
    p.btns = dict(p.btns or {}, go=("Start side 1", "primary", True), go_action="toggle_scan")
    p.streamed = True; p.state.cam = "ok"; p.calls = calls          # frames are coming in, as from a scanner
    yield p
    p.close()


def test_plain_start_is_at_once_and_the_arrow_shows_only_for_a_start(page):
    page._apply_go(); assert page.go.timer_b.isVisible()
    assert [a.text() for a in page.go.timer_menu.actions()] == ["Start in %d s" % s for s in (10, 15, 20, 30, 45, 60)]
    page.key_space()
    assert page.calls == ['toggle_scan'] and not page.count_label.isVisible()
    page.state.recording = True; page._apply_go(); assert not page.go.timer_b.isVisible()


def test_picking_a_time_counts_down_then_starts(page, monkeypatch):
    monkeypatch.setattr(QApplication, 'beep', staticmethod(lambda: page.calls.append('beep')))
    page.go.timer_menu.actions()[0].trigger()
    assert page.calls == [] and page.count_label.isVisible() and ">10<" in page.count_label.text()
    assert page.go.title.text() == "Starting in 10 s" and not page.go.timer_b.isVisible()
    for _ in range(9): page._count_tick()
    assert ">1<" in page.count_label.text() and page.calls.count('beep') == 3 and 'toggle_scan' not in page.calls
    page._count_tick()
    assert page.calls[-1] == 'toggle_scan' and not page.count_label.isVisible() and not page._countdown.isActive()
    assert page.go.title.text() == "Start side 1" and page.go.timer_b.isVisible()


def test_second_press_cancels_and_leaving_the_page_cancels(page):
    page.start_after(30); assert page._countdown.isActive() and not page.go.timer_b.isVisible()
    page.key_space(); assert not page._countdown.isActive() and not page.count_label.isVisible() and page.calls == []
    page.go.timer_menu.actions()[4].trigger(); assert page._countdown.isActive() and ">45<" in page.count_label.text()
    page.hide(); assert not page._countdown.isActive() and page.calls == []


def test_no_countdown_while_recording(page):
    page.state.recording = True
    page.start_after(10); assert not page._countdown.isActive()
    page.key_space(); assert page.calls == ['toggle_scan']


def test_shift_space_uses_the_last_time_picked(page):
    from app2 import general_prefs
    page.key_timed(); assert page._countdown.isActive() and ">10<" in page.count_label.text()      # never picked: 10 s
    page.key_timed(); assert not page._countdown.isActive() and page.calls == []                     # again: cancel
    page.go.timer_menu.actions()[3].trigger(); page.key_space()                                  # picked 30 s, then cancelled
    assert general_prefs.get("start_timer") == 30
    page.key_timed(); assert ">30<" in page.count_label.text()


def test_shift_space_is_a_window_key():
    from app2.qt.shell import SCAN_KEYS
    assert ("Shift+Space", "key_timed") in SCAN_KEYS
