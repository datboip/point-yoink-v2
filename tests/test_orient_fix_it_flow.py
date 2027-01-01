"""The Orient row opens Orient with the normal pointer. Pick spots starts picking, and Set bottom, Stop picking and Reset
orientation end it. The first-open question no
longer leads here: its Change it opens the quick card (tests/test_orient_easy_way.py)."""
import numpy as np
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QApplication
from test_app2_mesh_edit_flow import workspace  # noqa: F401  (the fixture)


def test_picking_starts_on_request_and_set_bottom_ends_it(workspace):
    page, engine, _ = workspace
    page.host_root = engine.p.root
    page._pick_stage('orient'); QApplication.processEvents()
    v = page.vp.view
    print("tool after the Orient row:", v.tool, page._orient_on())
    assert page._orient_on() and v.tool == "orbit" and v.cursor().shape() != Qt.CursorShape.CrossCursor
    page._surface_pick(np.array([0, 0, 2.0])); assert page._orient_spots == []
    page.orient_pick.click(); assert v.tool == "pairpick" and page.orient_pick.text() == "Stop picking"
    page.orient_pick.click(); assert v.tool == "orbit" and page.orient_pick.text() == "Pick spots"
    page.orient_pick.click()
    for p in ([-5, -5, -2], [5, -5, -2], [0, 5, -2]): page._orient_add(np.array(p, float))
    page._orient_set_bottom(); QApplication.processEvents()
    print("tool after Set bottom:", v.tool)
    assert v.tool == "orbit" and v.cursor().shape() == Qt.CursorShape.OpenHandCursor and page.orient_info.text().startswith("Bottom set")
    assert page.orient_info.text().endswith("press Use as front.")
    page.orient_pick.click(); page._orient_reset(); assert v.tool == "orbit"


def test_pick_spots_opens_orient_from_another_mesh_tab(workspace):
    page, engine, _ = workspace
    page.host_root = engine.p.root
    page._pick_stage("ms_mesh"); assert not page._orient_on()
    page.orient_pick.click(); assert page._orient_picking() and page.vp.view.tool == "pairpick"
    page._pick_stage("ms_mesh"); page._pick_stage("orient")
    assert not page._orient_picking() and page.vp.view.tool == "orbit"


def test_front_after_set_bottom_keeps_that_bottom(workspace):
    """Also from a view that looks steeply down."""
    page, engine, _ = workspace
    page.host_root = engine.p.root; page._pick_stage("orient")
    page._orient_spots = [[10., -5, -2], [10, 5, -2], [10, 0, 2]]; page._orient_set_bottom()
    up = page._orient_load()[2]
    V = np.eye(4); f = np.array([.3, .3, -.9]); f /= np.linalg.norm(f); r = np.cross(f, [0, 0, 1.]); r /= np.linalg.norm(r)
    V[:3, :3] = np.stack((r, np.cross(r, f), -f)); page.vp.view.cam.view = V
    page.orient_front.click()
    assert np.allclose(page._orient_load()[2], up, atol=1e-6)


def test_pick_spots_without_a_model_says_so_and_stays_off(workspace):
    page, engine, _ = workspace
    page.host_root = engine.p.root; page._pick_stage("orient"); page.vp.view.clear(); said = []
    page.notice = lambda text, *a, **k: said.append(text)
    page.orient_pick.click()
    assert said == ["Build the model first, then orient it."] and not page._orient_pick
