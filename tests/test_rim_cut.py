"""A round bed cut grows out to the turntable's measured rim (MIRACO Far sides kept the rim as rings in a Classic build);
a rectangle, an unverified or non-round rim, or a rim inside the dots leaves the cut alone."""
import numpy as np
from scanner.base_cut import grow_to_rim, removed

RIM = {"verified": True, "radius_mm": 250.3, "band_mm": 1.6, "rim_model": {"round": True}}


def plane(**kw):
    p = {"n": [0, 0, 1], "d": 0.0, "margin": 1.0, "keep_above": True, "centre": [0, 0, 0], "radius_mm": 244.3,
         "outline": {"shape": "circle", "centre": [0, 0], "radius": 244.3}, "x_axis": [1, 0, 0]}
    p.update(kw); return p


def test_round_rim_wider_than_the_dots_widens_the_cut():
    p = plane(); assert grow_to_rim(p, RIM) == 251.9 and p["outline"]["radius"] == 251.9
    rim_top = np.array([[248.0, 0, 0.5], [0, -249.0, -0.5]]); part = np.array([[0, 0, 20.0]])
    assert removed(rim_top, p).all() and not removed(rim_top, plane()).any() and not removed(part, p).any()


def test_left_alone_otherwise():
    for p, s in ((plane(outline={"shape": "rectangle", "size": [300, 200]}), RIM), (plane(), dict(RIM, verified=False)),
                 (plane(), dict(RIM, rim_model={"round": False})), (plane(radius_mm=260.0), RIM)):
        before = dict(p); assert grow_to_rim(p, s) is None and p == before
