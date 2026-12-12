"""Projects > Organize sides: tick sides, copy them into a new project; the open project can't be touched."""
import os, tempfile
from pathlib import Path
os.environ.setdefault("POINTYOINK_CONFIG", str(Path(tempfile.mkdtemp(prefix="pointyoink-orgwin-")) / "config.json"))
os.environ.setdefault("POINTYOINK_NO_DEVICE", "1")
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
import time
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QApplication
from app2.qt import theme
from app2.qt.organize_sides import OrganizeSides
from app2.project_preview import project_name
from app2.scan import fmt
from tests.test_side_moves import side


def wait(app, cond, secs=10):
    end = time.monotonic() + secs
    while not cond() and time.monotonic() < end: app.processEvents(); time.sleep(.02)
    return cond()


def kids(d):
    return list(d.tiles)


def test_copy_two_sides_into_a_new_project(tmp_path):
    app = QApplication.instance() or QApplication([]); theme.install(app)
    a = tmp_path / "ProjectLive01012026000000"; b = tmp_path / "ProjectLive02012026000000"; c = tmp_path / "ProjectLive03012026000000"
    side(a, "01012026000001"); side(b, "02012026000001"); side(c, "03012026000001")
    d = OrganizeSides(str(tmp_path), busy=[str(c)]); d.show(); app.processEvents()
    rows = kids(d)
    assert len(rows) == 3
    open_one = [t for t in rows if str(c) in t.row["path"]][0]
    assert not open_one.usable                                                  # the open project's side can't be picked
    assert all(d.target.itemData(i) != str(c) for i in range(d.target.count()))  # nor be the target
    assert not d.go_b.isEnabled()
    from PySide6.QtTest import QTest
    for t in rows:
        if t.usable: QTest.mouseClick(t, Qt.MouseButton.LeftButton)            # a click anywhere on the tile picks it
    app.processEvents()
    assert d.go_b.text() == "Copy 2 sides" and d.go_b.isEnabled()
    from app2.qt.ui_lint import problems
    assert problems(d) == []
    d.name.setText("Two halves"); d.run()
    assert wait(app, lambda: d.worker is None and getattr(d, "last_target", None))
    dest = Path(d.last_target)
    assert project_name(dest) == "Two halves" and len(fmt.saved_sides(str(dest))) == 2
    assert (a / "data" / "01012026000001").is_dir()                            # copied, not moved
    d.close()


def test_it_slides_in_beside_the_project_list_and_done_closes_it(tmp_path):
    app = QApplication.instance() or QApplication([]); theme.install(app)
    from app2.qt.workspace_home import WorkspaceHome
    a = tmp_path / "ProjectLive01012026000000"; side(a, "01012026000001")
    home = WorkspaceHome(str(tmp_path)); home.resize(1600, 900); home.show(); app.processEvents()
    home.toggle_projects_popover(); app.processEvents()
    home.sort_b.click(); app.processEvents()
    p = home.org_panel
    assert p.isVisible() and p.parent() is home and home.sort_b.isChecked() and home.sort_b.text().startswith("‹")
    assert p.geometry().left() == home.projects_popover.geometry().right() + 1 and p.geometry().right() == home.width() - 1
    from app2.qt.ui_lint import problems
    assert problems(p) == []
    home.sort_b.click(); app.processEvents()
    assert not p.isVisible() and home.projects_popover.isVisible()           # the button again: back to the list
    assert not home.sort_b.isChecked() and home.sort_b.text().endswith("›")
    home.sort_b.click(); app.processEvents(); assert home.org_panel.isVisible()
    home.toggle_projects_popover(); app.processEvents()
    assert not home.org_panel.isVisible()                                      # closing the list closes it too
    home.close()


def test_picking_a_project_offers_to_rename_it(tmp_path):
    app = QApplication.instance() or QApplication([]); theme.install(app)
    from app2.project_preview import rename_project
    a = tmp_path / "ProjectLive01012026000000"; b = tmp_path / "ProjectLive02012026000000"
    side(a, "01012026000001"); side(b, "02012026000001"); rename_project(b, "Old name")
    d = OrganizeSides(str(tmp_path)); d.show(); app.processEvents()
    assert d.name_label.text() == "Name" and d.name.text() == ""
    d.target.setCurrentIndex(d.target.findData(str(b))); app.processEvents()
    assert d.name_label.text() == "Rename" and d.name.text() == "Old name"
    d.target.setCurrentIndex(d.target.findData(str(a))); app.processEvents()
    assert d.name.text().startswith("Scan · ") and d.name_note.isVisible()  # never named: the name its card shows, and says so
    assert "not named" in d.target.currentText()
    d.target.setCurrentIndex(d.target.findData(str(b))); app.processEvents()
    assert not d.name_note.isVisible()
    h0 = d.name.parentWidget().height()
    [t for t in d.tiles if str(a) in t.row["path"]][0].tick.setChecked(True)
    d.name.setText("New name"); d.run()
    assert wait(app, lambda: d.worker is None and getattr(d, "last_target", None))
    assert project_name(b) == "New name" and len(fmt.saved_sides(str(b))) == 2
    d.target.setCurrentIndex(0); [app.processEvents() for _ in range(5)]
    assert d.bar.isHidden(), d.note.text()
    assert d.name.parentWidget().height() == h0, (d.note.text(), d.name.parentWidget().height(), h0)
    d.close()


def test_scroll_bar_spacing_matches_the_project_list(tmp_path):
    # part of the scroll bar unification (user 2026-12-12): 6 px of air both sides of the handle, cards as wide as the box under them
    app = QApplication.instance() or QApplication([]); theme.install(app)
    from PySide6.QtCore import QPoint
    for i in range(6): side(tmp_path / ("ProjectLive0101202600000%d" % i), "0101202600010%d" % i)
    d = OrganizeSides(str(tmp_path)); d.resize(900, 500); d.show(); [app.processEvents() for _ in range(3)]
    sb = d.scroll.verticalScrollBar(); assert sb.isVisible()
    span = lambda w: (w.mapTo(d, QPoint(0, 0)).x(), w.mapTo(d, QPoint(0, 0)).x() + w.width())
    card = span(d.cards.itemAt(0).widget()); foot = span(d.go_b.parentWidget())
    assert card == foot, (card, foot)
    assert span(sb)[0] + 3 - card[1] == d.width() - (span(sb)[1] - 3) == 6
    d.close()
