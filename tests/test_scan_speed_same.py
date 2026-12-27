# SPDX-License-Identifier: AGPL-3.0-or-later
"""The quick ways of the scan path give what the plain ways give, value for value, and never by the clock: a busy
computer must not fail these.

Each function that was made quicker is held against a plain version kept here, on made-up pictures and poses, with the
awkward cases: frames taken back, a pose fitted again, a lost frame, another mode, an empty picture, a picture with
depth in one corner only. What a quick way keeps from call to call is dropped when the thing it hangs on changes; that
is tested with it. No real picture and no real calibration is read."""
import os, sys
from collections import deque
from types import SimpleNamespace as NS
import numpy as np
import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
cv2 = pytest.importorskip("cv2")
import app2  # noqa: F401  (puts scanner/ on the path)
import track, table_plane
from app2.scan import (bed_pose, bedcut, color_surface, fmt, framing, motion_seed, preview, range_guide, session, side_plane,
                       turn_coverage)
from app2.scan.bedcut import BELOW_MM, LOW_MM, RIM_MM, BedCut
from track import F, REGISTRATION_MIN_POINTS

CAL = (600.0, 598.0, 395.5, 301.25); SIZE = (600, 800)


def same(a, b, path=""):
    """None when a and b hold the same values (arrays: number type, shape and every element); else where they differ."""
    if isinstance(a, np.ndarray) or isinstance(b, np.ndarray):
        if not (isinstance(a, np.ndarray) and isinstance(b, np.ndarray)) or a.dtype != b.dtype or a.shape != b.shape:
            return "%s: %s against %s" % (path, getattr(a, "dtype", type(a)), getattr(b, "dtype", type(b)))
        return None if np.array_equal(a, b, equal_nan=a.dtype.kind == "f") else "%s: %d values differ" % (path, int((a != b).sum()))
    if isinstance(a, dict) and isinstance(b, dict):
        if set(a) != set(b): return "%s: keys %s" % (path, set(a) ^ set(b))
        return next((d for d in (same(a[k], b[k], "%s.%s" % (path, k)) for k in a) if d), None)
    if isinstance(a, (list, tuple)) and isinstance(b, (list, tuple)):
        if type(a) is not type(b) or len(a) != len(b): return "%s: %r against %r" % (path, type(a), type(b))
        return next((d for d in (same(x, y, "%s[%d]" % (path, i)) for i, (x, y) in enumerate(zip(a, b))) if d), None)
    if type(a) is not type(b): return "%s: %s against %s" % (path, type(a).__name__, type(b).__name__)
    return None if (a == b or (a != a and b != b)) else "%s: %r against %r" % (path, a, b)


# ------------------------------------------------------------------------------------------------ made-up pictures
def rays(shape=SIZE, cal=CAL):
    h, w = shape; u, v = np.meshgrid(np.arange(w, dtype=float), np.arange(h, dtype=float))
    return (u - cal[2]) / cal[0], (v - cal[3]) / cal[1]


def bed_scene(shape=SIZE, cal=CAL, tilt=35.0, distance=330.0, radius=95.0, ball=28.0, at=(10.0, -5.0), wall=None, seed=0):
    """A depth picture (uint16, 0.1 mm) of a round bed seen from above at a tilt, with a ball standing on it and, when
    asked, a wall behind; with a little noise. Returns it with the bed as (n, off, center, radius) in the camera frame."""
    rng = np.random.default_rng(seed); rx, ry = rays(shape, cal); a = np.radians(tilt)
    n = np.array([0.0, -np.sin(a), -np.cos(a)]); center = np.array([0.0, 20.0, distance]); off = float(-n @ center)
    den = rx * n[0] + ry * n[1] + n[2]; t = -off / den; X = np.stack([t * rx, t * ry, t], -1) - center
    z = np.where(np.sqrt(np.maximum((X * X).sum(-1) - (X @ n) ** 2, 0)) <= radius, t, 0.0)
    e1 = np.cross(n, [1.0, 0, 0]); e1 /= np.linalg.norm(e1); c = center + at[0] * e1 + at[1] * np.cross(n, e1) + ball * n
    D = np.stack([rx, ry, np.ones_like(rx)], -1); aa = (D * D).sum(-1); bb = D @ c; disc = bb * bb - aa * (c @ c - ball * ball)
    z = np.where(disc > 0, (bb - np.sqrt(np.maximum(disc, 0))) / aa, z)
    if wall: z = np.where(z == 0, wall, z)
    z = np.where(z > 0, z + rng.normal(0, 0.04, z.shape), 0)
    return np.clip(np.rint(z * 10), 0, 65535).astype(np.uint16), (n, off, center, radius)


def corner(shape=SIZE, rows=70, cols=90, distance=412.0):
    """Depth in the top left corner only: a small patch, the rest of the picture empty."""
    d = np.zeros(shape, np.uint16); d[:rows, :cols] = np.rint((distance + np.add.outer(np.arange(rows), np.arange(cols)) * 0.05) * 10); return d


def pictures():
    d, geo = bed_scene(); far, _ = bed_scene(wall=640.0, seed=2); small, small_geo = bed_scene((400, 640), (430.0, 430.0, 318.0, 203.0), seed=4)
    rng = np.random.default_rng(9); speckle = np.where(rng.random(SIZE) < 0.3, rng.integers(2000, 5000, SIZE), 0).astype(np.uint16)
    row = np.zeros(SIZE, np.uint16); row[300, 60:700] = 3300; column = np.zeros(SIZE, np.uint16); column[20:590, 411] = 2950
    edge = np.zeros(SIZE, np.uint16); edge[200:420, 640:] = 3105; near_edge = np.zeros(SIZE, np.uint16); near_edge[2:300, 2:500] = 2800
    return dict(bed=(d, geo, CAL), wall=(far, geo, CAL), small=(small, small_geo, (430.0, 430.0, 318.0, 203.0)), empty=(np.zeros(SIZE, np.uint16), geo, CAL),
                corner=(corner(), geo, CAL), speckle=(speckle, geo, CAL), row=(row, geo, CAL), column=(column, geo, CAL),
                edge=(edge, geo, CAL), near_edge=(near_edge, geo, CAL), one=(np.where(np.arange(480000).reshape(SIZE) == 201234, 3000, 0).astype(np.uint16), geo, CAL))


PICTURES = pictures()


class Outline:
    """A square bed's outline placed in the camera frame, as bedcut takes one: sdf(P, n, center) > 0 outside."""
    def __init__(self, half=80.0): self.half = half; self.x_axis = np.array([1.0, 0, 0]); self.outline = NS(key=lambda: ("rect", 0, 0, 2 * half, 2 * half, 0.0)); self.reach = half * 1.5
    def sdf(self, P, n, c):
        x = self.x_axis - (self.x_axis @ n) * n; x /= np.linalg.norm(x); y = np.cross(n, x); q = np.asarray(P, float).reshape(-1, 3) - c
        L = np.abs(np.stack([q @ x, q @ y], 1)) - self.half
        return np.linalg.norm(np.maximum(L, 0), axis=1) + np.minimum(L.max(1), 0)


# ------------------------------------------------------------------------------------------------ the turn ring
def plain_ring(side):
    """turn_coverage.snapshot with nothing kept from call to call: every kept frame worked out, on every call."""
    from scanner.bed import HINT_APART_DEG
    from fuse import read_calib
    from pathlib import Path
    bed = turn_coverage._bed(side); count = int(np.ceil(360 / HINT_APART_DEG)); levels = np.full(count, -1, int); counts = np.zeros(count, int)
    out = dict(version=1, source='learned bed and kept poses', slice_deg=360 / count, levels=levels.tolist(), counts=counts.tolist(), degrees=None, frames=0,
               note='Show learned bed dots to measure the turn')
    if bed.get('state') != 'found' or bed.get('B_scan') is None or bed.get('n') is None: return out
    stamps = {s['frame']: s for s in side.stamps if s.get('ok')}
    kept = [(a, b, M) for a, b, M in side.entries if fmt.frame_name(a, b) in stamps]
    if not kept: return out
    try: cal = read_calib(str(Path(side.folder) / 'param/Pl.bin'))
    except (OSError, ValueError): cal = None
    B = np.asarray(bed['B_scan'], float); phases = []; first = None; accepted = []
    for a, b, M in kept:
        R = (np.asarray(M) @ F)[:3, :3]; n, x = R.T @ B[:3, 2], R.T @ B[:3, 0]
        if first is None: first = (n.copy(), x.copy())
        ref = first[1] - n * (first[1] @ n); norm = np.linalg.norm(ref)
        if norm <= np.finfo(float).eps: continue
        ref /= norm; phases.append(np.degrees(np.arctan2(n @ np.cross(ref, x), ref @ x))); accepted.append((a, b, M))
    if phases:
        angles = np.degrees(np.unwrap(np.radians(phases)))
        for angle, (a, b, M) in zip(angles, accepted):
            stamp = stamps[fmt.frame_name(a, b)]; mode = stamp.get('scan_mode') or getattr(side, 'scan_profile', {}).get('mode')
            profile = dict(distance_bands=stamp['capture_bands']) if stamp.get('capture_bands') else range_guide.measured_profile(mode) if mode in ('near', 'far') else None
            z = turn_coverage._distance(side, stamp, M, bed, cal) if profile is not None else None
            level = -2 if z is None else int(range_guide.distance_levels(np.asarray([z]), profile)[0])
            i = int(np.floor((angle % 360) / out['slice_deg'])) % count
            if counts[i] == 0: levels[i] = level
            elif level >= 0: levels[i] = max(levels[i], level)
            counts[i] += 1
        out.update(levels=levels.tolist(), counts=counts.tolist(), degrees=float(abs(angles[-1] - angles[0])), frames=int(counts.sum()),
                   note='Gaps need kept frames; color is the best distance band reached')
    return out


def turned(deg, tilt=0.0):
    a, t = np.radians(deg), np.radians(tilt); T = np.eye(4); T[:2, :2] = [[np.cos(a), -np.sin(a)], [np.sin(a), np.cos(a)]]
    X = np.eye(4); X[1:3, 1:3] = [[np.cos(t), -np.sin(t)], [np.sin(t), np.cos(t)]]; return X @ T @ F


def ring_side(tmp_path, frames=60):
    bands = lambda: [dict(lo=150, hi=220, state='usable depth'), dict(lo=220, hi=300, state='strong depth'), dict(lo=300, hi=380, state='usable depth')]
    stamps = [dict(frame=fmt.frame_name(0, i), ok=True, part_distance_mm=160.0 + 4 * (i % 50), capture_bands=bands(), scan_mode='near') for i in range(frames)]
    entries = [(0, i, turned(3.1 * i, tilt=0.02 * i)) for i in range(frames)]
    bed = dict(state='found', B_scan=np.eye(4).tolist(), n=[0, 0, 1], off=-400)
    side = NS(folder=str(tmp_path), cache=str(tmp_path / 'cache'), entries=[], stamps=[], scan_profile=dict(mode='near'), bed=NS(sb=NS(to_json=lambda: bed)))
    return side, stamps, entries, bed


def test_the_turn_ring_is_the_plain_ring_through_a_side_that_grows_goes_back_and_is_fitted_again(tmp_path):
    side, stamps, entries, bed = ring_side(tmp_path); asked = []
    def check(what):
        got, plain = turn_coverage.snapshot(side), plain_ring(side); asked.append(what)
        assert same(got, plain) is None, (what, same(got, plain))
        return got
    assert check("no frames yet")["frames"] == 0
    for k in (1, 2, 9, 30, 31, 60): side.stamps = stamps[:k]; side.entries = entries[:k]; out = check("grown to %d" % k)
    assert out["frames"] == 60 and out["degrees"] > 150 and max(out["levels"]) == 2
    check("asked again with nothing new")
    side.stamps = stamps[:40]; side.entries = entries[:40]; assert check("Back: frames off the end")["frames"] == 40
    side.stamps = stamps[:40] + [dict(s, frame=fmt.frame_name(1, i)) for i, s in enumerate(stamps[40:50])]
    side.entries = entries[:40] + [(1, i, turned(140 + 5 * i)) for i in range(10)]; check("other frames after the Back")
    refit = list(side.entries); refit[20] = (0, 20, turned(77.0)); side.entries = refit; check("a pose fitted again")
    refit[21][2][:] = turned(81.0); check("a pose changed in place")
    side.stamps = [dict(s) for s in side.stamps]; side.stamps[7]["ok"] = False; check("a lost frame")
    side.stamps[9]["part_distance_mm"] = 250.0; check("the stamps read again, one distance another")
    side.stamps[11]["part_distance_mm"] = None; check("a frame with no distance (and no depth file to read one from)")
    side.stamps[12]["capture_bands"] = None; side.stamps[13]["capture_bands"] = None; side.stamps[13]["scan_mode"] = None; check("frames with no bands of their own")
    side.scan_profile = dict(mode="far"); check("another mode")
    side.scan_profile = dict(mode="macro"); check("a mode with no measured bands")
    side.stamps[14]["capture_bands"] = [dict(lo=0, hi=1000, state='strong depth')]; check("other bands for a frame")
    side.entries = side.entries[3:]; side.stamps = side.stamps[3:]; check("the first frames gone: every turn is from another start")
    bed["B_scan"] = turned(12.0, tilt=3.0).tolist(); check("the bed placed anew")
    bed["state"] = "auto"; assert check("the bed lost")["frames"] == 0
    bed["state"] = "found"; check("and found again")
    side.entries[5][2][0, 0] = np.nan
    with pytest.raises(ValueError): plain_ring(side)
    with pytest.raises(ValueError): turn_coverage.snapshot(side)                       # a broken pose stops both the same way


def test_the_turn_ring_works_out_only_new_and_changed_frames(tmp_path, monkeypatch):
    side, stamps, entries, bed = ring_side(tmp_path); phased, leveled = [], []; phase, levels = turn_coverage._phase, turn_coverage.distance_levels
    monkeypatch.setattr(turn_coverage, "_phase", lambda M, B, x0: (phased.append(1), phase(M, B, x0))[1])
    monkeypatch.setattr(turn_coverage, "distance_levels", lambda z, profile: (leveled.append(1), levels(z, profile))[1])
    def ask(): del phased[:], leveled[:]; turn_coverage.snapshot(side); return len(phased), len(leveled)
    side.stamps = stamps[:30]; side.entries = entries[:30]; assert ask() == (30, 30)
    assert ask() == (0, 0)                                                              # nothing new: nothing worked out
    side.stamps = stamps[:33]; side.entries = entries[:33]; assert ask() == (3, 3)       # three frames more
    side.entries = list(side.entries); side.entries[4] = (0, 4, turned(50.0)); assert ask() == (1, 0)      # one pose fitted again
    side.stamps[6]["part_distance_mm"] = 301.0; assert ask() == (0, 1)                  # one distance read anew
    side.stamps = stamps[:20]; side.entries = side.entries[:20]; assert ask() == (0, 0)  # Back
    side.stamps = stamps[:33]; side.entries = entries[:33]; assert ask() == (14, 13)     # Forward: the frames that had left, and the one whose pose is the old one again
    side.entries = side.entries[1:]; assert ask() == (32, 0)                            # another first frame: every turn again
    bed["B_scan"] = turned(5.0).tolist(); assert ask() == (32, 0)                       # another bed: every turn again
    other = NS(**{**side.__dict__}); other.__dict__.pop("_turn_frames"); del phased[:]; turn_coverage.snapshot(other); assert len(phased) == 32      # a new side starts with nothing


# ------------------------------------------------------------------------------------------------ the spin axis and the dial
def test_a_scanning_sides_spin_axis_and_dial_are_the_plain_ones_and_its_point_sum_follows_the_list():
    rng = np.random.default_rng(3); live = side_plane.SidePlane()
    def plain(): p = table_plane.SidePlane(); p.centres = live.centres; p.pts = live.pts; return p
    def check(what):
        a, b = plain().spin_axis(), live.spin_axis(); assert (a is None and b is None) or same(a, b) is None, what
        assert same(plain().turned_deg(), live.turned_deg()) is None, what
        if live.pts: assert same(np.concatenate(live.pts).mean(0)[None] if sum(map(len, live.pts)) else np.zeros((0, 3), np.float32), live._point_mean()) is None, what
        return b
    def add(i):
        a = i * 0.011; live.centres.append(np.array([300 * np.cos(a), 40 + rng.normal(0, .2), 300 * np.sin(a)]))
        live.pts.append((rng.normal(0, 40, (0 if i % 7 == 3 else int(rng.integers(1, 1500)), 3)) + [0, -60, 0]).astype(np.float32))
    assert check("no frames") is None
    for i in range(400):
        add(i)
        if i < 12 or i % 37 == 0: check("grown to %d" % (i + 1))
    axis = check("a long side"); assert axis is not None and axis[1] > 0.99                   # from the points up to the camera
    del live.pts[-60:]; del live.centres[-60:]; check("Back")
    for i in range(340, 420): add(i + 1000)
    check("other frames after the Back"); assert live._summed[0] == len(live.pts) and live._summed[1] is live.pts[-1]
    kept = live._summed; check("asked again"); assert live._summed[2] is kept[2]             # nothing new: the sum stands
    live.pts[5] = live.pts[5] + np.float32(900); live.pts[-1] = live.pts[-1].copy(); check("the list rebuilt")
    flipped = side_plane.SidePlane(); flipped.centres = list(live.centres); flipped.pts = [p + np.float32([0, 400, 0]) for p in live.pts]
    assert flipped.spin_axis()[1] < -0.99 and same(flipped.spin_axis(), table_plane.SidePlane.spin_axis(flipped)) is None      # the points above the camera
    empty = side_plane.SidePlane(); empty.centres = list(live.centres); empty.pts = [np.zeros((0, 3), np.float32) for _ in live.pts]
    assert same(empty.spin_axis(), table_plane.SidePlane.spin_axis(empty)) is None            # no points at all: no way to tell, the same answer
    copy = live.snapshot(); assert type(copy) is table_plane.SidePlane and same(copy.spin_axis(), live.spin_axis()) is None


# ------------------------------------------------------------------------------------------------ the 3D view's surface
def plain_lookup(src, values, dst, missing, mm=2.0):
    values = np.asarray(values); out = np.full(len(dst), missing, values.dtype); todo = np.arange(len(dst))
    for shift in (0.0, mm / 2):
        def keys(Q):
            Q = np.floor((np.asarray(Q, np.float64) + shift) / mm).astype(np.int64); return (Q[:, 0] * 73856093) ^ (Q[:, 1] * 19349663) ^ (Q[:, 2] * 83492791)
        ks = keys(src); order = np.argsort(ks, kind='stable'); ks = ks[order]; kd = keys(np.asarray(dst)[todo])
        i = np.clip(np.searchsorted(ks, kd), 0, len(ks) - 1); hit = ks[i] == kd
        out[todo[hit]] = values[order[i[hit]]]; todo = todo[~hit]
        if not len(todo): break
    return out


def plain_surface(surface, payload, plane):
    """What the session adds to a cloud for the lit surface: the base cut, then each vertex's level and band."""
    V, N, Fc = surface
    if plane is not None:
        keep = V @ np.asarray(plane[0], np.float32) + np.float32(plane[1]) > LOW_MM
        if not keep.all():
            tri = keep[Fc].all(1); Fc = Fc[tri]; used = np.zeros(len(V), bool); used[Fc.ravel()] = True
            remap = np.cumsum(used) - 1; V, N, Fc = V[used], N[used], remap[Fc].astype(np.int32)
    if not len(Fc): return dict(surface_soon=True)
    return dict(V=V, VN=N, F=Fc, VL=plain_lookup(payload['P'], payload['L'], V, 0), VB=plain_lookup(payload['P'], payload['B'], V, 255))


def test_the_live_surface_and_its_cell_lookups_are_the_plain_ones():
    rng = np.random.default_rng(5); P = rng.uniform(-40, 40, (30000, 3)).astype(np.float32); L = rng.integers(0, 3, len(P)).astype(np.uint8); B = rng.integers(0, 4, len(P)).astype(np.uint8)
    V = np.concatenate([P[::3] + rng.normal(0, 0.4, (len(P[::3]), 3)).astype(np.float32), rng.uniform(60, 90, (500, 3)).astype(np.float32)]); N = rng.normal(0, 1, V.shape).astype(np.float32)
    Fc = rng.integers(0, len(V), (25000, 3)).astype(np.int32)
    for values, missing in ((L, 0), (B, 255), (rng.normal(0, 1, len(P)), -1.0), (L.astype(np.int32), 7)):
        assert same(session.cell_lookup(P, values, V, missing), plain_lookup(P, values, V, missing)) is None
    both = session.cell_lookups(P, (L, B, B[::-1]), V, (0, 255, 9)); assert len(both) == 3
    for got, (values, missing) in zip(both, ((L, 0), (B, 255), (B[::-1], 9))): assert same(got, plain_lookup(P, values, V, missing)) is None
    assert same(session.cell_lookups(P, (L,), V[:0], (0,))[0], plain_lookup(P, L, V[:0], 0)) is None           # nothing to look up
    for what, plane, remove, surface in (("some of the mesh under the bed", (np.array([0.0, 0, 1]), 10.0), True, (V, N, Fc)),
                                         ("all of it under the bed", (np.array([0.0, 0, 1]), -500.0), True, (V, N, Fc)),
                                         ("none of it under the bed", (np.array([0.0, 0, 1]), 500.0), True, (V, N, Fc)),
                                         ("no bed", None, True, (V, N, Fc)), ("the base stays in", (np.array([0.0, 0, 1]), 10.0), False, (V, N, Fc)),
                                         ("a mesh with no triangles", None, True, (V, N, Fc[:0]))):
        payload = dict(P=P, L=L, B=B); me = NS(host=NS(surface=lambda: surface, trk=None), remove_base=remove, _base_plane=lambda sd: plane)
        session.ScanSession._add_surface(me, None, payload); added = {k: v for k, v in payload.items() if k not in ("P", "L", "B")}
        assert same(added, plain_surface(surface, dict(P=P, L=L, B=B), plane if remove else None)) is None, what
        if "F" in added: assert added["F"].dtype == np.int32 and (not len(added["F"]) or added["F"].max() < len(added["V"]))


# ------------------------------------------------------------------------------------------------ the flat scene, asked once a frame
def test_flat_scene_is_worked_out_once_a_frame_and_again_for_anything_else(monkeypatch):
    asked = []; real = bed_pose.flat_scene
    monkeypatch.setattr(bed_pose, "flat_scene", lambda d, cal, hit, model: (asked.append(1), real(d, cal, hit, model))[1])
    d, (n, off, center, radius) = bed_scene(ball=0.0); part, _ = bed_scene()
    hit = NS(n=n, off=off, centre=center); model = NS(radius_mm=radius, kind="plane", map2d=[])
    guide = bed_pose.BedPoseGuide()
    assert guide.flat(d, CAL, hit, model) and guide.flat(d, CAL, hit, model) and len(asked) == 1       # the second ask is the kept answer
    assert not guide.flat(part, CAL, hit, model) and len(asked) == 2                            # another picture
    assert not guide.flat(part, CAL, NS(n=n, off=off, centre=center), model) and len(asked) == 3            # another hit
    assert not guide.flat(part, CAL, guide._flat[1], NS(radius_mm=radius)) and len(asked) == 4             # another bed
    assert not guide.flat(part, (601.0,) + CAL[1:], guide._flat[1], guide._flat[2]) and len(asked) == 5    # another calibration
    assert guide.flat(d, CAL, hit, model) and len(asked) == 6
    d[:] = part                                                                                 # the next frame arrives in the same array
    side = NS(ps=0, bed=NS(sb=NS(bed=model, hints_off=lambda ps: False)))
    assert guide.step(NS(cal=CAL), side, d, None, None) is False and guide._flat is None         # a step starts with nothing kept
    assert not guide.flat(d, CAL, hit, model) and len(asked) == 7


def test_before_step_asks_the_guide_for_the_answer_its_step_has_just_worked_out(monkeypatch):
    from app2.scan.bed_adapter import ScannerBed
    asked = []; real = bed_pose.flat_scene
    monkeypatch.setattr(bed_pose, "flat_scene", lambda d, cal, hit, model: (asked.append(1), real(d, cal, hit, model))[1])
    d, (n, off, center, radius) = bed_scene(ball=0.0); model = NS(radius_mm=radius); hit = NS(n=n, off=off, centre=center)
    guide = bed_pose.BedPoseGuide(); guide.last_hit = hit
    monkeypatch.setattr(guide, "step", lambda hook, side, d, ir, tracker, resume=False: (guide.flat(d, hook.cal, hit, model), False)[1])   # a step that gives no hint
    hook = ScannerBed.__new__(ScannerBed); hook.cal = CAL; tracker = NS(marker_required=False, marker_hint=lambda *a: None)
    side = NS(ps=0, idx=5, bed=NS(off_pass=None, sb=NS(bed=model), pose_guide=guide), scan_profile={})
    hook.before_step(side, d, None, tracker, dict(ok=True))
    assert tracker.marker_required and len(asked) == 1


# ------------------------------------------------------------------------------------------------ the framing check
def plain_analyze(depth, cal, geo=None, cut=None, dots=None, ir=None):
    """framing.analyze as it reads: every pass over the picture made anew."""
    depth_noise, bounds, depth_steps = framing.depth_noise, framing.bounds, framing.depth_steps
    valid = depth > 0; v, u = np.nonzero(valid); z = depth[v, u].astype(float) * .1
    mask = valid.copy(); source = 'coverage'; sigma = depth_noise(depth, valid)
    if geo is not None:
        n, off, center, rim = geo; n = np.asarray(n, float)
        P = np.column_stack([(u - cal[2]) * z / cal[0], (v - cal[3]) * z / cal[1], z])
        above = P @ n + float(off) > LOW_MM + 3 * sigma; seed = above.copy()
        if center is not None and rim is not None: seed &= BedCut._sd(P, n, np.asarray(center), rim) <= RIM_MM
        mask[:] = False; mask[v[above], u[above]] = True
        if dots is not None:
            for x, y, radius in np.asarray(dots).reshape(-1, 3): cv2.circle(mask.view(np.uint8), (round(x), round(y)), int(np.ceil(radius)), 0, -1)
        mask &= ~depth_steps(depth, valid)
        count, labels, stats, _ = cv2.connectedComponentsWithStats(mask.astype(np.uint8), 8)
        anchors = np.bincount(labels[v[seed], u[seed]], minlength=count); anchors[0] = 0
        ids = np.flatnonzero((anchors > 0) & (stats[:, cv2.CC_STAT_AREA] >= REGISTRATION_MIN_POINTS))
        mask = np.isin(labels, ids) if len(ids) else np.zeros(depth.shape, bool); source = 'part'
    rect = bounds(mask, trim=source != 'part'); points = int(mask.sum()); span = None; center_mm = None; fill = 0.; clipped = False; centred = False
    uncertainty = None; center_px = None; observed_span = None; hull = None; diagonal = None
    if rect is not None:
        v, u = np.nonzero(mask); z = depth[mask].astype(float) * .1; sigma = depth_noise(depth, mask)
        span = [max(.1, float(z.min()) - 3 * sigma), float(z.max()) + 3 * sigma] if source == 'part' else [max(.1, float(np.percentile(z, 1)) - 3 * sigma), float(np.percentile(z, 99)) + 3 * sigma]
        center_mm = float(np.median(z)); diagonal = float(np.linalg.norm([np.ptp(u) * center_mm / cal[0], np.ptp(v) * center_mm / cal[1], np.ptp(z)]))
        center_px = [float(u.mean()), float(v.mean())]; observed_span = [float(z.min()), float(z.max())]; h, w = depth.shape
        hull = cv2.convexHull(np.column_stack([u, v]).astype(np.int32)); roi = np.zeros(depth.shape, np.uint8); cv2.fillConvexPoly(roi, hull, 1)
        fill = points / max(int(roi.sum()), 1)
        if source == 'part':
            front = depth[roi.astype(bool) & valid].astype(float) * .1
            if front.size: span[0] = max(.1, min(span[0], float(front.min()) - 3 * sigma)); observed_span[0] = min(observed_span[0], float(front.min()))
        uncertainty = np.maximum(max(1., 3 * sigma / (center_mm / min(cal[:2]))), 3 * np.array([u.std(), v.std()]) / np.sqrt(points))
        center = np.array([w // 2, h // 2]); centred = bool(np.all(np.abs(np.array([u.mean(), v.mean()]) - center) <= np.array([u.std(), v.std()])))
        clipped = bool(u.min() == 0 or v.min() == 0 or u.max() == w - 1 or v.max() == h - 1); exposure = None
        if ir is not None and ir.shape == depth.shape:
            values = ir[roi.astype(bool)]; limits = np.iinfo(ir.dtype)
            exposure = dict(dark_share=float(np.mean(values == limits.min)), clipped_share=float(np.mean(values == limits.max)), median=float(np.median(values)))
    else: exposure = None
    bed_distance = None
    if geo is not None and center_px is not None:
        ray = np.array([(center_px[0] - cal[2]) / cal[0], (center_px[1] - cal[3]) / cal[1], 1.]); den = float(np.asarray(geo[0]) @ ray)
        if den: bed_distance = float(-geo[1] / den)
    lo, hi = sorted(cut) if cut is not None else (0, np.inf)
    in_cut = valid & (depth * .1 >= lo) & (depth * .1 <= hi)
    background = int((in_cut & ~mask).sum()); kept = int((in_cut & mask).sum())
    cut_off = bool(span is not None and (span[0] < lo or span[1] > hi))
    return dict(source=source, rect=rect, mask=mask, cal=tuple(cal), bed_plane=None if geo is None else dict(normal=np.asarray(geo[0]).tolist(), offset_mm=float(geo[1]), center_mm=None if geo[2] is None else np.asarray(geo[2]).tolist(), radius_mm=float(geo[3]) if geo[3] is not None and np.isscalar(geo[3]) else None),
                depth_size=[depth.shape[1], depth.shape[0]], points=points, valid_pixels=int(valid.sum()), diagonal_mm=diagonal, fill=float(fill), bed_distance_mm=bed_distance, depth_mm=center_mm, range_mm=span,
                noise_mm=sigma, centered=centred, clipped=clipped, cut_off=cut_off, support_hull=None if hull is None else hull.reshape(-1, 2), center_px=center_px, observed_range_mm=observed_span,
                uncertainty_px=uncertainty, background_pixels=background, kept_part_pixels=kept, exposure=exposure)


@pytest.mark.parametrize("name", sorted(PICTURES))
def test_the_framing_check_is_the_plain_one(name):
    depth, geo, cal = PICTURES[name]; rng = np.random.default_rng(1); n, off, center, radius = geo; found = 0
    ir = np.clip(rng.normal(90, 80, depth.shape), 0, 255).astype(np.uint8); ir[::2, ::2] = 0
    beds = (None, geo, (n, off, None, None), (n, off, center, Outline()), (n, off - 400.0, center, radius))       # no bed, a round one, a bare plane, a square one, one far below
    cuts = (None, (0, 2000), (300.0, 335.5), (335.5, 300.0), (329.95, 330.05), (7000, 9000), (0, np.inf), (np.nan, 500), (100, np.nan))
    lights = (ir, None, ir.astype(np.uint16) * 257, ir[:-1], np.zeros_like(ir), np.full_like(ir, 255), ir.astype(np.int16))
    dots = np.array([[380.0, 300.0, 9.0], [420.5, 330.2, 6.5], [5.0, 5.0, 12.0]])
    for i, bed in enumerate(beds):
        for j, cut in enumerate(cuts if i < 2 else cuts[:3]):
            for light in (lights if (i < 2 and j == 0) else lights[:1]):
                for spots in ((None, dots) if (bed is not None and j == 0) else (None,)):
                    got = framing.analyze(depth, cal, bed, cut, spots, light); plain = plain_analyze(depth, cal, bed, cut, spots, light)
                    assert same(got, plain) is None, (name, i, j, same(got, plain)); found += got["rect"] is not None
    assert found or name in ("empty", "one")


def test_the_hull_of_a_mask_is_the_hull_of_each_rows_first_and_last_pixel():
    """The framing check hands OpenCV only the ends of each row. Shapes with straight and slanted sides, single pixels
    and lone rows give the hull of all their pixels, corner for corner."""
    rng = np.random.default_rng(11); masks = []
    for _ in range(60):
        m = np.zeros((120, 160), np.uint8)
        for _ in range(int(rng.integers(1, 5))):
            kind = rng.integers(0, 4); a, b = rng.integers(5, 150, 2), rng.integers(5, 110, 2)
            if kind == 0: cv2.rectangle(m, (int(a.min()), int(b.min())), (int(a.max()), int(b.max())), 1, -1)
            elif kind == 1: cv2.circle(m, (int(a[0]), int(b[0])), int(rng.integers(1, 40)), 1, -1)
            elif kind == 2: cv2.line(m, (int(a[0]), int(b[0])), (int(a[1]), int(b[1])), 1, int(rng.integers(1, 4)))
            else: m[int(b[0]), int(a[0])] = 1
        masks.append(m); masks.append(m & (rng.random(m.shape) < 0.3).astype(np.uint8))
    line = np.zeros((120, 160), np.uint8); line[60, 10:150] = 1; masks += [line, line.T.copy(), np.eye(120, 160, dtype=np.uint8), np.eye(120, 160, dtype=np.uint8)[::-1].copy()]
    dot = np.zeros((120, 160), np.uint8); dot[0, 0] = 1; two = dot.copy(); two[119, 159] = 1; masks += [dot, two, np.ones((120, 160), np.uint8)]
    for m in masks:
        v, u = np.nonzero(m)
        if not len(v): continue
        first = np.flatnonzero(np.r_[True, v[1:] != v[:-1]]); ends = np.unique(np.r_[first, first[1:] - 1, len(v) - 1])
        assert same(cv2.convexHull(np.column_stack([u, v]).astype(np.int32)), cv2.convexHull(np.column_stack([u[ends], v[ends]]).astype(np.int32))) is None


def test_the_range_test_and_the_counted_median_are_the_plain_ones():
    rng = np.random.default_rng(2); depth = rng.integers(0, 65536, (300, 400)).astype(np.uint16); depth[rng.random(depth.shape) < 0.3] = 0; depth[0, :4] = (0, 1, 65535, 3000)
    edges = [0, 0.1, 0.05, 99.95, 100.0, 100.05, 300.0, 300.1, 6553.5, 6553.6, 7000, -5, np.inf, -np.inf, np.nan, 0.30000000000000004, 123.4, 123.45]
    for lo in edges:
        for hi in edges:
            assert same(framing.in_range(depth, lo, hi), (depth > 0) & (depth * .1 >= lo) & (depth * .1 <= hi)) is None, (lo, hi)
    wide = depth.astype(np.int32); assert same(framing.in_range(wide, 100, 300), (wide > 0) & (wide * .1 >= 100) & (wide * .1 <= 300)) is None      # not a 16-bit picture: the plain test
    for n in (1, 2, 3, 4, 7, 500, 501, 4096):
        for top in (2, 256, 511):
            values = rng.integers(0, top, n); assert framing.counted_median(np.bincount(values, minlength=top)) == float(np.median(values)), (n, top)
    assert framing.counted_median(np.bincount(np.array([3, 3, 3, 200]))) == 3.0 and framing.counted_median(np.bincount(np.array([0, 255]), minlength=256)) == 127.5


# ------------------------------------------------------------------------------------------------ the IR picture
def plain_ir_view(d, irl, cal, lost_now, geo, dots, cut=None, aim=True, outside_below_mm=None):
    """preview.ir_view as it reads: the tinted pixels pulled out, widened, worked on and put back."""
    H, W = irl.shape; ir = cv2.cvtColor(np.ascontiguousarray(irl), cv2.COLOR_GRAY2RGB)
    if cut is not None and len(cut): f = ir.reshape(-1, 3); f[cut] = (f[cut].astype(np.uint16) // 3 + preview.CUT_DIM // 3).astype(np.uint8)
    keep = d > 0; tint = preview.DEPTH_TINT
    ir[keep] = (ir[keep].astype(np.uint16) * tint[0] // 10 + tint[1]).clip(0, 255).astype(np.uint8)
    if geo is not None:
        nc, oc, cen, rad_ = geo
        rx = (np.arange(W, dtype=np.float32) - cal[2]) / cal[0]; ry = (np.arange(H, dtype=np.float32) - cal[3]) / cal[1]
        den = rx[None, :] * nc[0] + ry[:, None] * nc[1] + nc[2]; on = keep & (d.astype(np.float32) * 0.1 * den + oc < LOW_MM)
        if cen is not None and rad_ is not None and on.any():
            v, u = np.nonzero(on); z = d[v, u].astype(np.float64) * 0.1; P = np.column_stack([rx[u] * z, ry[v] * z, z])
            over = BedCut._sd(P, np.asarray(nc, np.float64), np.asarray(cen, np.float64), rad_) < RIM_MM
            threshold = bedcut.OUTSIDE_BELOW_MM if outside_below_mm is None else outside_below_mm
            low = (P @ np.asarray(nc, np.float64) + oc < -threshold) if threshold > 0 else np.zeros(len(P), bool)
            on[v[~(over | low)], u[~(over | low)]] = False
        ir[on] = (ir[on].astype(np.uint16) // 2 + np.array([80, 0, 110], np.uint16)).clip(0, 255).astype(np.uint8)
        if cen is not None and rad_ is not None:
            if hasattr(rad_, "ring"): ring = rad_.ring(nc, cen, 120); ring = np.vstack([ring, ring[:1]])
            else:
                e1 = np.cross(nc, [1.0, 0, 0]); e1 /= np.linalg.norm(e1); e2 = np.cross(nc, e1); ang = np.linspace(0, 2 * np.pi, 121)
                ring = cen + rad_ * (np.cos(ang)[:, None] * e1 + np.sin(ang)[:, None] * e2)
            z = np.maximum(ring[:, 2], 1e-6); px = np.stack([ring[:, 0] / z * cal[0] + cal[2], ring[:, 1] / z * cal[1] + cal[3]], 1)
            for k in range(0, 120, 2):
                if ring[k, 2] > 20 and ring[k + 1, 2] > 20 and np.abs(px[k]).max() < 4000 and np.abs(px[k + 1]).max() < 4000:
                    cv2.line(ir, tuple(int(v) for v in px[k]), tuple(int(v) for v in px[k + 1]), (200, 90, 255), 2, cv2.LINE_AA)
    if dots is not None:
        for (cx_, cy_, r_), m_ in zip(dots[0], dots[1]): cv2.circle(ir, (int(cx_), int(cy_)), int(1.6 * r_ + 4), (60, 230, 60) if m_ else (150, 150, 150), 2, cv2.LINE_AA)
    if aim: preview.cross(ir, (W // 2, H // 2))
    return ir


@pytest.mark.parametrize("name", sorted(PICTURES))
def test_the_ir_picture_is_the_plain_one(name):
    d, geo, cal = PICTURES[name]; rng = np.random.default_rng(6); n, off, center, radius = geo
    irl = rng.integers(0, 256, d.shape).astype(np.uint8); irl[:40] = 255; irl[40:80] = 0; cut = np.sort(rng.choice(d.size, 5000, replace=False))
    dots = ([(100.0, 120.0, 5.0), (300.2, 200.7, 8.0)], [True, False])
    cases = [dict(geo=None, dots=None), dict(geo=geo, dots=dots, cut=cut), dict(geo=(n, off, None, None), dots=None, cut=cut[:0]), dict(geo=geo, dots=None, aim=False, outside_below_mm=0),
             dict(geo=geo, dots=None, outside_below_mm=4.0), dict(geo=(n, off + 30.0, center, radius), dots=dots, cut=cut)]
    for kw in cases:
        geo_, dots_ = kw.pop("geo"), kw.pop("dots")
        assert same(preview.ir_view(d, irl, cal, False, geo_, dots_, **kw), plain_ir_view(d, irl, cal, False, geo_, dots_, **kw)) is None, (name, kw)
    view = irl[:, ::-1]; assert same(preview.ir_view(d, view, cal, False, geo, dots, cut), plain_ir_view(d, view, cal, False, geo, dots, cut)) is None        # a picture that is not one block of memory
    deep = irl.astype(np.uint16) * 3                                                                                 # not an 8-bit picture: the plain way
    assert same(preview.ir_view(d, deep, cal, False, geo, None, aim=False), plain_ir_view(d, deep, cal, False, geo, None, aim=False)) is None


def test_the_tint_tables_hold_the_tints_for_every_value():
    values = np.arange(256, dtype=np.uint8)[:, None].repeat(3, 1)
    assert same(preview.DEPTH_TABLE.reshape(256, 3), (values.astype(np.uint16) * preview.DEPTH_TINT[0] // 10 + preview.DEPTH_TINT[1]).clip(0, 255).astype(np.uint8)) is None
    assert same(preview.PLATTER_TABLE.reshape(256, 3), (values.astype(np.uint16) // 2 + np.array([80, 0, 110], np.uint16)).clip(0, 255).astype(np.uint8)) is None


# ------------------------------------------------------------------------------------------------ turning the pictures upright
def test_upright_pictures_are_the_plain_quarter_turns():
    rng = np.random.default_rng(8)
    shapes = [rng.integers(0, 256, s).astype(t) for s, t in (((40, 64, 3), np.uint8), ((40, 64), np.uint8), ((41, 63, 4), np.uint8), ((40, 64, 1), np.uint8), ((40, 64, 2), np.uint8),
                                                          ((40, 64, 3), np.uint16), ((40, 64, 3), np.float32), ((40, 64), bool), ((1, 9, 3), np.uint8))]
    shapes.append(shapes[0][::2, ::-1]); shapes.append(np.asfortranarray(shapes[0]))                 # a view, and a picture stored column by column
    for k in range(-1, 6):
        up = preview.Upright(k)
        for i, a in enumerate(shapes):
            got = up.image("p%d" % i, a); plain = np.ascontiguousarray(np.rot90(a, -(k % 4))) if k % 4 else a
            assert same(got, plain) is None and got.flags.c_contiguous == plain.flags.c_contiguous, (k, i)
            assert up.image("p%d" % i, a) is got                                                     # the same picture in gives the same object out
            assert (got is a) == (k % 4 == 0)
        wide = shapes[0]; got = up.image("color", wide, aspect=2.0)
        plain = cv2.resize(wide, (64, 32), interpolation=cv2.INTER_AREA); assert same(got, np.ascontiguousarray(np.rot90(plain, -(k % 4))) if k % 4 else plain) is None
    assert preview.Upright(1).image("none", None) is None


# ------------------------------------------------------------------------------------------------ the color JPEG
def plain_decode(jpeg):
    W, H = preview.W, preview.H; raw = np.frombuffer(jpeg, np.uint8); im = cv2.imdecode(raw, cv2.IMREAD_REDUCED_COLOR_2)
    if im is None or im.shape[1] < W or im.shape[0] < H: im = cv2.imdecode(raw, cv2.IMREAD_COLOR)
    if im is None: raise ValueError("color frame is not a JPEG")
    return cv2.cvtColor(cv2.resize(im, (W, H), interpolation=cv2.INTER_AREA), cv2.COLOR_BGR2RGB)


def jpeg(w, h, *flags, gray=False, seed=0):
    rng = np.random.default_rng(seed); small = rng.integers(0, 256, (max(2, h // 40), max(2, w // 40)) + (() if gray else (3,))).astype(np.uint8)
    ok, data = cv2.imencode(".jpg", cv2.resize(small, (w, h), interpolation=cv2.INTER_CUBIC), list(flags)); assert ok
    return data.tobytes()


def turned_by_its_tag(data, orientation=6):
    """The same JPEG with an orientation tag: the decoder hands such a picture over turned."""
    tag = b"Exif\x00\x00II*\x00\x08\x00\x00\x00\x01\x00\x12\x01\x03\x00\x01\x00\x00\x00" + bytes([orientation, 0, 0, 0]) + b"\x00\x00\x00\x00"
    return data[:2] + b"\xff\xe1" + (len(tag) + 2).to_bytes(2, "big") + tag + data[2:]


def test_the_color_picture_is_decoded_once_and_is_the_plain_one(monkeypatch):
    sizes = [(2000, 1500), (1280, 800), (1600, 1200), (1601, 1201), (1599, 1199), (1598, 1198), (800, 600), (640, 480), (1500, 2000), (3000, 700), (801, 4000)]
    made = {s: jpeg(*s, seed=i) for i, s in enumerate(sizes)}
    made["progressive"] = jpeg(1280, 800, cv2.IMWRITE_JPEG_PROGRESSIVE, 1); made["gray"] = jpeg(1280, 800, gray=True); made["gray big"] = jpeg(2000, 1500, gray=True)
    made["restarts"] = jpeg(1280, 800, cv2.IMWRITE_JPEG_RST_INTERVAL, 4)
    for size in ((3000, 1000), (1300, 1700), (1700, 1300), (1280, 800)): made[("turned",) + size] = turned_by_its_tag(jpeg(*size, seed=5))
    decodes = []; real = cv2.imdecode
    monkeypatch.setattr(cv2, "imdecode", lambda raw, flag: (decodes.append(flag), real(raw, flag))[1])
    for name, data in made.items():
        plain = plain_decode(data); before = len(decodes); got = preview.decode_colour(data)
        assert same(got, plain) is None, name
        if isinstance(name, tuple) and len(name) == 2:
            assert preview.jpeg_size(data) == name, name
            half = ((name[0] + 1) // 2, (name[1] + 1) // 2); enough = half[0] >= preview.W and half[1] >= preview.H
            # one decode, except a tall picture that could fill the view if its tag turned it: that one is tried at half size as before
            assert decodes[before:] == ([cv2.IMREAD_REDUCED_COLOR_2] if enough else [cv2.IMREAD_COLOR] if preview.half_too_small(name) else [cv2.IMREAD_REDUCED_COLOR_2, cv2.IMREAD_COLOR]), name
        for other in (bytearray(data), memoryview(data)): assert same(preview.decode_colour(other), plain) is None, name
    assert same(real(np.frombuffer(made[("turned", 1300, 1700)], np.uint8), cv2.IMREAD_COLOR).shape, (1300, 1700, 3)) is None      # the tag did turn it
    assert preview.jpeg_size(made[("turned", 1300, 1700)]) == (1300, 1700) and preview.jpeg_size(made["progressive"]) == (1280, 800)
    for junk in (b"", b"\xff", b"not a jpeg at all", made[(1280, 800)][:1], b"\xff\xd8" + b"\x00" * 40, b"\xff\xd8\xff\xe0\xff\xff", made[(1280, 800)][:12]):
        assert preview.jpeg_size(junk) is None
        try: plain = plain_decode(junk)
        except Exception as e: plain = type(e)
        try: got = preview.decode_colour(junk)
        except Exception as e: got = type(e)
        assert got is plain, junk
    assert not preview.half_too_small(None) and preview.half_too_small((1280, 800)) and not preview.half_too_small((1600, 1200)) and not preview.half_too_small((1200, 1600))


# ------------------------------------------------------------------------------------------------ the color silhouette
class PlainColorSurface:
    """color_surface.ColorSurface as it reads: the whole picture in float32, every mask of the last seconds added up on each frame."""
    def __init__(self): self.history = deque(); self.last = None
    def update(self, rgb, depth, part, cal, now, scene=None):
        if preview.RGB_CAL is None or part is None or not np.any(part): self.history.clear(); self.last = None; return None
        h, w = rgb.shape[:2]; seed = np.zeros((h, w), np.uint8); seen = np.zeros((h, w), np.uint8); bed = np.zeros((h, w), np.uint8)
        v, u = np.nonzero(depth > 0); x, y = preview.depth_px_to_rgb(u, v, depth[v, u].astype(float) * .1, cal); finite = np.isfinite(x) & np.isfinite(y)
        a = np.rint(x[finite]).astype(int); b = np.rint(y[finite]).astype(int); u = u[finite]; v = v[finite]; inside = (a >= 0) & (a < w) & (b >= 0) & (b < h); a, b, u, v = a[inside], b[inside], u[inside], v[inside]
        seen[b, a] = 1; foreground = part[v, u]; seed[b[foreground], a[foreground]] = 1; bed[b[~foreground], a[~foreground]] = 1
        if seed.sum() < REGISTRATION_MIN_POINTS or bed.sum() < REGISTRATION_MIN_POINTS: return None
        measured_background = bed.copy(); pitch = max(1, round(max(w / depth.shape[1], h / depth.shape[0]))); kernel = np.ones((2 * pitch + 1, 2 * pitch + 1), np.uint8)
        if scene is not None:
            plane = scene.get('bed_plane') or {}; center = plane.get('center_mm'); radius = plane.get('radius_mm')
            if center is None or radius is None: return None
            from app2.scan.rim import basis
            from scanner.bed import HINT_APART_DEG
            x, y = basis(plane['normal']); a = np.radians(np.arange(0, 360, HINT_APART_DEG)); P = np.asarray(center) + radius * (np.cos(a)[:, None] * x + np.sin(a)[:, None] * y)
            if np.any(P[:, 2] <= 0): return None
            u0 = P[:, 0] * cal[0] / P[:, 2] + cal[2]; v0 = P[:, 1] * cal[1] / P[:, 2] + cal[3]; px, py = preview.depth_px_to_rgb(u0, v0, P[:, 2], cal)
            if not np.isfinite(px).all() or not np.isfinite(py).all(): return None
            area = np.zeros((h, w), np.uint8); cv2.fillPoly(area, [np.rint(np.column_stack([px, py])).astype(np.int32)], 1)
            contours, _ = cv2.findContours(cv2.dilate(seed, kernel), cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE); cv2.drawContours(area, contours, -1, 0, cv2.FILLED)
            if area.sum() < REGISTRATION_MIN_POINTS: return None
            bed = area
        lab = cv2.cvtColor(rgb, cv2.COLOR_RGB2LAB).astype(np.float32)
        fg = lab[seed.astype(bool)]; bg = lab[bed.astype(bool)]; a = np.median(fg, axis=0); b = np.median(bg, axis=0)
        fs = np.maximum(1, 1.482602218505602 * np.median(np.abs(fg - a), axis=0)); bs = np.maximum(1, 1.482602218505602 * np.median(np.abs(bg - b), axis=0))
        if np.linalg.norm((a - b) / np.maximum(fs, bs)) < 3: return None
        df = np.sum(((lab - a) / fs) ** 2, axis=2); db = np.sum(((lab - b) / bs) ** 2, axis=2); candidate = (df < db) & (df <= 3 ** 2 * lab.shape[2])
        background = cv2.dilate(measured_background, kernel).astype(bool); foreground = cv2.dilate(seed, kernel).astype(bool); candidate[background & ~foreground] = False
        count, labels, stats, _ = cv2.connectedComponentsWithStats(candidate.astype(np.uint8), 8); ids = np.unique(labels[seed.astype(bool)]); ids = ids[ids != 0]; mask = np.isin(labels, ids)
        self.history.append((now, mask))
        while self.history and now - self.history[0][0] > preview.Composer.COVER_S: self.history.popleft()
        from scanner.bed import ACCEPT_HITS
        if len(self.history) < ACCEPT_HITS: return None
        stable = mask & (np.sum([m for _, m in self.history], axis=0) > len(self.history) / 2)
        seen = cv2.dilate(seen, kernel); missing = stable & ~seen.astype(bool); v, u = np.nonzero(missing)
        if len(u) > 1.5 * int(seed.sum()): self.last = None; return None
        self.last = dict(pixels=int(len(u)), mask=missing, part_mask=stable); return self.last


def color_scene(k, shape=(600, 800), part_rgb=(190, 70, 40), bed_rgb=(40, 60, 70), holes=True):
    """Frame k of a made-up turn: a noisy color picture of a part on a bed, the depth picture that saw most of both
    (the part's arm gave no depth), and the part's mask in the depth picture."""
    rng = np.random.default_rng(100 + k); h, w = shape; yy, xx = np.mgrid[:h, :w]; cx = w * (.5 + .03 * np.sin(k / 3)); cy = h * .5
    body = ((xx - cx) / (w * .16)) ** 2 + ((yy - cy) / (h * .2)) ** 2 < 1; arm = (np.abs(yy - cy) < h * .03) & (xx > cx) & (xx < cx + w * .3)
    table = ((xx - w / 2) / (w * .42)) ** 2 + ((yy - h / 2) / (h * .44)) ** 2 < 1
    rgb = np.empty((h, w, 3), np.uint8); rgb[:] = (120, 125, 118); rgb[table] = bed_rgb; rgb[body | arm] = part_rgb
    rgb = np.clip(rgb + rng.normal(0, 7, rgb.shape), 0, 255).astype(np.uint8)
    depth = np.zeros(shape, np.uint16); depth[table] = 3300; depth[arm] = 0; depth[body] = 2900
    if holes: depth[rng.random(shape) < 0.25] = 0
    return rgb, depth, body & (depth > 0)


def test_the_color_silhouette_is_the_plain_one_through_a_turn_a_gap_and_a_part_taken_away(monkeypatch):
    K = np.array([[600.0, 0, 400], [0, 600, 300], [0, 0, 1]]); monkeypatch.setattr(preview, "RGB_CAL", (K, np.eye(3), np.array([6.0, -2.0, 1.0])))
    monkeypatch.setattr(preview, "OVERLAY_MATRIX", np.eye(3)); cal = (600.0, 600.0, 400.0, 300.0)
    quick, plain = color_surface.ColorSurface(), PlainColorSurface(); masks = 0
    def both(what, rgb, depth, part, now, scene=None, cal=cal):
        results = []
        for helper in (plain, quick):
            try: results.append(helper.update(rgb, depth, part, cal, now, scene))
            except ValueError as e: results.append(type(e))
        assert same(results[1], results[0]) is None and same(quick.last, plain.last) is None and len(quick.history) == len(plain.history), (what, same(results[1], results[0]))
        if quick.votes is not None: assert same(quick.votes.astype(np.int64), np.sum([m for _, m in quick.history], axis=0)) is None, what      # the count stands for the masks kept
        return results[1]
    for k in range(14): masks += both("turning %d" % k, *color_scene(k), now=10 + 0.25 * k) is not None        # 3.5 s: the first masks leave the 3 s kept
    assert masks >= 10 and quick.last["pixels"] > 500 and len(quick.history) < 14
    for k in range(14, 17): assert both("after a gap %d" % k, *color_scene(k), now=30 + 0.25 * k) is None or k == 16      # every mask left at once: three anew
    scene = dict(bed_plane=dict(normal=[0.0, 0.0, -1.0], center_mm=[0.0, 0.0, 330.0], radius_mm=150.0))
    for k in range(17, 21): both("with the bed's own footprint %d" % k, *color_scene(k), now=30 + 0.25 * k, scene=scene)
    both("a scene with no bed outline", *color_scene(21), now=35.3, scene=dict(bed_plane=None))
    rgb, depth, part = color_scene(22); both("too little of the part seen", rgb, depth, part & (np.arange(800) < 345), now=35.6)
    both("part and bed one color", *color_scene(23, part_rgb=(42, 61, 69)), now=35.9)
    both("no depth at all", rgb, np.zeros_like(depth), part, now=36.0)
    assert len(quick.history) > 2 and quick.votes is not None
    both("the part taken away", rgb, depth, np.zeros_like(part), now=36.2); assert not quick.history and quick.votes is None      # the count goes with the masks
    for k in range(24, 28): both("a part again %d" % k, *color_scene(k), now=37 + 0.25 * k)
    assert quick.last is not None
    both("no part mask", rgb, depth, None, now=44.3)
    for k in range(28, 32): both("a part again %d" % k, *color_scene(k), now=45 + 0.25 * k)
    small = color_scene(40, shape=(300, 400)); half = (300.0, 300.0, 200.0, 150.0); monkeypatch.setattr(preview, "RGB_CAL", (K / [[2], [2], [1]], np.eye(3), np.array([6.0, -2.0, 1.0])))
    refused = [both("a picture of another size %d" % k, *small, now=53.2 + 0.25 * k, cal=half) for k in range(4)]
    assert all(r is ValueError for r in refused) and quick.votes is None                     # it cannot be added up with the kept masks of the old size: both stop the same way
    for k in range(4): both("the other size alone %d" % k, *small, now=60 + 0.25 * k, cal=half)
    assert quick.votes.shape == (300, 400) and quick.last is not None
    monkeypatch.setattr(preview, "RGB_CAL", None); both("no color calibration", rgb, depth, part, now=62.0); assert quick.votes is None


def test_color_medians_and_distances_are_the_float_ones():
    rng = np.random.default_rng(4)
    for n in (1, 2, 5, 6, 501, 4000):
        lab = rng.integers(0, 256, (n, 3)).astype(np.uint8); lab[:, 2] = rng.integers(100, 104, n); wide = lab.astype(np.float32)
        a, spread = color_surface._color_spread(lab); plain = np.median(wide, axis=0)
        assert same(a, plain) is None and same(spread, np.maximum(1, 1.482602218505602 * np.median(np.abs(wide - plain), axis=0))) is None, n
    picture = rng.integers(0, 256, (90, 120, 3)).astype(np.uint8); a = np.float32([120.5, 3.0, 250.0]); spread = np.float32([1.0, 7.413011, 33.3])
    assert same(color_surface._color_distance(picture, a, spread), np.sum(((picture.astype(np.float32) - a) / spread) ** 2, axis=2)) is None


# ------------------------------------------------------------------------------------------------ the middle of the picture
def plain_center_distance(depth):
    h, w = depth.shape; ry, rx = h / np.sqrt(12), w / np.sqrt(12); v, u = np.indices(depth.shape)
    keep = (depth > 0) & (np.abs(u - (w - 1) / 2) <= rx) & (np.abs(v - (h - 1) / 2) <= ry)
    return float(np.median(depth[keep])) * .1 if keep.any() else None


def plain_center_fill(depth):
    h, w = depth.shape; ry, rx = h / np.sqrt(12), w / np.sqrt(12); v, u = np.indices(depth.shape)
    middle = (np.abs(u - (w - 1) / 2) <= rx) & (np.abs(v - (h - 1) / 2) <= ry)
    return float((depth[middle] > 0).mean()) if middle.any() else 0.


def test_the_middle_of_the_picture_is_the_plain_middle():
    rng = np.random.default_rng(12); made = [p[0] for p in PICTURES.values()]
    for shape in ((600, 800), (400, 640), (512, 640), (7, 5), (1, 1), (2, 2), (3, 1), (1, 40), (12, 12), (13, 13), (0, 5), (5, 0)):
        made += [np.where(rng.random(shape) < share, rng.integers(1, 9000, shape), 0).astype(np.uint16) for share in (0, 0.02, 0.5, 1)]
    for depth in made:
        assert same(range_guide.center_distance(depth), plain_center_distance(depth)) is None, depth.shape
        assert same(range_guide.center_fill(depth), plain_center_fill(depth)) is None, depth.shape
        h, w = depth.shape; rows, cols = range_guide._middle(depth.shape); inside = np.zeros(depth.shape, bool); inside[rows, cols] = True
        v, u = np.indices(depth.shape); assert same(inside, (np.abs(u - (w - 1) / 2) <= w / np.sqrt(12)) & (np.abs(v - (h - 1) / 2) <= h / np.sqrt(12))) is None


# ------------------------------------------------------------------------------------------------ Cut below bed
class PlainBedCut(BedCut):
    """bedcut.BedCut with whole-picture limits made for every platter it is asked about, as it used to work."""
    def cut(self, d, geo):
        nc, oc, cen, rad = geo; nc = np.asarray(nc, np.float64); oc = float(oc)
        cen = None if (cen is None or rad is None) else np.asarray(cen, np.float64)
        if d.shape != (self.h, self.w) or oc <= 20.0 or not np.isfinite(nc).all(): return np.zeros(0, np.intp)
        dn = (self.RX * nc[0] + self.RY * nc[1] + nc[2]).astype(np.float32); den = dn * np.float32(self.scale)
        def limit(h):
            with np.errstate(divide="ignore", invalid="ignore"): thr = np.where(den < 0, (h - oc) / den, np.inf)
            return np.floor(np.clip(thr, 0, 65535)).astype(np.uint16)
        lim_below = limit(-BELOW_MM); lim_far = limit(-self.outside_below_mm) if self.outside_below_mm > 0 else np.full_like(lim_below, np.iinfo(np.uint16).max)
        flat = d.reshape(-1); cut = flat > lim_below
        if cen is not None:
            with np.errstate(divide="ignore", invalid="ignore"):
                t = np.where(dn < 0, -oc / dn, np.nan); X = np.stack([t * self.RX, t * self.RY, t], 1).astype(np.float64)
                sd = np.full(len(t), np.inf); ok = np.isfinite(t); sd[ok] = self._sd(X[ok], nc, cen, rad)
                band_depth = max(BELOW_MM, self.outside_below_mm) if self.outside_below_mm else BELOW_MM
                slack = band_depth * np.sqrt(np.maximum(self.R2 - dn * dn, 0)) / np.abs(dn) + 1.0
            in_f = (sd + slack < RIM_MM) & (dn < 0); out_f = ~((sd - slack <= RIM_MM) & (dn < 0))
            far = flat > lim_far; band = cut & ~far & ~in_f & ~out_f; cut = far | (cut & in_f); bi = np.flatnonzero(band)
            if len(bi):
                z = flat[bi].astype(np.float64) * self.scale; P = np.stack([z * self.RX[bi], z * self.RY[bi], z], 1)
                cut[bi[self._sd(P, nc, cen, rad) < RIM_MM]] = True
        return np.flatnonzero(cut)


def under_the_bed(depth, geo, cal, seed=0):
    """The picture with a floor far under the bed where it saw nothing, and a skirt just under its rim."""
    rng = np.random.default_rng(seed); n, off, center, radius = geo; rx, ry = rays(depth.shape, cal); den = rx * n[0] + ry * n[1] + n[2]
    floor = np.where(den < 0, -(off + 60.0) / den, 0); skirt = np.where(den < 0, -(off + rng.uniform(2, 20, den.shape)) / den, 0)
    d = np.where(depth == 0, np.where(rng.random(depth.shape) < 0.5, floor, skirt), depth * 0.1); d[rng.random(depth.shape) < 0.2] = 0
    return np.clip(np.rint(d * 10), 0, 65535).astype(np.uint16)


@pytest.mark.parametrize("below", (25.0, 0.0, 40.0))
def test_cut_below_bed_is_the_plain_cut_for_a_platter_that_moves_and_one_that_stays(below):
    depth, geo, cal = PICTURES["bed"]; n, off, center, radius = geo; h, w = depth.shape; d = under_the_bed(depth, geo, cal)
    quick, plain = BedCut(cal, w, h, outside_below_mm=below), PlainBedCut(cal, w, h, outside_below_mm=below); kinds = []
    def check(what, d, geo):
        tables = quick._geo; got, want = quick.cut(d, geo), plain.cut(d, geo); kinds.append("tables" if quick._geo is not tables or (len(kinds) and kinds[-1] == "tables" and quick._seen is seen[0]) else "pixels")
        seen[0] = quick._seen; assert same(got, want) is None, (what, len(got), len(want)); return got
    seen = [None]
    for i in range(6):                                                    # carried by tracking: another platter with every frame
        a = np.radians(0.4 * i); R = np.array([[1, 0, 0], [0, np.cos(a), -np.sin(a)], [0, np.sin(a), np.cos(a)]])
        got = check("moving %d" % i, d, (R @ n, off + 0.3 * i, R @ center, radius)); assert 1000 < len(got) < d.size and quick._geo is None
    assert set(kinds) == {"pixels"}
    for i in range(4): check("staying %d" % i, under_the_bed(depth, geo, cal, seed=i), geo)
    assert quick._geo is not None and quick._pre is not None                                # the second frame running made its tables
    tables = quick._pre; check("staying on", d, geo); assert quick._pre is tables
    check("another platter for one frame", d, (n, off + 5.0, center, radius)); assert quick._pre is tables
    check("and the first again", d, geo); assert quick._pre is tables
    check("the other one twice", d, (n, off + 5.0, center, radius)); check("the other one twice", d, (n, off + 5.0, center, radius)); assert quick._pre is not tables
    for what, other in (("no outline", (n, off, None, None)), ("no size", (n, off, center, None)), ("a square bed", (n, off, center, Outline())), ("a smaller bed", (n, off, center, 30.0)),
                        ("a bed too near to be one", (n, 15.0, center, radius)), ("a broken normal", (n * np.nan, off, center, radius)), ("looking up from under it", (-n, off, center, radius))):
        for again in range(3): check("%s %d" % (what, again), d, other)
    for name in ("empty", "corner", "one", "speckle", "wall"):
        for again in range(2): check("%s %d" % (name, again), PICTURES[name][0], (n, off + 1.0 + len(name), center, radius))
    assert len(check("a picture of another size", d[:300], geo)) == 0
    quick.outside_below_mm = plain.outside_below_mm = 12.0
    for again in range(3): check("another depth beside the bed %d" % again, d, geo)
    work = d.copy(); idx = quick.apply(work, geo); assert same(idx, plain.cut(d, geo)) is None and not work.reshape(-1)[idx].any() and np.array_equal(np.delete(work.reshape(-1), idx), np.delete(d.reshape(-1), idx))


# ------------------------------------------------------------------------------------------------ the orbit check
def plain_accepted(self, T):
    """TurntableOrbit.accepted as it reads: pose by pose."""
    from scipy.spatial.transform import Rotation
    from app2.scan.tracking import AGREE_DEG
    import inspect
    self.poses.append(np.asarray(T).copy())
    if len(self.poses) < 8: return
    first = self.poses[0]; deltas = [T @ np.linalg.inv(first) for T in self.poses]
    vectors = np.array([Rotation.from_matrix(D[:3, :3]).as_rotvec() for D in deltas])
    _, _, axes = np.linalg.svd(vectors, full_matrices=False); axis = axes[0]; angles = vectors @ axis
    min_arc = self.MIN_ARC_DEG or inspect.signature(table_plane.SidePlane.disc).parameters['min_arc_deg'].default
    if np.ptp(angles) < np.radians(min_arc): return
    transverse = vectors - angles[:, None] * axis
    if np.max(np.linalg.norm(transverse, axis=1)) > np.radians(AGREE_DEG): return
    rotations = Rotation.from_rotvec(angles[:, None] * axis).as_matrix()
    A = np.concatenate([np.eye(3) - R for R in rotations]); b = np.concatenate([D[:3, 3] for D in deltas])
    center = np.linalg.lstsq(A, b, rcond=None)[0]
    errors = np.array([(np.eye(3) - R) @ center - D[:3, 3] for R, D in zip(rotations, deltas)])
    if np.max(np.linalg.norm(errors, axis=1)) > self.tolerance: return
    if np.linalg.norm(np.cross(axis, center)) < self.tolerance: return
    self.model = dict(first=first, axis=axis, center=center, residual_mm=float(np.max(np.linalg.norm(errors, axis=1)) * 1000), frames=len(self.poses))


def test_the_orbit_check_is_the_plain_one_pose_by_pose():
    from scipy.spatial.transform import Rotation
    rng = np.random.default_rng(21); certified = 0; dropped = 0
    def pose(deg, wobble=0.0, lift=0.0):
        T = np.eye(4); T[:3, :3] = Rotation.from_rotvec(np.radians(deg) * np.array([0.05, 0.99, 0.1]) / np.linalg.norm([0.05, 0.99, 0.1]) + rng.normal(0, wobble, 3)).as_matrix()
        T[:3, 3] = T[:3, :3] @ np.array([0.02, 0.05, -0.3]) + np.array([0.01, lift, 0.31]) + rng.normal(0, wobble / 10, 3); return T
    path = [pose(0.6 * i, 2e-5) for i in range(70)] + [pose(42 + 0.1 * i, 2e-5) for i in range(30)] + [pose(45 + 0.6 * i, 2e-5, lift=0.004 * i) for i in range(30)] \
        + [pose(63 + 0.6 * i, 0.03) for i in range(25)] + [pose(80 + 0.6 * i, 2e-5) for i in range(60)] + [pose(116.0, 0.0)] * 45
    quick, plain = motion_seed.TurntableOrbit(1.5), motion_seed.TurntableOrbit(1.5)
    for i, T in enumerate(path):
        quick.accepted(T); plain_accepted(plain, T)
        assert same(None if quick.model is None else dict(quick.model), None if plain.model is None else dict(plain.model)) is None, i
        certified += quick.model is not None
        a, b = quick.project(T), plain.project(T); assert (a is None and b is None) or same(a, b) is None, i       # a pose off the orbit drops it: both start over
        dropped += quick.model is None and len(quick.poses) == 0
        assert len(quick.poses) == len(plain.poses)
    assert certified > 80 and dropped >= 1


# ------------------------------------------------------------------------------------------------ the depth clean-up
def plain_clean(d, cal, grid, jump_mm=3.0, grazing=80.0, depth_scale=0.1, cosang_out=None):
    """track.clean_frame as it reads: the filter over the whole picture."""
    fx, fy, cx, cy = cal; z = d.astype(np.float32) * depth_scale; valid = z > 0; jump = np.zeros_like(valid)
    for dy, dx in ((0, 1), (0, -1), (1, 0), (-1, 0)):
        zs = np.roll(z, (dy, dx), axis=(0, 1)); vs = np.roll(valid, (dy, dx), axis=(0, 1)); jump |= vs & (np.abs(zs - z) > jump_mm)
    edge = jump | ~valid; edge = edge | np.roll(edge, 1, 0) | np.roll(edge, -1, 0) | np.roll(edge, 1, 1) | np.roll(edge, -1, 1)
    u, v = grid; X = (u - cx) * z / fx; Y = (v - cy) * z / fy
    dXu = np.roll(X, -1, 1) - np.roll(X, 1, 1); dYu = np.roll(Y, -1, 1) - np.roll(Y, 1, 1); dZu = np.roll(z, -1, 1) - np.roll(z, 1, 1)
    dXv = np.roll(X, -1, 0) - np.roll(X, 1, 0); dYv = np.roll(Y, -1, 0) - np.roll(Y, 1, 0); dZv = np.roll(z, -1, 0) - np.roll(z, 1, 0)
    nx = dYu * dZv - dZu * dYv; ny = dZu * dXv - dXu * dZv; nz = dXu * dYv - dYu * dXv
    nl = np.sqrt(nx * nx + ny * ny + nz * nz) + 1e-9; rl = np.sqrt(X * X + Y * Y + z * z) + 1e-9
    cosang = np.abs((nx * X + ny * Y + nz * z) / (nl * rl))
    d = d.copy(); d[edge | (valid & (cosang < np.cos(np.radians(grazing))))] = 0
    if cosang_out is not None: cosang_out.append(cosang)
    return d


def test_the_depth_clean_up_is_the_plain_one_wherever_the_depth_lies():
    rng = np.random.default_rng(14); made = dict(PICTURES); base, geo, cal = PICTURES["bed"]; h, w = base.shape
    def patch(r0, r1, c0, c1, shape=SIZE):
        d = np.zeros(shape, np.uint16); rows, cols = r1 - r0, c1 - c0
        d[r0:r1, c0:c1] = np.rint((300 + 30 * np.sin(np.add.outer(np.arange(rows) / 9.0, np.arange(cols) / 13.0)) + rng.normal(0, 0.05, (rows, cols))) * 10); return d
    for name, box in dict(middle=(200, 380, 300, 520), top_left=(0, 90, 0, 120), bottom_right=(h - 60, h, w - 80, w), left_edge=(250, 330, 0, 60), right_edge=(250, 330, w - 1, w),
                          top_edge=(0, 1, 300, 500), one_from_the_top=(1, 100, 300, 500), two_from_the_top=(2, 100, 300, 500), three_from_the_top=(3, 100, 300, 500),
                          two_from_the_right=(250, 330, 600, w - 2), three_from_the_right=(250, 330, 600, w - 3), nearly_all=(30, h - 30, 30, w - 30), all_of_it=(0, h, 0, w),
                          one_pixel=(300, 301, 400, 401), one_row=(300, 301, 100, 700)).items():
        made[name] = (patch(*box), geo, cal)
    both_ends = patch(250, 330, 0, 40) + patch(250, 330, w - 40, w); made["both_side_edges"] = (both_ends, geo, cal)                   # depth that meets itself round the edge
    made["two_islands"] = (patch(50, 120, 60, 200) + patch(400, 520, 500, 700), geo, cal); made["a_range_picture"] = (patch(100, 300, 200, 420, (400, 640)), geo, (430.0, 430.0, 318.0, 203.0))
    blocks = 0
    for name, (d, _, cal) in made.items():
        H, W = d.shape; grid = np.meshgrid(np.arange(W, dtype=np.float32), np.arange(H, dtype=np.float32))
        for kw in (dict(), dict(jump_mm=1.0, grazing=70.0), dict(depth_scale=0.2)):
            a, b = [], []; got = track.clean_frame(d, cal, grid, cosang_out=a, **kw); want = plain_clean(d, cal, grid, cosang_out=b, **kw)
            assert same(got, want) is None and same(a, b) is None, (name, kw)
        assert same(track.clean_frame(d, cal, grid), plain_clean(d, cal, grid)) is None, name                          # nobody asking for the angles
        rows = np.flatnonzero(d.any(1)); blocks += bool(len(rows)) and (rows[-1] - rows[0] + 5) * (np.ptp(np.flatnonzero(d.any(0))) + 5) < 0.8 * d.size
    assert blocks >= 8 and got.dtype == np.uint16
