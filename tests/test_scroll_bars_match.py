# SPDX-License-Identifier: AGPL-3.0-or-later
"""Every scroll bar in every window is drawn the same gray (user, 2026-12-03: "check all scroll bars on all windows to unify
em all"). Each bar found is given something to scroll, drawn, and its handle's color read back."""
import os, re, tempfile
from pathlib import Path
os.environ["POINTYOINK_CONFIG"] = str(Path(tempfile.mkdtemp(prefix="pointyoink-bars-")) / "config.json")
os.environ["POINTYOINK_NO_DEVICE"] = "1"
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
from PySide6.QtCore import Qt
from PySide6.QtGui import QColor
from PySide6.QtWidgets import QApplication, QScrollBar
from app2.qt import theme

ROOT = Path(__file__).resolve().parent.parent


def handle_color(bar):
    """The color in the middle of the bar, with a handle that fills nearly all of it. None for a bar too small to draw."""
    vertical = bar.orientation() == Qt.Orientation.Vertical
    bar.setRange(0, 1); bar.setPageStep(10 ** 6); bar.setValue(0); bar.setProperty("emptyRange", False)
    bar.setMinimumSize(*((10, 120) if vertical else (120, 10))); bar.resize(bar.minimumSize().expandedTo(bar.size()))
    bar.style().unpolish(bar); bar.style().polish(bar)
    im = bar.grab().toImage()
    if im.width() < 6 or im.height() < 6: return None
    from collections import Counter
    seen = Counter(QColor(im.pixel(x, y)).name() for x in range(0, im.width(), 2) for y in range(0, im.height(), 2))
    seen.pop("#000000", None)                              # nothing drawn there (a bar its window keeps hidden draws nothing at all)
    if not seen: return None
    if theme.SCROLL_HANDLE in seen: return theme.SCROLL_HANDLE
    return seen.most_common(1)[0][0]


def bars_of(*tops):
    seen = []
    for top in tops:
        for bar in [top] if isinstance(top, QScrollBar) else top.findChildren(QScrollBar):
            if bar not in seen: seen.append(bar)
    return seen


def owner(bar):
    names = []; w = bar.parentWidget()
    while w is not None and len(names) < 4:
        names.append(w.objectName() or type(w).__name__); w = w.parentWidget()
    return " < ".join(names)


def test_every_scroll_bar_is_the_same_gray(tmp_path, monkeypatch):
    app = QApplication.instance() or QApplication([]); theme.install(app)
    from app2 import scanner_check as sc
    monkeypatch.setattr(sc, "usb_devices", lambda root="/sys/bus/usb/devices": [])     # no scanner is touched
    monkeypatch.setattr(sc, "video_nodes", lambda uid, root="": [])
    from app2.qt.shell import MainWindow
    from app2.qt.scanner_test import ScannerTest
    def offline(*a, **k): raise RuntimeError("no device in this test")
    win = MainWindow(offline, gl=False, projects_dir=str(tmp_path)); win.resize(1500, 950); win.show(); app.processEvents()
    extra = [ScannerTest()]
    try:
        for w in extra: w.show()
        app.processEvents()
        tops = [w for w in app.topLevelWidgets()]
        bars = bars_of(*tops)
        assert len(bars) >= 12, "found only %d scroll bars: the windows did not build" % len(bars)
        got = [(handle_color(b), owner(b)) for b in bars]
        assert sum(1 for c, _o in got if c is not None) >= 12
        wrong = sorted({(c, o) for c, o in got if c not in (None, theme.SCROLL_HANDLE)})
        assert not wrong, "scroll bars drawn in another color (wanted %s):\n%s" % (theme.SCROLL_HANDLE, "\n".join("%s  %s" % x for x in wrong))
    finally:
        for w in extra: w.close(); w.deleteLater()
        win.close(); win.deleteLater(); app.processEvents()


def test_no_file_gives_a_scroll_bar_its_own_gray():
    """A style sheet that names QScrollBar::handle must use the app's two grays, so a new window cannot drift again."""
    odd = []
    for path in sorted((ROOT / "app2").rglob("*.py")):
        for n, line in enumerate(path.read_text(errors="replace").splitlines(), 1):
            for m in re.finditer(r"QScrollBar[^{}\"']*::handle[^{}]*\{([^}]*)\}", line):
                body = m.group(1)
                if "background" in body and "transparent" not in body and theme.SCROLL_HANDLE not in body and theme.SCROLL_HOVER not in body:
                    odd.append("%s:%d  %s" % (path.relative_to(ROOT), n, m.group(0)[:90]))
    assert not odd, "\n".join(odd)


def test_the_build_pages_right_bar_sits_in_the_middle(tmp_path, monkeypatch):
    """2026-12-03: "some spacing for scroll bar still not right": the right panel's bar hugged the cards, under the corner
    of the YOLO Yoink button, with all the air on its other side. Now as much before its handle as after, and the button
    ends where the cards end."""
    app = QApplication.instance() or QApplication([]); theme.install(app)
    from app2 import scanner_check as sc
    monkeypatch.setattr(sc, "usb_devices", lambda root="/sys/bus/usb/devices": [])
    monkeypatch.setattr(sc, "video_nodes", lambda uid, root="": [])
    from app2.qt.shell import MainWindow
    from app2.qt.build_step import BuildStepPage
    from PySide6.QtCore import QPoint
    def offline(*a, **k): raise RuntimeError("no device in this test")
    win = MainWindow(offline, gl=False, projects_dir=str(tmp_path)); win.resize(1500, 950); win.show(); app.processEvents()
    p = win.findChild(BuildStepPage); p.setParent(None); p.resize(1500, 850); p.show(); app.processEvents()   # on its own, so it is laid out
    right = lambda w: w.mapTo(p.right, QPoint(0, 0)).x() + w.width()      # measured inside the right panel
    bar = p.scroll.verticalScrollBar(); cards = right(p.panels)
    handle_left = right(bar) - bar.width() + 3; handle_right = right(bar) - 3         # the theme's 3 px of air each side
    edge = p.right.width() + p.layout().contentsMargins().right()                     # where the window's edge is
    before, after = handle_left - cards, edge - handle_right
    assert before == after == 7, (before, after)
    assert right(p.onetap) == cards, (right(p.onetap), cards)
    win.close()


def test_the_project_cards_are_as_wide_as_the_row_of_buttons_under_them(tmp_path, monkeypatch):
    """2026-12-03: "so much space here tho": the list's scroll bar took a strip of its own beside the panel's margin, so the
    cards stopped 35 px short of the panel's edge. The bar sits in that margin now, with the same air on each side."""
    app = QApplication.instance() or QApplication([]); theme.install(app)
    from app2 import scanner_check as sc
    monkeypatch.setattr(sc, "usb_devices", lambda root="/sys/bus/usb/devices": [])
    monkeypatch.setattr(sc, "video_nodes", lambda uid, root="": [])
    from app2.qt.shell import MainWindow
    from PySide6.QtCore import QPoint
    from PySide6.QtWidgets import QPushButton, QScrollArea
    for i in range(12): (tmp_path / ("ProjectLive120120260000%02d" % i) / "Side1").mkdir(parents=True)
    def offline(*a, **k): raise RuntimeError("no device in this test")
    win = MainWindow(offline, gl=False, projects_dir=str(tmp_path)); win.resize(1500, 950); win.show(); app.processEvents()
    home = next(w for w in win.findChildren(object) if hasattr(w, "projects_popover")); pop = home.projects_popover
    pop.show(); pop.resize(506, 790); app.processEvents()
    span = lambda w: (w.mapTo(pop, QPoint(0, 0)).x(), w.mapTo(pop, QPoint(0, 0)).x() + w.width())
    bar = pop.findChild(QScrollArea).verticalScrollBar(); assert bar.isVisible()
    card = span(home.project_list.itemAt(0).widget()); row = home.project_buttons
    assert (span(row[0])[0], span(row[-1])[1]) == card, (span(row[0]), span(row[-1]), card)      # one row of three, as wide as the cards
    assert len({b.mapTo(pop, QPoint(0, 0)).y() for b in row}) == 1 and [b.text() for b in row] == ["Open folder…", "Import from scanner…", "Save folder"]
    for width in (506, 460):                               # 460 = the narrowest the panel gets
        pop.resize(width, 790); app.processEvents()
        for b in row: assert b.fontMetrics().horizontalAdvance(b.text()) + 16 <= b.width(), (width, b.text(), b.width())      # nothing cut off
        assert span(row[-1])[1] == span(home.project_list.itemAt(0).widget())[1]
    card = span(home.project_list.itemAt(0).widget())      # at the last width tried
    before, after = span(bar)[0] + 3 - card[1], pop.width() - (span(bar)[1] - 3)          # 3 = the bar's own air
    assert before == after == 6, (before, after)
    win.close()


def test_the_import_pages_first_card_fits_an_everyday_window_without_a_bar(tmp_path, monkeypatch):
    """2026-12-03: "if we just squish it we dont need scroll bar?": the Step 1 card needed 646 px and got about 625
    in the user's window, so it grew a bar for 20 px. It needs about 606 now; the bar stays for a really short window."""
    app = QApplication.instance() or QApplication([]); theme.install(app)
    from app2 import scanner_check as sc
    monkeypatch.setattr(sc, "usb_devices", lambda root="/sys/bus/usb/devices": [])
    monkeypatch.setattr(sc, "video_nodes", lambda uid, root="": [])
    from app2.qt.shell import MainWindow
    def offline(*a, **k): raise RuntimeError("no device in this test")
    win = MainWindow(offline, gl=False, projects_dir=str(tmp_path)); win.show(); app.processEvents()
    page = next(w for w in win.findChildren(object) if hasattr(w, "connection_scroll"))
    assert page.connection_scroll.widget().minimumSizeHint().height() <= 612
    win.close()


def test_screenshots_save_to_looks_like_the_import_one(tmp_path, monkeypatch):
    """2026-12-03: "make screenshot and screen recording save to look a bit more like the import from scanner one"."""
    app = QApplication.instance() or QApplication([]); theme.install(app)
    from app2 import scanner_check as sc
    monkeypatch.setattr(sc, "usb_devices", lambda root="/sys/bus/usb/devices": [])
    monkeypatch.setattr(sc, "video_nodes", lambda uid, root="": [])
    from app2.qt.shell import MainWindow
    from PySide6.QtWidgets import QFrame, QLabel
    def offline(*a, **k): raise RuntimeError("no device in this test")
    win = MainWindow(offline, gl=False, projects_dir=str(tmp_path)); win.show(); app.processEvents()
    page = next(w for w in win.findChildren(object) if hasattr(w, "connection_scroll"))
    for tab in (1, 2):
        page.tabs.setCurrentIndex(tab); app.processEvents(); bar = page.caps_bar
        assert [l.text() for l in bar.findChildren(QLabel) if l.objectName() == "ImportEyebrow"] == ["SAVE TO"]
        assert bar.findChild(QFrame, "ImportDest") is not None and page.caps_change.text() == "Change folder"
        assert not page.caps_dest.text().startswith(str(Path.home()))      # ~ for the home folder, as in Step 1
    win.close()
