# SPDX-License-Identifier: AGPL-3.0-or-later
"""A wall behind the part touches it in the picture only. It must not join the part (Auto Range reached the wall)."""
import numpy as np
from app2.scan import framing

CAL = (500.0, 500.0, 320.0, 200.0)
GEO = (np.array([0.0, 0.0, -1.0]), 600.0, np.array([0.0, 0.0, 600.0]), 50.0)    # nearer than 600 mm is above the bed; rim 50 mm


def _scene(wall_mm):
    d = np.full((400, 640), 6000, np.uint16)                    # the bed, 600 mm (0.1 mm units)
    d[120:300, 260:380] = 5000                                   # the part, 500 mm, over the bed's middle
    if wall_mm: d[0:300, 380:640] = wall_mm * 10                 # a wall right next to it in the picture, farther back
    return d


def test_a_wall_next_to_the_part_stays_out_of_its_span():
    alone = framing.analyze(_scene(None), CAL, GEO); walled = framing.analyze(_scene(560), CAL, GEO)
    assert alone["source"] == walled["source"] == "part"
    assert walled["range_mm"][1] < 530 and abs(walled["range_mm"][1] - alone["range_mm"][1]) < 5


def test_depth_steps_mark_both_sides_of_a_jump_and_not_a_smooth_slope():
    d = np.zeros((4, 6), np.uint16); d[:, :3] = 5000; d[:, 3:] = 5600
    s = framing.depth_steps(d, d > 0); assert s[:, 3].all() and not s[:, [0, 1, 2, 4, 5]].any()   # only the far side
    ramp = (5000 + 100 * np.arange(6))[None].repeat(4, 0).astype(np.uint16)   # 10 mm per pixel
    assert not framing.depth_steps(ramp, ramp > 0).any()


def test_bed_far_edge_caps_where_auto_range_may_reach():
    c = np.array([0.0, 0.0, 600.0])
    assert framing.bed_far_mm((np.array([0.0, 0.0, -1.0]), 0.0, c, 200.0), margin=30) == 630.0      # bed square to the view
    tilted = np.array([0.0, -1.0, -1.0]) / np.sqrt(2)                                                # looking down 45 deg
    assert abs(framing.bed_far_mm((tilted, 0.0, c, 200.0), margin=30) - (600 + 200 / np.sqrt(2) + 30)) < 1e-6
    assert framing.bed_far_mm(None) is None and framing.bed_far_mm((tilted, 0.0, None, 200.0)) is None
