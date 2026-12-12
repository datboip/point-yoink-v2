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


def test_aim_stays_where_it_was_when_the_part_is_lost_for_a_moment():
    """A flat sheet on the bed made the part come and go, and the aim mark with it (user, 2026-12-08)."""
    area = dict(center=[410, 290], outline=[[0, 0], [1, 1]]); seen = [dict(area), None, None]
    c = NS(_rgb_packet=(None, None, None), framing=dict(finding_bed=False), dot_data=None, color_missing=None, zref=0, last=None,
           guide_area=lambda: seen.pop(0), color_angle=0, bed_angle=0, ir_guides=None, right_guides=None, ir_right=None, ir_both=None)
    assert P.Composer.vector_payload(c)['colour_guides']['aim'] == [410, 290]
    for _ in range(2):
        g = P.Composer.vector_payload(c)['colour_guides']; assert g['aim'] == [410, 290] and 'box' not in g


def test_no_aim_before_anything_was_seen():
    c = NS(_rgb_packet=(None, None, None), framing=dict(finding_bed=False), dot_data=None, color_missing=None, zref=0, last=None,
           guide_area=lambda: None, color_angle=0, bed_angle=0, ir_guides=None, right_guides=None, ir_right=None, ir_both=None)
    assert 'aim' not in P.Composer.vector_payload(c)['colour_guides']
