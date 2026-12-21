"""After a build, "Fix it" opens Orient ready to pick spots on the model (a tester had to press Reset orientation
first), and once Set bottom is pressed picking stops, so a stray click no longer starts a new set (2026-12-18)."""
import numpy as np
from PySide6.QtWidgets import QApplication
from test_app2_mesh_edit_flow import workspace  # noqa: F401  (the fixture)


def test_fix_it_arms_picking_and_set_bottom_ends_it(workspace):
    page, engine, _ = workspace
    page.host_root = engine.p.root; page._orientation_prompt_ready = True
    page._maybe_prompt_orientation()
    next(b for b in page._orientation_prompt.buttons() if b.text() == 'Fix it').click(); QApplication.processEvents()
    v = page.vp.view
    print("tool after Fix it:", v.tool, page._orient_on())
    assert page._orient_on() and v.tool == "pairpick"
    for p in ([-5, -5, -2], [5, -5, -2], [0, 5, -2]): page._orient_add(np.array(p, float))
    page._orient_set_bottom(); QApplication.processEvents()
    print("tool after Set bottom:", v.tool)
    assert v.tool != "pairpick" and page.orient_info.text().startswith("Bottom set")
    page._orient_reset(); assert v.tool == "pairpick"
