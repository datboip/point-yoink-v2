"""Orient stays ready to pick when the view draws the model again: the model that comes in after Pick spots was pressed
must not put the pointer back to the orbit hand."""
from types import SimpleNamespace

import numpy as np
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QApplication
from app2.builder.stagehost import Snapshot
from test_app2_mesh_edit_flow import workspace  # noqa: F401  (the fixture)


def model_item(page):
    """The shown model as a loader answer would carry it."""
    it = page.vp.view.items["part"]
    return dict(key="part", kind="mesh", V=it["V"], F=it["F"], N=it["N"])


def loaded(page, stage="meshed"):
    """The loader's answer to the latest view request, as on_view receives it."""
    page.on_view({"id": page.view_id, "slot": "main", "items": [model_item(page)], "edit": "part",
                  "req": {"stage": stage, "path": "model.ply"}})
    QApplication.processEvents()


def fix_it(page, engine):
    """Open Orient from its row in the rail and press Pick spots."""
    page.host_root = engine.p.root
    page._pick_stage("orient"); page.orient_pick.click(); QApplication.processEvents()


def test_model_drawn_after_fix_it_keeps_the_pick_tool(workspace):
    page, engine, _ = workspace
    fix_it(page, engine)
    v = page.vp.view
    assert page._orient_on() and v.tool == "pairpick"
    loaded(page)
    assert page._orient_on()
    assert v.tool == "pairpick" and v.cursor().shape() == Qt.CursorShape.CrossCursor
    page._surface_pick(np.array([0.0, 0.0, 2.0])); assert len(page._orient_spots) == 1
    loaded(page)                                         # a spot is down: its dot survives the next draw too
    assert v.tool == "pairpick" and len(v.markers) == 1


class Requests:
    """Stands in for the model loader: keeps what the page asks it to load."""
    def __init__(self): self.asked = []
    def request(self, req): self.asked.append(req)
    def close(self, *a): pass
    def clear(self): pass


def open_project(page, tmp_path):
    """A built project as the page sees it: a snapshot with a finished model and a loader to ask for it."""
    model = tmp_path / "meshed.ply"; model.write_bytes(b"ply")
    page.snap = Snapshot(groups=[{"name": "raw", "nodes": [{"id": "side.fuse@a", "status": "done"}]},
                                 {"name": "meshed", "nodes": [{"id": "meshed", "status": "done"}]}], finals={},
                         files={"meshed": {"mesh": str(model)}}, chains={}, recipe={}, sides=[])
    page.loader = Requests(); return page.loader


def answer(page, req, **more):
    it = page.vp.view.items[next(iter(page.vp.view.items))]
    page.on_view(dict({"id": req["id"], "slot": "main", "items": [dict(key="main", kind="mesh", V=it["V"], F=it["F"], N=it["N"])],
                       "edit": "main", "req": req}, **more))
    QApplication.processEvents()


def test_fix_it_asks_for_the_model_again_and_its_arrival_keeps_the_pick_tool(workspace, tmp_path):
    """With a project open, opening Orient itself asks the loader for the model (Orient shows the Meshed stage), so on every
    machine a model arrives after Orient opened; how late only changes how long the cross is seen first."""
    page, engine, _ = workspace
    loader = open_project(page, tmp_path)
    fix_it(page, engine)
    v = page.vp.view
    assert v.tool == "pairpick"
    assert len(loader.asked) == 1 and loader.asked[0]["stage"] == "meshed"
    answer(page, loader.asked[0])
    assert page._orient_on() and v.tool == "pairpick" and v.cursor().shape() == Qt.CursorShape.CrossCursor
    page._surface_pick(np.array([0.0, 0.0, 2.0])); assert len(page._orient_spots) == 1 and len(v.markers) == 1


def test_set_bottom_still_ends_picking_across_a_redraw(workspace):
    page, engine, _ = workspace
    fix_it(page, engine); v = page.vp.view
    for p in ([-5, -5, -2], [5, -5, -2], [0, 5, -2]): page._orient_add(np.array(p, float))
    page._orient_set_bottom(); QApplication.processEvents()
    assert v.tool == "orbit"
    loaded(page)
    assert v.tool == "orbit" and v.cursor().shape() == Qt.CursorShape.OpenHandCursor
    page.orient_pick.click(); loaded(page); assert v.tool == "pairpick"


def test_leaving_orient_drops_the_pick_tool_and_its_dots(workspace):
    page, engine, _ = workspace
    fix_it(page, engine); v = page.vp.view
    page._surface_pick(np.array([0.0, 0.0, 2.0])); assert len(v.markers) == 1
    page._pick_stage("ms_mesh"); loaded(page)                        # another row of the same stage
    assert not page._orient_on() and v.tool == "orbit" and v.markers == []
    page._pick_stage("orient"); loaded(page); assert v.tool == "orbit"
    page.orient_pick.click(); loaded(page); assert v.tool == "pairpick"
    page.show_stage("fused"); loaded(page, "fused")                  # another stage
    assert not page._orient_on() and v.tool == "orbit" and v.markers == []
    page._pick_stage("orient"); page.orient_pick.click(); loaded(page); assert v.tool == "pairpick"
    page._pick_stage("ms_cleanup"); loaded(page)                     # Clean up: the Edit page
    assert not page._orient_on() and v.tool == "orbit" and v.markers == []


def test_compare_takes_the_pick_tool_and_gives_it_back(workspace, tmp_path):
    page, engine, _ = workspace
    loader = open_project(page, tmp_path)
    fix_it(page, engine); v = page.vp.view
    answer(page, loader.asked[-1]); assert v.tool == "pairpick"
    page.toggle_compare(); assert page.comparing and v.tool == "orbit"
    page.toggle_compare(); assert not page.comparing and v.tool == "pairpick"
