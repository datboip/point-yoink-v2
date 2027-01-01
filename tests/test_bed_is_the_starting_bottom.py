"""A side scanned on a known bed gives the finished model its bottom until the user sets one."""
import json

import numpy as np
from PySide6.QtWidgets import QApplication

from app2.builder.stagehost import Snapshot
from app2.view_orientation import bed_sides, load_orientation, save_orientation
from test_app2_mesh_edit_flow import workspace  # noqa: F401  (the fixture)

UP = np.array([0.0, -0.8, -0.6])                   # the camera looks down on the bed


def bed_project(root, source="bed", T=None, sides=("a",)):
    for s in sides:
        (root / "data" / s).mkdir(parents=True, exist_ok=True)
        n = UP if s == "a" else np.array([1.0, 0, 0])
        (root / "data" / s / "table_plane.json").write_text(json.dumps(dict(n=n.tolist(), d=-100.0, keep_above=True, source=source)))
    lineup = root / "lineup.json"; T = np.eye(4) if T is None else T
    lineup.write_text(json.dumps(dict(frame="model", base="a", order=list(sides), T={s: np.asarray(T).tolist() for s in sides})))
    return lineup


def test_bed_becomes_the_bottom_and_the_first_view_the_front(tmp_path):
    B = bed_sides(tmp_path, bed_project(tmp_path))
    assert np.allclose(B @ UP, [0, 0, 1]) and np.isclose(np.linalg.det(B), 1)
    ahead = B @ [0, 0, 1]; assert abs(ahead[0]) < 1e-9 and ahead[1] > 0


def test_the_side_the_others_were_lined_up_to_counts_with_its_turn(tmp_path):
    T = np.eye(4); T[:3, :3] = [[0, -1, 0], [1, 0, 0], [0, 0, 1]]
    B = bed_sides(tmp_path, bed_project(tmp_path, T=T, sides=("a", "b")))
    assert np.allclose(B @ T[:3, :3] @ UP, [0, 0, 1])


def test_no_known_bed_no_sides(tmp_path):
    assert bed_sides(tmp_path, bed_project(tmp_path, source="auto")) is None
    assert bed_sides(tmp_path / "missing") is None
    bed_project(tmp_path, sides=("a", "b")); assert bed_sides(tmp_path) is None       # several sides and no Line-up yet


def snap(lineup): return Snapshot(groups=[], finals={}, files={"lineup.adjust": {"lineup": str(lineup)}}, chains={}, recipe={}, sides=[])


def bases(page): return [p.view.nav_cube.basis for p in (page.vp.main, page.vp.before)]


def test_export_and_cube_use_it_until_the_user_sets_something(workspace, tmp_path):
    page, _, _ = workspace
    root = tmp_path / "scan"; lineup = bed_project(root); B = bed_sides(root, lineup)
    page.host_root = str(root); page.snap = snap(lineup); page._use_bed_sides(); page._orient_view()
    assert all(np.allclose(b, B) for b in bases(page)) and np.allclose(page._orient_kw()["orient"], B)
    assert np.allclose(load_orientation(root), np.eye(3)) and not (root / "orient.json").exists()        # not the user's choice: not saved
    assert page.orient_state.text() == "The bed is the bottom, as scanned. Export uses it."
    page._orient_spots = [[-5.0, -5, -2], [5, -5, -2], [0, 5, -2]]; page._orient_set_bottom(); page._use_bed_sides()
    assert np.allclose(page._orient_kw()["orient"], np.eye(3), atol=1e-6) and all(np.allclose(b, np.eye(3)) for b in bases(page))
    page._orient_reset(); assert all(np.allclose(b, B) for b in bases(page))      # back to the bed


def test_sides_named_on_the_cube_win_and_a_lost_bed_goes_back(workspace, tmp_path):
    page, _, _ = workspace
    root = tmp_path / "scan"; lineup = bed_project(root); page.host_root = str(root); page.snap = snap(lineup)
    page._use_bed_sides(); assert page._on_bed_sides()
    bed_project(root, source="auto"); page._use_bed_sides(); assert all(np.allclose(b, np.eye(3)) for b in bases(page))
    bed_project(root); own = np.array([[0.0, 1, 0], [-1, 0, 0], [0, 0, 1]]); save_orientation(root, own)
    for p in (page.vp.main, page.vp.before): p.view.nav_cube.set_basis(own)
    page._use_bed_sides(); assert all(np.allclose(b, own) for b in bases(page)) and not page._on_bed_sides()


def test_front_and_top_buttons_start_from_the_bed(workspace, tmp_path):
    page, _, _ = workspace
    root = tmp_path / "scan"; lineup = bed_project(root); B = bed_sides(root, lineup)
    page.host_root = str(root); page.snap = snap(lineup); page._use_bed_sides(); page._pick_stage("orient")
    f = B.T @ np.array([1.0, 0, 0]); u = UP                       # level with the bed, from the side
    V = np.eye(4); V[:3, :3] = np.stack((np.cross(f, u), u, -f)); page.vp.view.cam.view = V
    page.orient_front.click(); QApplication.processEvents()
    R = page._orient_load(); assert np.allclose(R @ UP, [0, 0, 1], atol=1e-6) and np.allclose(R @ f, [0, 1, 0], atol=1e-6)
