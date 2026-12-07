# SPDX-License-Identifier: AGPL-3.0-or-later
"""Before the bed is found, the "Part N mm" number comes from the same foreground the distance bars show."""
import numpy as np
from app2.scan import range_guide as rg


def test_a_close_part_in_front_of_a_wall_reads_close():
    depth = np.full((400, 640), 9560, np.uint16)                 # a wall 956 mm away fills the picture
    depth[125:275, 270:370] = 3100                               # a close part in the middle, 310 mm
    scene = dict(source='scene', rect=None, mask=None, depth_mm=None, fill=0.)
    g = rg.from_scene(depth, 'RANGE', scene, profile=dict(observed_distance_mm=[260, 900], zones=[dict(lo=430, hi=530, frames=5, median_fill=.5)],
                                                         fill_quartiles=[.1, .2, .3]))
    assert abs(g['center_mm'] - 310) < 5, g['center_mm']          # was 956: the middle of the whole picture
    assert rg.distance_action(g).endswith('back')                 # too close: move back, not "closer"


def test_stray_dots_in_the_middle_are_not_called_a_good_distance():
    depth = np.zeros((400, 640), np.uint16); depth[:60] = 9700           # only the wall at the top of the picture has depth
    depth[200, 300:320:4] = 4650                                         # five bed dots in the middle, 465 mm: the black part itself is empty
    scene = dict(source='scene', rect=None, mask=None, depth_mm=None, fill=0.)
    prof = dict(observed_distance_mm=[260, 900], zones=[dict(lo=430, hi=530, frames=5, median_fill=.5)], fill_quartiles=[.1, .2, .3])
    g = rg.from_scene(depth, 'RANGE', scene, profile=prof)
    assert g['thin'] and 'IR gain' in rg.distance_action(g) and 'Good' not in rg.distance_action(g)
    full = np.full((400, 640), 4650, np.uint16); g = rg.from_scene(full, 'RANGE', scene, profile=prof)
    assert not g['thin'] and rg.distance_action(g) == 'Good distance'   # real depth in the middle: as before
    held = rg.SteadyGuide(2.); held.update(g, 0.)
    gone = held.update(rg.from_scene(np.zeros((400, 640), np.uint16), 'RANGE', scene, profile=prof), .1)
    assert gone['center_source'] == 'last part' and 'No depth on it now' in rg.distance_action(gone)


def test_the_marker_sits_in_the_middle_of_the_bars():
    # 2026-12-07, a clear bottle: its label (180 mm) stood above the picture's middle, a few stray dots in the middle read
    # 215 mm. The bars showed the label in Best, the marker stood at the stray dots: "the line is one area and the best or ok is diff"
    depth = np.zeros((600, 800), np.uint16)
    depth[20:127, 300:500] = 1800                                # the label, above the middle window
    depth[127:200, 395:406] = 2150                               # stray dots inside the middle window, touching it
    scene = dict(source='scene', rect=None, mask=None, depth_mm=None, fill=0.)
    g = rg.from_scene(depth, 'Up close', scene, profile=dict(observed_distance_mm=[140, 330], zones=[dict(lo=160, hi=230, frames=5, median_fill=.5)],
                                                            fill_quartiles=[.1, .2, .3]))
    assert abs(g['center_mm'] - 180) < 2, g['center_mm']          # was 215: the middle of the picture only


def test_the_marker_ignores_what_stands_behind_the_part_before_the_bed_is_found():
    # the real case of 2026-12-07: aimed at the label (180 mm) with a cup behind it (280 mm). The scene had a box and a
    # depth of its own (the middle of everything in view, 250 mm), and that was shown above bars standing at 180
    depth = np.zeros((600, 800), np.uint16)
    depth[230:370, 300:460] = 1800                               # the label, in the middle
    depth[100:500, 470:640] = 2800                               # the cup beside and behind it
    scene = dict(source='scene', rect=(100, 300, 640, 500), mask=depth > 0, depth_mm=250., fill=.3)
    g = rg.from_scene(depth, 'Up close', scene, profile=dict(observed_distance_mm=[140, 330], zones=[dict(lo=160, hi=230, frames=5, median_fill=.5)],
                                                            fill_quartiles=[.1, .2, .3]))
    assert abs(g['center_mm'] - 180) < 2, g['center_mm']
    part = dict(scene, source='part'); g = rg.from_scene(depth, 'Up close', part, profile=dict(observed_distance_mm=[140, 330],
                zones=[dict(lo=160, hi=230, frames=5, median_fill=.5)], fill_quartiles=[.1, .2, .3]))
    assert g['center_mm'] == 250.                                 # a part on a found bed keeps the scene's own measure
