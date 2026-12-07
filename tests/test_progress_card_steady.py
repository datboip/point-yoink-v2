# SPDX-License-Identifier: AGPL-3.0-or-later
"""The build progress card has one size from its first moment: it opened a line short and jumped when the first numbers came in."""
import os, tempfile
from pathlib import Path
os.environ["POINTYOINK_CONFIG"] = str(Path(tempfile.mkdtemp(prefix="pointyoink-card-")) / "config.json")
os.environ["POINTYOINK_NO_DEVICE"] = "1"
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
from PySide6.QtWidgets import QApplication
from app2.qt import theme


def test_the_card_keeps_its_size_as_the_build_gets_going():
    app = QApplication.instance() or QApplication([]); theme.install(app)
    from app2.qt.build_view import BuildViewPanel
    for size in ((1500, 1000), (1000, 760)):                                # the full card, and the compact one of a small window
        vp = BuildViewPanel(False); vp.resize(*size); vp.show(); app.processEvents()
        try:
            card = vp.card; seen = []
            def at(*a, **k): card.show_state(*a, **k); vp._place(); app.processEvents(); seen.append((card.width(), card.height(), card.y()))
            at("Build", "", "", 0.0, 0.0, 0)                                 # the first moment: nothing known yet
            at("4 steps to run, 9 cached, about 1 min", "Working...", "", 0.0, 1.0, 9, overall="Step 1 of 4, about 57 s left")
            at("4 steps to run, 9 cached, about 1 min", "Line-up: matching the sides", "pair 2 of 3", 0.4, 20.0, 9, overall="Step 2 of 4, about 30 s left", doing="Line-up")
            assert len(set(seen)) == 1, seen
        finally: vp.close(); vp.deleteLater(); app.processEvents()


def test_the_coverage_line_does_not_push_the_panel_down():
    app = QApplication.instance() or QApplication([]); theme.install(app)
    from app2.qt.bridge import SessionBridge
    from app2.qt.build_step import BuildStepPage
    p = BuildStepPage(SessionBridge(), gl=False); p.resize(1400, 900); p.show(); app.processEvents()
    try:
        seen = []
        for text, shown in (("", False), ("Measuring coverage...", True), ("Coverage measured.", True), ("Coverage could not finish. Rebuild Coverage to retry.", True), ("", False)):
            p.coverage_state.setText(text); p.coverage_state.setVisible(shown); app.processEvents()
            seen.append((p.panels.mapTo(p, p.panels.rect().topLeft()).y(), p.panels.width()))
        assert len(set(seen)) == 1, seen
    finally: p.shutdown(); p.close(); p.deleteLater(); app.processEvents()


def test_the_look_buttons_keep_their_width_when_they_flip():
    app = QApplication.instance() or QApplication([]); theme.install(app)
    from app2.qt.build_view import BuildViewPanel
    vp = BuildViewPanel(True); vp.resize(1500, 1000); vp.show(); app.processEvents()
    try:
        vp.set_colours([("shaded", "Shaded"), ("scan_color", "Scan color"), ("flat", "Flat facets"), ("points", "Points"), ("quality", "Frame support")], "shaded")
        app.processEvents(); a, b = vp.colour_btn.looks; seen = []
        for _ in range(3):
            for btn in (a, b):
                btn.flip(); app.processEvents(); seen.append((a.width(), b.width(), b.x(), vp.colour_btn.overlays.x()))
        assert len(set(seen)) == 1, seen
        assert a.width() >= a.fontMetrics().horizontalAdvance("Scan color") and b.width() >= b.fontMetrics().horizontalAdvance("Flat facets")
    finally: vp.close(); vp.deleteLater(); app.processEvents()


def test_everything_along_the_bottom_of_the_view_is_on_one_level():
    app = QApplication.instance() or QApplication([]); theme.install(app)
    from app2.qt.build_view import BuildViewPanel
    vp = BuildViewPanel(True); vp.resize(1500, 1000); vp.show(); app.processEvents()
    try:
        vp.set_colours([("shaded", "Shaded"), ("scan_color", "Scan color"), ("flat", "Flat facets"), ("scan_guide", "What is left: table turns"),
                        ("scan_guide_handheld", "What is left: scanner moves"), ("quality", "Frame support")], "scan_guide")
        vp._place(); app.processEvents(); cb = vp.colour_btn
        row = [vp.home, cb.more, cb.looks[0], cb.looks[1], cb.overlays, vp.compare] + [b for b in cb.left_kind.buttons if b.isVisible()]
        assert len({(w.mapTo(vp.area, w.rect().topLeft()).y(), w.height()) for w in row}) == 1
    finally: vp.close(); vp.deleteLater(); app.processEvents()


def test_home_looks_at_the_built_model_from_its_front_right_corner(tmp_path):
    import numpy as np
    from app2.qt.build_step import HOME_CORNER, BuildStepPage
    R = HOME_CORNER
    assert np.allclose(R @ R.T, np.eye(3), atol=1e-9) and np.linalg.det(R) > 0          # a proper rotation
    back = R[2]; assert back[0] < 0 and back[1] < 0 and back[2] > 0                      # the camera sits at the cube's Right (-x), in front (-y), above (+z)
    assert abs(R[0] @ [0, 0, 1]) < 1e-9 and R[1] @ [0, 0, 1] > 0                         # up on the screen is the part's up
    class Cam: home_rotation = None
    class Page:
        gl = True; stage = "meshed"; host_root = str(tmp_path); cam = Cam()
        _home_path = BuildStepPage._home_path; _orient_path = BuildStepPage._orient_path; _orient_load = BuildStepPage._orient_load
        def _home_cams(self): return [self.cam]
    p = Page(); BuildStepPage._apply_home_view(p); assert np.allclose(p.cam.home_rotation, HOME_CORNER)      # the built model, nothing saved
    p.stage = "side"; BuildStepPage._apply_home_view(p); assert p.cam.home_rotation is None        # a side keeps the scanner's own view
    p.stage = "meshed"; (tmp_path / "home_view.json").write_text('{"R": [[0,1,0],[-1,0,0],[0,0,1]]}')
    BuildStepPage._apply_home_view(p); assert np.allclose(p.cam.home_rotation, [[0, 1, 0], [-1, 0, 0], [0, 0, 1]])   # the user's own Home wins


def test_home_uses_the_sides_the_project_named_on_the_cube(tmp_path):
    import numpy as np, types
    from app2.qt.build_step import HOME_CORNER, BuildStepPage
    a = np.radians(40.); basis = np.array([[np.cos(a), -np.sin(a), 0], [np.sin(a), np.cos(a), 0], [0, 0, 1.]])    # the user's own Front, turned 40 degrees
    class Cam: home_rotation = None
    class Page:
        gl = True; stage = "meshed"; host_root = str(tmp_path); cam = Cam()
        vp = types.SimpleNamespace(view=types.SimpleNamespace(_cube=types.SimpleNamespace(basis=basis)))
        _home_path = BuildStepPage._home_path
        def _home_cams(self): return [self.cam]
    p = Page(); BuildStepPage._apply_home_view(p)
    assert np.allclose(p.cam.home_rotation, HOME_CORNER @ basis) and not np.allclose(p.cam.home_rotation, HOME_CORNER)


def test_export_follows_the_cube_when_orient_is_not_set(tmp_path):
    import numpy as np, types
    from app2.qt.build_step import BuildStepPage
    a = np.radians(40.); basis = np.array([[np.cos(a), -np.sin(a), 0], [np.sin(a), np.cos(a), 0], [0, 0, 1.]])
    class Page:
        host_root = str(tmp_path)
        vp = types.SimpleNamespace(view=types.SimpleNamespace(_cube=types.SimpleNamespace(basis=np.eye(3))))
        _orient_path = BuildStepPage._orient_path; _orient_load = BuildStepPage._orient_load; _view_basis = BuildStepPage._view_basis
    p = Page(); assert BuildStepPage._orient_kw(p) == {}                                   # nothing named anywhere: the file as it is
    p.vp.view._cube.basis = basis
    assert np.allclose(BuildStepPage._orient_kw(p)["orient"], basis)                       # the sides on the cube
    (tmp_path / "orient.json").write_text('{"R": [[0,1,0],[-1,0,0],[0,0,1]]}')
    assert np.allclose(BuildStepPage._orient_kw(p)["orient"], [[0, 1, 0], [-1, 0, 0], [0, 0, 1]])   # Orient's own choice comes first
