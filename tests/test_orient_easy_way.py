"""The quick way to set which way is up: the first-open question ("Which way is up?", Looks right / Change it, with
"Don't ask again"), and the small card it opens in the Build view (Set as Front, Set as Top, Done). Front and Top set
there turn the exported file and the cube's sides together."""
import json
import os

import numpy as np
import pytest
from PySide6.QtCore import QPoint, Qt
from PySide6.QtWidgets import QApplication, QCheckBox

from app2 import general_prefs
from app2.builder.orient_math import facing_rotation, front_rotation, top_rotation, up_front_rotation
from app2.qt import build_words as W
from app2.qt.navcube import look_at_face, preset
from app2.view_orientation import load_orientation, orientation_prompt_pending
from test_app2_mesh_edit_flow import workspace  # noqa: F401  (the fixture)


@pytest.fixture(autouse=True)
def own_config(tmp_path, monkeypatch):
    monkeypatch.setenv("POINTYOINK_CONFIG", str(tmp_path / "cfg" / "config.json"))


def ask(page, root):
    page.host_root = str(root); page._orientation_prompt_ready = True
    page._maybe_prompt_orientation(); return getattr(page, "_orientation_prompt", None)


def press(prompt, text, never=False):
    if never: prompt.checkBox().setChecked(True)
    next(b for b in prompt.buttons() if b.text() == text).click(); QApplication.processEvents()


def change_it(page, engine):
    press(ask(page, engine.p.root), "Change it"); return page._orient_easy


def look(page, direction, up=(0, 0, 1)):
    """Point the camera along `direction` (world), with `up` toward the top of the picture."""
    f = np.asarray(direction, float); f /= np.linalg.norm(f)
    r = np.cross(f, np.asarray(up, float)); r /= np.linalg.norm(r); u = np.cross(r, f)
    V = np.eye(4); V[:3, :3] = np.stack((r, u, -f)); page.vp.view.cam.view = V


def looking(page):
    """The way the camera looks, in the model's own axes (the view shows the model turned by the saved orientation)."""
    R = page._orient_load(); R = np.eye(3) if R is None else R
    return R.T @ -np.asarray(page.vp.view.cam.view, float)[2, :3]


def saved(page):
    with open(os.path.join(page.host_root, "orient.json")) as f: return np.asarray(json.load(f)["R"], float)


def cube(page): return page.vp.view.nav_cube


def test_prompt_wording_buttons_and_check_box(workspace):
    page, engine, _ = workspace
    prompt = ask(page, engine.p.root)
    assert prompt.windowTitle() == "Which way is up?" and prompt.text() == "Which way is up?"
    assert prompt.informativeText() == ("The model is shown the way it was scanned: the bed is the bottom, and where the scanner "
                                        "started is the front. If that looks right, you are done.")
    assert sorted(b.text() for b in prompt.buttons()) == ["Change it", "Looks right"]
    assert isinstance(prompt.checkBox(), QCheckBox) and prompt.checkBox().text() == "Don't ask again" and not prompt.checkBox().isChecked()
    assert prompt.defaultButton().text() == "Looks right" and prompt.escapeButton().text() == "Looks right"
    for text in (prompt.text(), prompt.informativeText()): assert chr(8212) not in text and "Orient" not in text


def test_looks_right_closes_and_opens_nothing(workspace):
    page, engine, _ = workspace
    opened = []; pick = page._pick_stage; page._pick_stage = lambda sid: (opened.append(sid), pick(sid))
    press(ask(page, engine.p.root), "Looks right")
    assert page._orientation_prompt is None and not orientation_prompt_pending(engine.p.root)
    assert opened == [] and getattr(page, "_orient_easy", None) is None and not page._orient_on()
    assert not os.path.exists(os.path.join(engine.p.root, "orient.json"))
    assert general_prefs.get("orientation_prompt")                       # no tick: other projects still ask


def test_change_it_opens_the_card_and_not_the_three_spot_tool(workspace):
    page, engine, _ = workspace
    opened = []; pick = page._pick_stage; page._pick_stage = lambda sid: (opened.append(sid), pick(sid))
    page.resize(1300, 860); page.show(); QApplication.processEvents()
    panel = change_it(page, engine)
    assert panel.isVisible() and opened == [] and not page._orient_on() and page.stage == "meshed"
    assert page.vp.view.tool == "orbit" and page.vp.view.cursor().shape() != Qt.CursorShape.CrossCursor     # the model can be turned
    assert panel.parentWidget() is page.vp.area and not panel.isWindow() and not panel.isModal()
    assert panel.text.text() == ("Turn the model until you are looking at its front, then press Set as Front. "
                                 "For the top, look down on it and press Set as Top.")
    assert panel.later.text() == "Any time later: right-click the cube in the corner while the finished model is shown."
    assert [b.text() for b in (panel.front_b, panel.top_b, panel.done_b)] == ["Set as Front", "Set as Top", "Done"]
    assert panel.state.isHidden() and not orientation_prompt_pending(engine.p.root)
    # inside the view, clear of the cube and of the middle of the view where the model is drawn
    area = page.vp.area.rect(); box = panel.geometry()
    assert area.contains(box) and not box.contains(area.center())
    from app2.qt.ui_lint import problems
    assert [p for p in problems(page) if "Set as" in str(p) or "Turn the model" in str(p) or "Any time" in str(p)] == []


def test_set_as_front_turns_the_export_and_the_cube_together(workspace):
    page, engine, _ = workspace
    panel = change_it(page, engine)
    look(page, [1, 0, -0.3])                                # at the model's +x side, a little from above
    toward = looking(page); level = np.array([1.0, 0, 0])
    panel.front_b.click(); QApplication.processEvents()
    R = saved(page)
    assert np.allclose(R @ level, [0, 1, 0], atol=1e-6)     # the export: that side is its front (the viewer looks along +y)
    assert np.allclose(R @ [0, 0, 1], [0, 0, 1], atol=1e-6) # up stays up
    assert np.allclose(page._orient_kw()["orient"], R) and np.allclose(cube(page).basis, np.eye(3))
    assert np.allclose(looking(page), toward, atol=1e-6)    # the picture did not jump: the camera went with the model
    # the cube's Front is the export's front: its Front face looks along the same side of the model
    look_at_face(page.vp.view.cam, "front", cube(page).basis)
    assert np.allclose(looking(page), level, atol=1e-6)
    assert np.allclose(R @ looking(page), [0, 1, 0], atol=1e-6)
    assert not panel.isHidden() and not panel.state.isHidden() and panel.state.text() == "Front set. Exports come out this way."


def test_set_as_front_from_a_steep_view_brings_that_side_to_the_front(workspace):
    """The part lies on its back: its front faces up, and the user looks down on it."""
    page, engine, _ = workspace
    panel = change_it(page, engine)
    look(page, [0, 0.2, -1], [0, 1, 0]); toward = looking(page)
    panel.front_b.click(); QApplication.processEvents()
    R = saved(page)
    assert np.allclose(R @ toward, [0, 1, 0], atol=1e-6) and np.isclose(np.linalg.det(R), 1.0)
    look_at_face(page.vp.view.cam, "front", cube(page).basis); assert np.allclose(looking(page), toward, atol=1e-6)


def test_set_as_top_turns_the_export_and_the_cube_together(workspace):
    page, engine, _ = workspace
    panel = change_it(page, engine)
    look(page, [0, 1, 0])                                   # at the model's -y side: that side becomes the top
    panel.top_b.click(); QApplication.processEvents()
    R = saved(page)
    assert np.allclose(R @ [0, -1, 0], [0, 0, 1], atol=1e-6)            # the export's up axis is the side that faced the camera
    assert np.allclose(page._orient_kw()["orient"], R) and np.allclose(cube(page).basis, np.eye(3))
    look_at_face(page.vp.view.cam, "top", cube(page).basis)
    assert np.allclose(looking(page), [0, 1, 0], atol=1e-6)            # the cube's Top looks down on that same side
    assert not panel.isHidden() and panel.state.text() == "Top set. Exports come out this way."


@pytest.mark.parametrize("order", [("front", "top"), ("top", "front")])
def test_front_and_top_in_either_order(workspace, order):
    """The part's top is its +x side and its front is its -z side (it lay on its back when it was scanned)."""
    page, engine, _ = workspace
    panel = change_it(page, engine)
    def at(direction_in_model, up_in_model):
        R = page._orient_load(); R = np.eye(3) if R is None else R
        look(page, R @ np.asarray(direction_in_model, float), R @ np.asarray(up_in_model, float))
    for which in order:
        if which == "top": at([-1, 0, 0], [0, 0, -1]); panel.top_b.click()
        else: at([0, 0, 1], [1, 0, 0]); panel.front_b.click()
        QApplication.processEvents()
    R = saved(page)
    assert np.allclose(R @ [1, 0, 0], [0, 0, 1], atol=1e-6)             # up
    assert np.allclose(R @ [0, 0, 1], [0, 1, 0], atol=1e-6)             # looking at the front is looking along +y
    assert np.isclose(np.linalg.det(R), 1.0) and np.allclose(cube(page).basis, np.eye(3))
    look_at_face(page.vp.view.cam, "top", cube(page).basis); assert np.allclose(looking(page), [-1, 0, 0], atol=1e-6)
    look_at_face(page.vp.view.cam, "front", cube(page).basis); assert np.allclose(looking(page), [0, 0, 1], atol=1e-6)
    assert not panel.isHidden() and panel.state.text() == "Front and Top set. Exports come out this way."


def test_sides_named_on_the_cube_before_are_kept_and_folded_in(workspace):
    """The cube had its own Front and Top (a basis), no saved orientation: Set as Front turns about the cube's Top."""
    page, engine, _ = workspace
    B = preset("right").T @ preset("top")                    # some proper rotation
    for pane in (page.vp.main, page.vp.before): pane.view.nav_cube.set_basis(B)
    assert np.allclose(page._orient_kw()["orient"], B)       # before: the export already follows the cube
    panel = change_it(page, engine)
    up_model = B.T @ [0, 0, 1]; side = B.T @ [1, 0, 0]       # the cube's Top and Right, as directions of the model
    look(page, side, up_model); panel.front_b.click(); QApplication.processEvents()
    R = saved(page)
    assert np.allclose(R @ up_model, [0, 0, 1], atol=1e-6) and np.allclose(R @ side, [0, 1, 0], atol=1e-6)
    assert np.allclose(cube(page).basis, np.eye(3)) and np.allclose(page.vp.before.view.nav_cube.basis, np.eye(3))
    assert np.allclose(load_orientation(engine.p.root), np.eye(3))      # saved with the project too
    assert np.allclose(page._orient_kw()["orient"], R)


def test_cube_menu_after_the_card_turns_the_export_too(workspace):
    page, engine, _ = workspace
    panel = change_it(page, engine)
    look(page, [1, 0, 0]); panel.front_b.click(); QApplication.processEvents()
    R0 = saved(page)
    # the window's part: it hears the cube and asks the page what the cube keeps
    heard = []; cube(page).basis_changed.connect(lambda basis: heard.append(page.cube_sides_set(basis)))
    look(page, [0, 1, 0]); toward = looking(page)
    cube(page).set_reference("top"); QApplication.processEvents()        # right-click the cube: Set this view as Top
    R = saved(page)
    assert not np.allclose(R, R0) and np.allclose(R @ -toward, [0, 0, 1], atol=1e-6)
    assert np.allclose(cube(page).basis, np.eye(3)) and np.allclose(heard[-1], np.eye(3))
    assert np.allclose(page._orient_kw()["orient"], R)


def test_cube_menu_without_a_saved_orientation_is_left_alone(workspace):
    page, engine, _ = workspace
    page.host_root = engine.p.root
    B = preset("right").T @ preset("front")
    assert np.allclose(page.cube_sides_set(B), B) and not os.path.exists(os.path.join(engine.p.root, "orient.json"))


def test_done_closes_the_card(workspace):
    page, engine, _ = workspace
    panel = change_it(page, engine); panel.done_b.click(); QApplication.processEvents()
    assert panel.isHidden() and page.vp.view.tool == "orbit"


def test_leaving_meshed_closes_the_card(workspace):
    page, engine, _ = workspace
    page.resize(1300, 860); page.show(); QApplication.processEvents()
    panel = change_it(page, engine); assert panel.isVisible()
    page.show_stage("meshed"); assert panel.isVisible()                  # the same stage again: it stays
    page.show_stage("fused"); assert panel.isHidden()
    page.show_stage("meshed"); page._open_orient_easy(); assert panel.isVisible()
    page._pick_stage("orient"); assert panel.isHidden() and page._orient_on()     # the precise way takes over
    page._pick_stage("ms_mesh"); page._open_orient_easy(); assert panel.isVisible()
    page.hide(); QApplication.processEvents(); assert panel.isHidden()   # the Build page went away
    page.show(); QApplication.processEvents(); assert panel.isHidden()


def test_project_switch_closes_the_card(workspace):
    page, engine, _ = workspace
    page.resize(1300, 860); page.show(); QApplication.processEvents()
    panel = change_it(page, engine); assert panel.isVisible()
    page.attach(None); assert panel.isHidden()
    page.show_stage("meshed"); page._open_orient_easy(); assert panel.isVisible()
    page._drop_host(); assert panel.isHidden()


def test_dont_ask_again_stops_every_project_and_is_kept_in_the_config(workspace, tmp_path):
    page, engine, _ = workspace
    press(ask(page, engine.p.root), "Looks right", never=True)
    assert json.loads((tmp_path / "cfg" / "config.json").read_text())["general"]["orientation_prompt"] is False
    other = tmp_path / "other"; other.mkdir()
    assert orientation_prompt_pending(other) and ask(page, other) is None
    # a new page, as after a restart: the setting is read from the config again
    from app2.qt.build_step import BuildStepPage
    from app2.qt.bridge import SessionBridge
    again = BuildStepPage(SessionBridge(), gl=True)
    try:
        again.show_stage("meshed"); it = page.vp.view.items["part"]
        again.vp.view.show_items([dict(key="part", kind="mesh", V=it["V"], F=it["F"], N=it["N"])], edit="part")
        assert ask(again, other) is None
        general_prefs.save(orientation_prompt=True); assert ask(again, other) is not None
        again._reset_orientation_prompt()
    finally:
        again.shutdown(); again.deleteLater(); QApplication.processEvents()


def test_dont_ask_again_with_change_it_still_opens_the_card(workspace):
    page, engine, _ = workspace
    press(ask(page, engine.p.root), "Change it", never=True)
    assert page._orient_easy.isVisibleTo(page.vp.area) and not general_prefs.get("orientation_prompt")


def test_without_the_tick_it_is_once_per_project(workspace, tmp_path):
    page, engine, _ = workspace
    press(ask(page, engine.p.root), "Looks right")
    assert ask(page, engine.p.root) is None                              # this project: asked already
    other = tmp_path / "other"; other.mkdir()
    assert ask(page, other) is not None                                  # another project still asks
    page._reset_orientation_prompt()


def test_cube_tooltip_and_orient_block_point_at_the_quick_way(workspace):
    page, _, _ = workspace
    assert cube(page).toolTip() == "Click a face to look from that side. Drag to turn. Right-click to set Front or Top."
    assert page.orient_easy_hint.text() == W.ORIENT["easy"] and "right-click the cube" in W.ORIENT["easy"]


def test_rotation_math():
    R = front_rotation([1, 0, -0.5], np.eye(3)); assert np.allclose(R @ [1, 0, 0], [0, 1, 0])
    R = top_rotation([0, 0, -1], np.eye(3)); assert np.allclose(R, np.eye(3))        # already looking down on the top
    R = top_rotation([0, 0, 1], np.eye(3)); assert np.allclose(R @ [0, 0, -1], [0, 0, 1]) and np.isclose(np.linalg.det(R), 1)
    R = top_rotation([3, 0, 0], np.eye(3)); assert np.allclose(R @ [-1, 0, 0], [0, 0, 1]) and np.allclose(R @ [0, 1, 0], [0, 1, 0])
    R = facing_rotation([0, 0, -2], np.eye(3)); assert np.allclose(R @ [0, 0, -1], [0, 1, 0]) and np.allclose(R @ [1, 0, 0], [1, 0, 0])
    R = facing_rotation([0, -1, 0], np.eye(3)); assert np.allclose(R @ [0, -1, 0], [0, 1, 0]) and np.allclose(R @ [0, 0, 1], [0, 0, 1])
    R = up_front_rotation([1, 0, 0], [0.3, 0, 1]); assert np.allclose(R @ [1, 0, 0], [0, 0, 1]) and np.allclose(R @ [0, 0, 1], [0, 1, 0])
    assert np.isclose(np.linalg.det(R), 1) and up_front_rotation([1, 0, 0], [1, 0, 0.01]) is None


def test_window_passes_the_build_cube_menu_to_the_export_and_leaves_the_scan_cube_alone(tmp_path):
    """Through the real window: with a saved orientation, Set this view as Top on the Build cube turns orient.json and
    the cubes go back to the view's own axes; the Scan page's cube only renames its sides, as before."""
    import trimesh
    from app2.qt.shell import MainWindow
    from app2.scan.ui_model import ScanState
    app = QApplication.instance() or QApplication([])
    def offline(*args, **kwargs): raise RuntimeError("No scanner in this test")
    window = MainWindow(offline, gl=True, projects_dir=str(tmp_path))
    try:
        project = tmp_path / "part"; project.mkdir()
        window.on_state(ScanState(project=str(project), source_kind="replay", source_label="Replay", light_remaining=None))
        page = window.build; page.host_root = str(project); page.show_stage("meshed")
        mesh = trimesh.creation.box(extents=[20, 20, 4])
        page.vp.view.show_items([dict(key="part", kind="mesh", V=np.asarray(mesh.vertices, np.float32), F=np.asarray(mesh.faces, np.uint32),
                                      N=np.asarray(mesh.vertex_normals, np.float32))], edit="part")
        R0 = front_rotation([1, 0, 0], np.eye(3)); page._orient_save(R0); page._orient_view()
        look(page, [0, 1, 0]); toward = looking(page)
        page.vp.view.nav_cube.set_reference("top"); app.processEvents()
        R = saved(page)
        assert np.allclose(R @ -toward, [0, 0, 1], atol=1e-6) and np.allclose(page._orient_kw()["orient"], R)
        assert all(np.allclose(c.basis, np.eye(3)) for c in window._view_cubes) and np.allclose(load_orientation(project), np.eye(3))
        scan_cube = window.scan.model.view.nav_cube
        V = np.eye(4); V[:3, :3] = preset("right"); window.scan.model.view.cam.view = V
        scan_cube.set_reference("front"); app.processEvents()
        assert np.allclose(saved(page), R) and not np.allclose(load_orientation(project), np.eye(3))
    finally:
        window._really = True; window.build.shutdown(); window.close(); window.deleteLater(); app.processEvents()


def test_cube_menu_after_the_card_sets_the_front_in_view_and_the_card_forgets_its_own(tmp_path):
    """Through the real window, on an L-shaped block: the card set the Front (the model's +x side), then Set this view
    as Front on the cube while looking along the model's +y. The export's front is the side in view, the card stops
    saying Front set, and its next Set as Top keeps the cube's Front and claims the Top only."""
    import trimesh
    from app2.qt.shell import MainWindow
    from app2.scan.ui_model import ScanState
    app = QApplication.instance() or QApplication([])
    def offline(*args, **kwargs): raise RuntimeError("No scanner in this test")
    window = MainWindow(offline, gl=True, projects_dir=str(tmp_path))
    try:
        project = tmp_path / "part"; project.mkdir()
        window.on_state(ScanState(project=str(project), source_kind="replay", source_label="Replay", light_remaining=None))
        page = window.build; page.show_stage("meshed")
        boxes = []
        for lo, hi in (((0, 0, 0), (40, 10, 10)), ((0, 0, 10), (10, 10, 25)), ((30, 10, 0), (36, 18, 6))):       # arm, post, nub: no symmetry
            box = trimesh.creation.box(extents=np.subtract(hi, lo)); box.apply_translation(np.add(lo, hi) / 2.0); boxes.append(box)
        mesh = trimesh.util.concatenate(boxes)
        page.vp.view.show_items([dict(key="part", kind="mesh", V=np.asarray(mesh.vertices, np.float32), F=np.asarray(mesh.faces, np.uint32),
                                      N=np.asarray(mesh.vertex_normals, np.float32))], edit="part")
        def at(direction_in_model, up_in_model):
            """Turn the camera until the model, drawn turned as the view draws it now, is seen along that direction of its own."""
            shown = np.asarray(page.vp.view.items["part"]["model"], float)[:3, :3]
            look(page, shown @ np.asarray(direction_in_model, float), shown @ np.asarray(up_in_model, float))
            assert np.allclose(looking(page), np.asarray(direction_in_model, float) / np.linalg.norm(direction_in_model), atol=1e-9)
        press(ask(page, project), "Change it"); panel = page._orient_easy
        at([1, 0, 0], [0, 0, 1]); panel.front_b.click(); app.processEvents()
        assert np.allclose(saved(page).T @ [0, 1, 0], [1, 0, 0], atol=1e-6)
        assert panel.state.text() == "Front set. Exports come out this way." and set(page._orient_easy_marks) == {"front"}
        at([0, 1, 0], [0, 0, 1]); page.vp.view.nav_cube.set_reference("front"); app.processEvents()      # the cube's menu: Set this view as Front
        R = saved(page)
        assert np.allclose(R.T @ [0, 1, 0], [0, 1, 0], atol=1e-6) and np.allclose(R.T @ [0, 0, 1], [0, 0, 1], atol=1e-6)
        assert np.allclose(page._orient_kw()["orient"], R) and all(np.allclose(c.basis, np.eye(3)) for c in window._view_cubes)
        assert np.allclose(looking(page), [0, 1, 0], atol=1e-6)             # the picture did not jump
        assert page._orient_easy_marks == {} and panel.state.text() == "" and panel.state.isHidden() and not panel.isHidden()
        down = np.array([0.3, 0, -1.0]); at(down, [0, 1, 0]); panel.top_b.click(); app.processEvents()      # down on it, leaning a little along the arm
        R = saved(page)
        assert np.allclose(R @ (-down / np.linalg.norm(down)), [0, 0, 1], atol=1e-6)
        assert np.allclose(R.T @ [0, 1, 0], [0, 1, 0], atol=1e-6)           # the cube's Front holds: the card's older Front (+x) did not come back
        assert panel.state.text() == "Top set. Exports come out this way." and set(page._orient_easy_marks) == {"top"}
    finally:
        window._really = True; window.build.shutdown(); window.close(); window.deleteLater(); app.processEvents()


def compare(page, on):
    """Turn Compare on or off the way the page does, with a model in the Before pane."""
    page.comparing = on; page.vp.set_comparing(on)
    if on:
        it = page.vp.view.items["part"]
        page.vp.before.view.show_items([dict(key="before", kind="mesh", V=it["V"], F=it["F"], N=it["N"])], edit=None); page._orient_view()
    for _ in range(4): QApplication.processEvents()


def in_area(page, widget, point=None):
    return widget.mapTo(page.vp.area, QPoint(0, 0) if point is None else point)


def off_the_model(page, panel):
    """The card is inside the view area and does not cover the middle of the main view, where the model is drawn."""
    view = page.vp.view; box = panel.geometry()
    return page.vp.area.rect().contains(box) and not box.contains(in_area(page, view, view.rect().center()))


def test_card_follows_the_cube_when_compare_turns_on_and_off(workspace):
    page, engine, _ = workspace
    page.resize(1688, 1044); page.show(); QApplication.processEvents()
    panel = change_it(page, engine)
    assert panel.x() == in_area(page, cube(page)).x() + 10
    compare(page, True)                                      # the main view is now the right half: its cube moved there
    assert page.vp.main.x() > 100 and panel.x() == in_area(page, cube(page)).x() + 10
    assert panel.x() >= page.vp.main.x() and off_the_model(page, panel)
    look(page, [1, 0, 0]); panel.top_b.click(); QApplication.processEvents()
    compare(page, False)                                     # back to one view: the card goes back to the left edge
    assert panel.x() == in_area(page, cube(page)).x() + 10 == 10
    assert panel.geometry().right() < page.vp.area.width() * 0.4 and off_the_model(page, panel)
    assert panel.geometry().bottom() < in_area(page, cube(page)).y() + cube(page).height()


@pytest.mark.parametrize("size", [(1100, 700), (1000, 560), (1024, 444)])      # the last: the page inside a 1024x640 window
def test_small_window_keeps_the_card_off_the_middle_of_the_view(workspace, size):
    page, engine, _ = workspace
    page.resize(*size); page.show(); QApplication.processEvents()
    panel = change_it(page, engine)
    assert off_the_model(page, panel)
    look(page, [1, 0, 0]); panel.front_b.click(); panel.top_b.click(); QApplication.processEvents()      # the confirmation line makes it taller
    assert off_the_model(page, panel)
    for b in (panel.front_b, panel.top_b, panel.done_b): assert b.width() >= b.sizeHint().width()         # no clipped button text
    page.resize(1688, 1044); QApplication.processEvents()    # room again: full width, back above the cube
    assert panel.width() == 318 and panel.geometry().bottom() > page.vp.area.height() / 2 and off_the_model(page, panel)


@pytest.mark.parametrize("how", ["reset", "bottom"])
def test_orient_block_buttons_clear_what_the_card_remembered(workspace, how):
    """Reset orientation and Set bottom from spots set the orientation their own way: the card
    stays open, stops saying Front set, and a Front it set before does not come back with the next Set as Top."""
    page, engine, _ = workspace
    page.resize(1300, 860); page.show(); QApplication.processEvents()
    panel = change_it(page, engine)
    look(page, [1, 0, 0]); panel.front_b.click(); QApplication.processEvents()
    assert panel.state.text() == "Front set. Exports come out this way."
    if how == "reset":
        assert page.orient_reset.isVisibleTo(page) and page.orient_reset.isEnabled()
        page.orient_reset.click()
    else:
        page._orient_spots = [[-5.0, -5, -2], [5, -5, -2], [0, 5, -2]]; page._orient_set_bottom()
    QApplication.processEvents()
    assert panel.isVisible() and panel.state.isHidden() and panel.state.text() == "" and "front" not in page._orient_easy_marks
    before = page._orient_load(); before = np.eye(3) if before is None else before
    look(page, [0, 0, -1], (0, 1, 0)); panel.top_b.click(); QApplication.processEvents()     # straight down on it as it stands now
    assert np.allclose(saved(page), before, atol=1e-6)       # it already stood that way up: nothing remembered turns it
    assert panel.state.text() == "Top set. Exports come out this way."


@pytest.mark.parametrize("which,view", [("front", [1, 0.2, -0.3]), ("front", [0, 0.2, -1]), ("top", [0, 1, 0]), ("top", [0.2, 0.1, -1])])
def test_orient_buttons_do_the_same_as_the_card(workspace, which, view):
    page, engine, _ = workspace
    page.host_root = engine.p.root; B = preset("right").T @ preset("top"); got = []
    for source in ("card", "pane"):
        page._orient_save(None); page._orient_easy_forget()
        for pane in (page.vp.main, page.vp.before): pane.view.nav_cube.set_basis(B)
        page._orient_view()
        if source == "card": page._open_orient_easy()
        else: page._pick_stage("orient")
        look(page, view)
        getattr(page._orient_easy, which + "_b").click() if source == "card" else getattr(page, "orient_" + which).click()
        got.append(saved(page))
    assert np.allclose(got[0], got[1], atol=1e-9) and page.vp.view.tool == "orbit"
    assert page._orient_easy.isHidden() and page.orient_top.text() == "Use as top" and page.orient_front.text() == "Use as front"


def test_orient_buttons_hold_front_and_top_together(workspace):
    page, engine, _ = workspace
    page.host_root = engine.p.root; page._pick_stage("orient")
    look(page, [1, 0, 0]); front = looking(page); page.orient_front.click()
    down = np.array([0.3, 0, -1.0]); look(page, page._orient_load() @ down, page._orient_load() @ [0, 1, 0]); page.orient_top.click()
    R = saved(page)
    assert np.allclose(R @ (-down / np.linalg.norm(down)), [0, 0, 1], atol=1e-6) and (R @ front)[1] > 0.9 and abs((R @ front)[0]) < 1e-6


@pytest.mark.parametrize("order", [("front", "top"), ("top", "front")])
def test_front_and_top_from_one_view_keep_only_the_last_one(workspace, order):
    """One view cannot be both: the button pressed last wins, and the card says only that one."""
    page, engine, _ = workspace
    panel = change_it(page, engine)
    look(page, [1, 0, 0]); toward = looking(page)
    for which in order: getattr(panel, which + "_b").click(); QApplication.processEvents()
    R = saved(page); last = order[-1]
    if last == "top": assert np.allclose(R @ -toward, [0, 0, 1], atol=1e-6)
    else: assert np.allclose(R @ toward, [0, 1, 0], atol=1e-6)
    assert panel.state.text() == ("Top set. Exports come out this way." if last == "top" else "Front set. Exports come out this way.")
    assert set(page._orient_easy_marks) == {last}


def test_the_later_line_names_the_finished_model():
    assert W.ORIENT_EASY["later"] == "Any time later: right-click the cube in the corner while the finished model is shown."


def test_card_keeps_its_height_however_often_it_is_placed(workspace):
    """Under the app's style sheet a label's fixed height came back in its own measure: the card grew with every placing."""
    from app2.qt import theme
    page, engine, _ = workspace
    page.resize(1300, 860); page.show(); QApplication.processEvents()
    panel = change_it(page, engine); panel.setStyleSheet(theme.qss()); QApplication.processEvents()
    panel.place(); first = panel.height()
    for _ in range(4): panel.place()
    assert panel.height() == first
    look(page, [1, 0, 0]); panel.front_b.click(); QApplication.processEvents()
    with_line = panel.height(); assert first < with_line < first + 40          # one more line, no more
    for _ in range(4): panel.place()
    assert panel.height() == with_line
