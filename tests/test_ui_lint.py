# SPDX-License-Identifier: AGPL-3.0-or-later
"""2.0.8: cut-off and overlapping text is found by the tests, not by the user."""
import pytest
from PySide6.QtWidgets import QApplication, QLabel, QPushButton, QWidget


@pytest.fixture
def app():
    a = QApplication.instance() or QApplication([])
    from app2.qt import theme
    # set only when it differs: setting the same sheet again re-polished every widget earlier test files left alive
    # (about 170 s per test in the full run, 3 s alone)
    want = theme.qss() + theme.INPUT_QSS
    if a.styleSheet() != want: a.setStyleSheet(want)
    return a


def test_it_catches_text_cut_at_the_bottom(app):
    # the help card before 2026-12-01: a fixed 72 px for a text that needed more
    from app2.qt.ui_lint import problems
    w = QWidget(); w.resize(400, 300)
    l = QLabel("How far is the scanner? Up close (the MIRACO's Near mode): close for fine detail. Distance scan (its Far mode): "
               "farther back so a bigger part fits. The app checks that the camera matches your pick.", w)
    l.setWordWrap(True); l.setGeometry(10, 10, 316, 40); w.show(); app.processEvents()
    assert any("cut off at the bottom" in p for p in problems(w))


def test_it_catches_a_squeezed_button_and_overlapping_text(app):
    from app2.qt.ui_lint import problems
    w = QWidget(); w.resize(400, 200)
    b = QPushButton("Make watertight and rebuild", w); b.setGeometry(10, 10, 60, 30)
    a = QLabel("Not closed: 18,944 open edges", w); a.setGeometry(10, 60, 300, 20)
    c = QLabel("Watertight in Meshed closes it", w); c.setGeometry(100, 62, 250, 20)
    w.show(); app.processEvents()
    found = problems(w)
    assert any("button text cut off" in p for p in found) and any("overlap" in p for p in found)


def test_a_tidy_window_has_no_problems(app):
    from app2.qt.ui_lint import problems
    w = QWidget(); w.resize(400, 200); QLabel("Short", w).setGeometry(10, 10, 200, 24); w.show(); app.processEvents()
    assert problems(w) == []


@pytest.mark.parametrize("mode", [False, True])
def test_yolo_shows_no_cut_or_overlapping_text(app, mode):
    from app2.qt.ui_lint import problems
    from app2.qt.onetap import OneTapDialog
    parent = QWidget(); parent.resize(1400, 1000); parent.show()
    d = OneTapDialog(parent); d.fix_size(); d.show(); d.set_mode(mode); app.processEvents()
    assert problems(d) == []


def test_export_sheet_shows_no_cut_or_overlapping_text(app):
    from app2.qt.ui_lint import problems
    from app2.qt.export_sheet import ExportDialog
    parent = QWidget(); parent.resize(1400, 1000); parent.show()
    e = ExportDialog(parent); e.show(); app.processEvents()
    assert problems(e) == []


def test_every_help_card_fits_its_text(app):
    from app2.qt.ui_lint import problems
    from app2.qt.help_text import HELP, HelpButton
    parent = QWidget(); parent.resize(1280, 800); parent.show()
    for title in HELP:
        b = HelpButton(title, parent=parent); b.open_help(); app.processEvents()
        card = parent._help_card
        assert problems(card) == [], title
        card.hide()


def test_scanner_test_window_shows_no_cut_or_overlapping_text(app):
    # it is the window forum users run first; its "what happens next" lines were cut ("checked by itself, abo")
    from app2.qt.ui_lint import problems
    from app2.qt.scanner_test import ScannerTest
    parent = QWidget(); parent.resize(1600, 1000); parent.show()
    t = ScannerTest(parent); t.show(); app.processEvents(); app.processEvents()
    try: assert problems(t) == []
    finally: t.close()


@pytest.mark.parametrize("tile", ["SCANNER", "CPU", "GPU", "RAM"])
def test_details_windows_show_no_cut_or_overlapping_text(app, tile):
    # Save limits sat half hidden under the scroll edge, behind Close
    from app2.qt.ui_lint import problems
    from app2.qt.resource_panel import ResourcePanel
    parent = QWidget(); parent.resize(1600, 1000); parent.show()
    g = ResourcePanel(tile, parent); g.show(); app.processEvents()
    try: assert problems(g) == []
    finally: g.timer.stop(); g.close()


def _projects_list(tmp_path, width):
    from app2.qt.workspace_home import WorkspaceHome
    for n in ("ProjectLive09272026222108", "Project11142026060737"): (tmp_path / n / "data" / "side1").mkdir(parents=True)
    (tmp_path / "Project11142026060737" / ".pointyoink-models-only").touch()
    (tmp_path / "A folder with a long name that is not a project at all").mkdir(); (tmp_path / "Project09102026101010").mkdir()
    home = WorkspaceHome(str(tmp_path)); home.resize(width, 800); home.show()
    home.set_active_project(str(tmp_path / "ProjectLive09272026222108")); home.refresh_projects(); home.projects_dropdown.click()
    return home


@pytest.mark.parametrize("width", [1100, 1688, 2400])
def test_projects_list_shows_no_cut_or_overlapping_text(app, tmp_path, width):
    # the Open button sat under the scroll bar; 2.0.8 adds the Open now tag, Close, the "why not" line and Other folders here
    from app2.qt.ui_lint import problems
    from PySide6.QtWidgets import QToolButton
    home = _projects_list(tmp_path, width); app.processEvents(); app.processEvents()
    try:
        assert problems(home.projects_popover) == []
        for ask in home.projects_popover.findChildren(QToolButton, "WorkspaceProjectTrash"): ask.click()     # every question open at once
        app.processEvents(); app.processEvents()
        assert problems(home.projects_popover) == []
    finally: home.close()


@pytest.mark.parametrize("sides", [1, 3])
def test_models_page_shows_no_cut_or_overlapping_text(app, tmp_path, sides):
    from app2.qt.ui_lint import problems
    from app2.qt.imported_models import ImportedModelsPage
    from app2.imported_projects import imported_project
    mesh = (b"ply\nformat ascii 1.0\nelement vertex 3\nproperty float x\nproperty float y\nproperty float z\n"
            b"element face 1\nproperty list uchar int vertex_indices\nend_header\n0 0 0\n10 0 0\n0 10 0\n3 0 1 2\n")
    p = tmp_path / "Project11142026060737"
    for i in range(sides): d = p / "data" / ("1114202606073%d" % i); d.mkdir(parents=True); (d / "fuse_mesh.ply").write_bytes(mesh)
    (p / ".pointyoink-home.json").write_text('{"name": "Car dashboard on turntable (Range, dusty)"}')
    page = ImportedModelsPage(gl=False); page.resize(1280, 760); page.show()
    page.open_project(str(p), imported_project(p)[1]); app.processEvents(); app.processEvents()
    try: assert problems(page.left) == [] and problems(page.right) == []
    finally: page.shutdown(); page.close()
