# SPDX-License-Identifier: AGPL-3.0-or-later
"""Cut shape has rings around its spot that tilt the cut (2026-12-06: "no rotation and such circle around it", with a
slicer's rotate tool as the example). A ring turns the cut's direction about that axis and leaves the spot in place."""
from types import SimpleNamespace as NS
import numpy as np
from app2.qt.drill_tool import DrillTool


def tool(model=None):
    view = NS(gizmo={'owner': 'drill-preview'}, set_gizmo=lambda c, r, rings=True, arrows=True: view.calls.append((tuple(np.round(c, 6)), rings, arrows)), calls=[])
    t = NS(page=NS(gl=True, vp=NS(view=view)), source={'model': model} if model is not None else {}, anchors=[[[1., 2., 3.], [0., 0., 1.]]],
           preview_key='drill-preview', _ring_base=None, previews=[])
    t.preview = lambda: t.previews.append([list(t.anchors[-1][0]), list(t.anchors[-1][1])])
    t._model = lambda: np.asarray(t.source.get('model', np.eye(4)), float)
    t.world_anchor = lambda: t._model()[:3, :3] @ np.asarray(t.anchors[-1][0]) + t._model()[:3, 3]
    t.arrow_size = lambda: 5.; t.ring_size = lambda: DrillTool.ring_size(t)
    return t, view


def test_a_ring_turns_the_cut_direction_and_keeps_the_spot():
    t, view = tool()
    DrillTool.ring_turn(t, 0, 30., False); DrillTool.ring_turn(t, 0, 90., True)          # about X: +Z goes to -Y, counted from the press
    spot, way = t.previews[-1]
    assert spot == [1., 2., 3.] and np.allclose(way, [0., -1., 0.], atol=1e-9) and t._ring_base is None and len(t.previews) == 2
    DrillTool.ring_turn(t, 2, 90., True); assert np.allclose(t.anchors[-1][1], [1., 0., 0.], atol=1e-9)      # the next drag starts from there


def test_another_tools_rings_and_a_missing_spot_are_ignored():
    t, view = tool(); view.gizmo['owner'] = 'nudge'; DrillTool.ring_turn(t, 0, 90., True); assert not t.previews
    t, view = tool(); t.anchors = []; DrillTool.ring_turn(t, 0, 90., True); assert not t.previews


def test_the_spot_gets_rings_and_arrows():
    t, view = tool(); DrillTool.show_arrows(t)
    assert view.calls == [((1., 2., 3.), True, True)] and view.gizmo['owner'] == 'drill-preview'


def test_rings_are_sized_by_the_model_not_by_the_cut():
    t, view = tool(); t.source['V'] = np.array([[0., 0., 0.], [120., 160., 0.]], np.float32); sizes = []
    view.set_gizmo = lambda c, r, rings=True, arrows=True: sizes.append(r)
    DrillTool.show_arrows(t); assert abs(sizes[0] - 25.) < 1e-6          # an eighth of the 200 mm across, not the 5 mm cut
