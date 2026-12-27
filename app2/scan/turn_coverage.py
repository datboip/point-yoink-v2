# SPDX-License-Identifier: AGPL-3.0-or-later
"""Kept views around a learned bed, rebuilt from retained poses after Back/Forward."""
import json
from pathlib import Path
import numpy as np
from app2.scan import fmt
from app2.scan.range_guide import distance_levels, measured_profile


def _bed(side):
    sb = getattr(getattr(side, 'bed', None), 'sb', None)
    if sb is not None and callable(getattr(sb,'to_json',None)):
        return sb.to_json()
    try:
        return json.loads((Path(side.folder) / 'bed_pose.json').read_text())
    except (OSError, ValueError):
        return {}


def _distance(side, stamp, M, bed, cal):
    z = stamp.get('part_distance_mm')
    if z is not None:
        return z
    path=Path(side.cache)/(stamp['frame']+'.dph')
    try: key=(stamp['frame'],path.stat().st_mtime_ns,path.stat().st_size,tuple(np.asarray(M).ravel()),tuple(bed['n']),bed['off'])
    except OSError:return None
    cache=side.__dict__.setdefault('_turn_distance_cache',{})
    if key in cache:return cache[key]
    if cal is None:return None
    d = fmt.read_depth(side.cache, stamp['frame'])
    if d is None:
        return None
    from track import F
    from app2.scan.bedcut import LOW_MM
    T = M @ F
    n = T[:3, :3].T @ np.asarray(bed['n'])
    off = float(bed['off'] + np.asarray(bed['n']) @ T[:3, 3])
    yy, xx = np.nonzero(d)
    z = d[yy, xx] * .1
    height = z * ((xx - cal[2]) / cal[0] * n[0] + (yy - cal[3]) / cal[1] * n[1] + n[2]) + off
    z = z[height > LOW_MM]
    value=float(np.median(z)) if len(z) else None
    cache[key]=value
    return value


def _phase(M, B, x0):
    """How far a kept pose has turned about the bed from the first kept frame (x0: the bed's x direction as that frame
    saw it), in degrees; None when the two directions cannot be compared."""
    from track import F
    R = (np.asarray(M) @ F)[:3, :3]
    n, x = R.T @ B[:3, 2], R.T @ B[:3, 0]
    # Camera tilt does not count as a table turn. Project onto the current
    # bed plane before comparing directions.
    ref = x0 - n * (x0 @ n)
    norm = np.linalg.norm(ref)
    if norm <= np.finfo(float).eps:
        return None
    ref /= norm
    return np.degrees(np.arctan2(n @ np.cross(ref, x), ref @ x))


def snapshot(side):
    """No interpolation across skipped/lost frames. A sector needs a kept pose.

    The existing bed matcher's independent-view angle sets slice width. A ring
    means angular capture coverage, not proof that every surface was scanned.

    The ring is asked for several times a second while a side records, so each kept frame's turn and distance level
    stay with the side (side._turn_frames) and a call works out only the frames that are new or changed: a turn is
    kept under the frame's own pose, the bed and the first kept pose; a level under the frame's distance and the bands
    it is read against. Frames taken back (Back, a lost frame) drop out with the call that no longer lists them.
    """
    from scanner.bed import HINT_APART_DEG
    from track import F
    bed = _bed(side)
    count = int(np.ceil(360 / HINT_APART_DEG))
    levels = np.full(count, -1, int)
    counts = np.zeros(count, int)
    out = dict(version=1, source='learned bed and kept poses', slice_deg=360 / count,
               levels=levels.tolist(), counts=counts.tolist(), degrees=None, frames=0,
               note='Show learned bed dots to measure the turn')
    if bed.get('state') != 'found' or bed.get('B_scan') is None or bed.get('n') is None:
        return out
    stamps = {s['frame']: s for s in side.stamps if s.get('ok')}
    kept = [(fmt.frame_name(a, b), M) for a, b, M in side.entries]
    kept = [k for k in kept if k[0] in stamps]
    if not kept:
        return out
    from fuse import read_calib
    try:cal = read_calib(str(Path(side.folder) / 'param/Pl.bin'))
    except (OSError,ValueError):cal=None
    B = np.asarray(bed['B_scan'], float)
    first = np.asarray(kept[0][1])
    x0 = (first @ F)[:3, :3].T @ B[:3, 0]
    key = (B.tobytes(), first.tobytes())                      # every turn is measured against these two
    known_key, old_turns, old_levels = getattr(side, '_turn_frames', None) or (None, {}, {})
    if known_key != key: old_turns = {}
    turns = {}; frame_levels = {}
    phases = []
    accepted = []
    for name, M in kept:
        pose = np.asarray(M).tobytes(); turn = old_turns.get(name)
        if turn is None or turn[0] != pose:
            turn = (pose, _phase(M, B, x0))
        turns[name] = turn
        if turn[1] is None:
            continue
        phases.append(turn[1])
        accepted.append((name, M))
    if phases:
        angles = np.degrees(np.unwrap(np.radians(phases)))
        slots = np.floor((angles % 360) / out['slice_deg']).tolist()
        side_mode = getattr(side,'scan_profile',{}).get('mode')
        for slot, (name, M) in zip(slots, accepted):
            stamp = stamps[name]
            mode=stamp.get('scan_mode') or side_mode;bands=stamp.get('capture_bands')
            profile=dict(distance_bands=bands) if bands else measured_profile(mode) if mode in ('near','far') else None
            z=_distance(side,stamp,M,bed,cal) if profile is not None else None
            read_against=bands if bands else profile;known=old_levels.get(name)
            if known is None or known[0] is not read_against or known[1]!=z:
                known=(read_against,z,-2 if z is None else int(distance_levels(np.asarray([z]),profile)[0]))
            frame_levels[name]=known;level=known[2]
            i=int(slot) % count
            if counts[i]==0:levels[i]=level
            elif level>=0:levels[i]=max(levels[i],level)
            counts[i]+=1
        out.update(levels=levels.tolist(), counts=counts.tolist(), degrees=float(abs(angles[-1] - angles[0])),
                   frames=int(counts.sum()), note='Gaps need kept frames; color is the best distance band reached')
    side._turn_frames = (key, turns, frame_levels)
    return out


def save(side):
    out = snapshot(side)
    fmt._replace(str(Path(side.folder) / 'turn-coverage.json'), json.dumps(out, indent=2) + '\n', 'w')
    return out
