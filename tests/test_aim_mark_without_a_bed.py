# SPDX-License-Identifier: AGPL-3.0-or-later
"""The aim mark shows while the bed is still being looked for (2026-12-07: "aim mark helps to find center so it should work
without a bed"). The part box stays hidden until then, as before."""
from types import SimpleNamespace as NS
from app2.scan import preview as P


def guides(finding_bed):
    area = dict(center=[400, 300], outline=[[0, 0], [1, 1]])
    c = NS(_rgb_packet=(None, None, None), framing=dict(finding_bed=finding_bed), dot_data=None, color_missing=None, zref=0, last=None,
           guide_area=lambda: dict(area), color_angle=0, bed_angle=0, ir_guides=None, right_guides=None, ir_right=None, ir_both=None)
    return P.Composer.vector_payload(c)['colour_guides']


def test_aim_shows_while_finding_the_bed_and_the_box_does_not():
    g = guides(True); assert g['aim'] == [400, 300] and 'box' not in g


def test_aim_and_box_show_once_the_bed_is_found():
    g = guides(False); assert g['aim'] == [400, 300] and g['box'] == [[0, 0], [1, 1]]
