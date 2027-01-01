# SPDX-License-Identifier: AGPL-3.0-or-later
"""Learn a bed whose vertical side has dots too: only the dots on top count, and a bed learned from a scanner that
moved says so. Made-up pictures: a round bed with a wall under its rim."""
import json, os, sys

import numpy as np
import pytest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "scanner"))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import bed as B          # noqa: E402
from test_bed import CAL, camera_bed, random_map, rot3          # noqa: E402

R, WALL, DOT = 80.0, 14.0, 3.0


def picture(Bc, M, side, rng, side_depth=0.4, down=6.0):
    """IR and depth, 800 x 600, of a dark round bed (radius R) with dots M on top and dots on its wall, down mm under
    the top at the angles side. side_depth: the share of the wall's pixels with depth."""
    fx, fy, cx, cy = CAL
    u, v = np.meshgrid(np.arange(800, dtype=float), np.arange(600, dtype=float))
    ray = np.stack([(u - cx) / fx, (v - cy) / fy, np.ones_like(u)], -1) @ Bc[:3, :3]; o = -Bc[:3, 3] @ Bc[:3, :3]
    ir = 8 + rng.normal(0, 2, u.shape); d = np.zeros(u.shape)
    t = -o[2] / ray[..., 2]; x, y = o[0] + t * ray[..., 0], o[1] + t * ray[..., 1]
    top = (t > 0) & (np.hypot(x, y) < R)
    dot = top & (np.min([np.hypot(x - a, y - b) for a, b in M], 0) < DOT)
    a = (ray[..., :2] ** 2).sum(-1); b = (ray[..., :2] * o[:2]).sum(-1); q = b * b - a * (o[0] ** 2 + o[1] ** 2 - R * R)
    tw = np.where(q > 0, (-b - np.sqrt(np.maximum(q, 0))) / a, 0); z = o[2] + tw * ray[..., 2]
    wall = ~top & (tw > 0) & (z < 0) & (z > -WALL)
    at = np.arctan2(o[1] + tw * ray[..., 1], o[0] + tw * ray[..., 0])
    on_side = wall & (np.min([np.hypot(R * ((at - s + np.pi) % (2 * np.pi) - np.pi), z + down) for s in side], 0) < DOT)
    ir[top | wall] = 25 + rng.normal(0, 2, int((top | wall).sum())); ir[dot | on_side] = 235
    some = rng.random(u.shape); d[top] = np.where(some < 0.5, t, 0)[top]; d[wall] = np.where(some < side_depth, tw, 0)[wall]
    return np.clip(ir, 0, 255).astype(np.uint8), np.round(d * 10).astype(np.uint16)


def a_map(rng):
    """Ten dots around the rim and seven inside."""
    a = np.arange(10) * 2 * np.pi / 10 + rng.uniform(-.15, .15, 10)
    return np.vstack([(R - 7) * np.stack([np.cos(a), np.sin(a)], 1), random_map(rng, 7, 12, 50, 20.0)])


def learn(rng, M, side, move=lambda i: np.zeros(3), depth=lambda i: 0.4, step=6.0, tilt=40.0):
    Bc0 = camera_bed(rng, tilt_deg=tilt); Bc0[:3, 3] = [84, -20, 450]
    lr = B.BedLearner(CAL, t0=0.0); n = Bc0[:3, 2]; st = None
    for i in range(75):
        Bc = Bc0.copy(); Bc[:3, :3] = rot3(n, np.radians(step * i)) @ Bc0[:3, :3]; Bc[:3, 3] += move(i)
        ir, d = picture(Bc, M, side, rng, depth(i)); st = lr.add(d, ir, t=i / 3)
        if st["state"] in ("done", "failed"): break
    return lr, st


SIDE = np.arange(8) * 2 * np.pi / 8 + .2


@pytest.mark.parametrize("depth", [lambda i: 0.0, lambda i: 0.4 * (i % 3 == 0)])
def test_dots_on_the_vertical_side_are_left_out(depth):
    rng = np.random.default_rng(1); M = a_map(rng); lr, st = learn(rng, M, SIDE, depth=depth)
    assert st["state"] == "done", st
    b = lr.result()
    assert len(b) == len(M) and B.register_maps(M, b.dots).inliers == len(M)
    assert abs(b.radius_mm - R) < 1.5 and B.loose_check(b) is None


def a_bed(rms, name=None, radius=100.0, kind="dots"):
    M = a_map(np.random.default_rng(2))
    return B.BedModel(dots=np.column_stack([M, np.full(len(M), 200), np.full(len(M), rms)]), radius_mm=radius, name=name, kind=kind)


def test_a_bed_with_scattered_dots_says_so():
    assert B.loose_check(a_bed(0.5)) is None
    assert "2.2 mm" in B.loose_check(a_bed(2.2)) and "stand" in B.loose_check(a_bed(2.2))


def test_learn_bed_shows_the_warning(tmp_path, monkeypatch):
    from app2.scan.bed_adapter import ScannerBed
    ad = object.__new__(ScannerBed); ad.closing = False; ad.learner = lr = object(); ad.bed = None
    monkeypatch.setattr(ad, "_install", lambda b, sides: setattr(ad, "bed", b), raising=False)
    msg = ad._learn_result(dict(learner=lr, res=dict(state="done"), bed=a_bed(2.2)), [])[0]
    assert msg.startswith("Bed learned") and "only good to 2.2 mm" in msg


def test_a_dotted_bed_learned_under_the_bare_turntables_name_is_not_measured_against_it():
    bare = B.Outline("circle", (0.0, 0.0), 100.0).to_json()
    b = a_bed(0.5, name="Bare turntable", radius=80.0); b.nominal = bare
    assert B.outline_check(b) is None
    b.name = "Round dot mat"; assert "160 mm across" in B.outline_check(b)


def test_a_frame_whose_ringed_marks_match_nothing_is_still_used(monkeypatch):
    """Bright marks taken for ringed dots, none of them on the map: the frame's plain dots count all the same."""
    rng = np.random.default_rng(4); M = a_map(rng)
    look = B.detect_marks
    def marks(ir, rings=False, stats=None, dim=False):
        dl, fl = look(ir, rings, stats, dim); extra = dl[:1].copy(); extra[0, :2] = [30.0, 30.0]
        return np.vstack([dl, extra]), np.append(np.zeros(len(dl), bool), True)
    monkeypatch.setattr(B, "detect_marks", marks)
    lr, st = learn(rng, M, SIDE)
    assert st["state"] == "done" and len(lr.result()) == len(M)


def test_a_bed_file_from_an_older_version_loads(tmp_path):
    j = a_bed(2.2).to_json(); j["dots"].append([65.0, 60.0, 39, 3.8]); j["quality"] = {"dots": 18}; p = tmp_path / "bed.json"
    p.write_text(json.dumps(j)); b = B.BedModel.load(str(p))
    assert len(b) == len(j["dots"]) and b.radius_mm > 88
