# SPDX-License-Identifier: AGPL-3.0-or-later
"""Recover a board top from saved ringed markers with independent frame validation. A turntable with plain dots and no
rings (found on a RANGE scan, 2026-11-23: Auto took the desk under the turntable for the base) is recovered from the
depth on the dots themselves."""
import argparse
import json
from pathlib import Path
import time
import numpy as np

SOURCE = "saved-ringed-board-depth"
DOT_SOURCE = "saved-dot-depth"
VERSION = 1


def supported(plane):
    """Trust measured support, never a source label alone."""
    try:
        p = plane['provenance']; fit = p['fit']; hold = p['heldout']
        n = np.asarray(plane['n'], float)
        if plane.get('source') == DOT_SOURCE:
            return bool(p['version'] == VERSION and n.shape == (3,) and np.isfinite(n).all() and
                        abs(np.linalg.norm(n)-1) < 1e-5 and np.isfinite(plane['d']) and
                        fit['frames_with_three_dots'] >= 10 and fit['places'] >= 8 and fit['span_mm'] >= 60 and
                        fit['rms_mm'] <= .75 and fit['tilt_deg'] <= 1 and hold['marker_frames'] >= 10 and
                        hold['supported_frame_share'] >= .8)
        return bool(plane.get('source') == SOURCE and p['version'] == VERSION and
                    n.shape == (3,) and np.isfinite(n).all() and abs(np.linalg.norm(n)-1) < 1e-5 and
                    np.isfinite(plane['d']) and fit['frame_fits'] >= 10 and
                    fit['stable_frame_share'] >= .8 and fit['inlier_share'] >= .75 and fit['rms_mm'] <= .75 and
                    -1 <= fit['dot_median_height_mm'] <= 2.5 and hold['frames'] >= 10 and
                    hold['stable_frame_share'] >= .8 and hold['supported_frame_share'] >= .8)
    except (KeyError, TypeError, ValueError):
        return False


def generic(plane):
    # An Auto plane has point/tilt support, but no live frame/bed provenance. "auto": a learned bed was not found.
    return not plane or plane.get('source') == 'auto' or ('tilt_deg' in plane and not any(k in plane for k in ('source', 'frames', 'bed_id', 'B_scan')))


def recover(side):
    import bed
    started = time.perf_counter(); side = Path(side)
    saved = side/'table_plane.json'; old = json.loads(saved.read_text()) if saved.exists() else {}
    if supported(old): return old, {'reused': True}
    if not generic(old): return None, {'reason': 'saved plane has live or explicit provenance'}
    if not (side/'cache/pointyoink_register_pose.pose').exists() or not (side/'param/Pl.bin').exists():
        return None, {'reason': 'missing poses or calibration'}
    cal, poses = bed._side_io(str(side))
    plane, audit = recover_rings(side, old, cal, poses)
    if plane is None:
        dot_plane, dot_audit = recover_dots(side, cal, poses)
        if dot_plane is not None: return dot_plane, dict(dot_audit, seconds=time.perf_counter()-started)
        audit = dict(audit, dots=dot_audit)
    return plane, dict(audit, seconds=time.perf_counter()-started)


def recover_rings(side, old, cal, poses):
    import bed
    from table_plane import F
    keys = sorted(poses)
    pooled=[]; dots=[]; frames=[]; raw_count=0
    def observe(key):
        d, ir = bed.read_frame(str(side), key)
        if ir is None: return None
        marks, flags = bed.detect_marks(ir, rings=True); marks = marks[flags]
        points = bed.ring_depth_points(d, ir, cal, marks, max_pts=2000)
        dp = bed.dot_depth_points(d, cal, marks); dp = dp[np.isfinite(dp).all(1)]
        T = poses[key] @ F
        hit = bed.ransac_plane(points, 1., 200, 60)
        if hit is None: return (None, None, dp @ T[:3,:3].T + T[:3,3], len(points))
        n, off, mask = hit; nw = T[:3,:3] @ n; distance = float(nw @ T[:3,3]-off)
        return (points[mask] @ T[:3,:3].T + T[:3,3], (nw, distance),
                dp @ T[:3,:3].T + T[:3,3], len(points))
    for key in keys[:30]:
        obs = observe(key)
        if obs is None: continue
        P, frame, D, count = obs; raw_count += count; dots.append(D)
        if frame is not None: pooled.append(P); frames.append(frame)
    if len(frames) < 10: return None, {'reason': 'fewer than ten ring-supported frames', 'frame_fits': len(frames)}
    P = np.concatenate(pooled); D = np.concatenate(dots)
    hit = bed.ransac_plane(P, 1., 500, 200)
    if hit is None: return None, {'reason': 'no common board plane'}
    n, off, mask = hit; distance = -float(off)
    orient = np.asarray(old.get('n', np.mean([v[:3,3] for v in poses.values()],axis=0)-P.mean(0)))
    if n @ orient < 0: n, distance = -n, -distance
    def agrees(frame):
        fn, fd = frame
        if fn @ n < 0: fn, fd = -fn, -fd
        return float(np.degrees(np.arccos(np.clip(fn @ n, -1, 1)))) < 3 and abs(fd-distance) < 2
    heights = D @ n-distance
    fit = dict(frame_fits=len(frames), stable_frame_share=float(np.mean([agrees(f) for f in frames])),
               inlier_share=float(mask.mean()), rms_mm=float(np.sqrt(np.mean((P[mask] @ n-distance)**2))),
               dot_median_height_mm=float(np.median(heights)) if len(D) else 999.)
    validation=[]; near=[]; marked=0; supported_frames=0
    for key in keys[30:60]:
        obs = observe(key)
        if obs is None: continue
        _P, frame, D, _count = obs; marked += 1
        h = D @ n-distance; near.extend(np.abs(h)<2.5); supported_frames += int((np.abs(h)<2.5).sum() >= 4)
        if frame is not None: validation.append(agrees(frame))
    hold = dict(frames=len(validation), marker_frames=marked, dots=len(near),
                stable_frame_share=float(np.mean(validation)) if validation else 0.,
                supported_frame_share=supported_frames/max(marked,1), frames_with_four_dot_depths=supported_frames,
                dot_near_plane_share=float(np.mean(near)) if near else 0.)
    provenance = dict(version=VERSION, fit=fit, heldout=hold, raw_ring_points=raw_count,
                      frame_keys=[list(k) for k in keys[:60]])
    plane=dict(n=n.tolist(), d=distance, margin=1., keep_above=True, source=SOURCE, points=int(mask.sum()), provenance=provenance)
    audit = dict(reliable=supported(plane), **provenance)
    return (plane if audit['reliable'] else None), audit


def recover_dots(side, cal, poses, frames=80):
    """The turntable top from plain dots: the depth on each dot, from frames spread over the whole side, taken into the
    scan frame. The dots lie on one level across the spin axis; glints on the part do not. Every other frame is held
    out and must show the same level."""
    import bed
    from table_plane import F, fit_plane
    keys = sorted(poses)
    if len(keys) < 40: return None, {'reason': 'fewer than 40 tracked frames'}
    C = np.array([(poses[k] @ F)[:3, 3] for k in keys]); Q = C-C.mean(0); w, v = np.linalg.eigh(Q.T @ Q/len(C))
    if np.sqrt(max(w[1], 0)) < 15: return None, {'reason': 'the camera did not circle the part'}
    axis = v[:, 0]; seen = []
    for i in np.unique(np.linspace(0, len(keys)-1, min(frames, len(keys))).round().astype(int)):
        d, ir = bed.read_frame(str(side), keys[i])
        if ir is None: continue
        dp = bed.dot_depth_points(d, cal, bed.detect_dots(ir)); dp = dp[np.isfinite(dp).all(1)]; T = poses[keys[i]] @ F
        seen.append(dp @ T[:3, :3].T + T[:3, 3])
    fitted, held = seen[::2], seen[1::2]
    if sum(len(p) for p in fitted) < 40: return None, {'reason': 'too few dots with depth', 'frames': len(seen)}
    P = np.concatenate(fitted)
    if (C.mean(0)-P.mean(0)) @ axis < 0: axis = -axis
    h = P @ axis; edges = np.arange(np.floor(h.min()), h.max()+2, 1.); full = np.convolve(np.histogram(h, edges)[0], np.ones(3), 'same')
    level = edges[np.nonzero(full >= .5*full.max())[0][0]]+.5         # the lowest full level: the board lies under the part
    on = np.abs(h-level) < 3
    for band in (2.5, 1.5):
        if on.sum() < 30: return None, {'reason': 'too few dots on one level', 'dots': int(on.sum())}
        n, c = fit_plane(P[on]); n = n if n @ axis > 0 else -n; distance = float(n @ c); on = np.abs(P @ n-distance) < band
    e1 = np.cross(n, [1., 0, 0]); e1 = e1 if np.linalg.norm(e1) > .1 else np.cross(n, [0, 1., 0]); e1 /= np.linalg.norm(e1); e2 = np.cross(n, e1)
    places = bed._cluster2d(np.stack([P[on] @ e1, P[on] @ e2], 1), bed.POOL_CLUSTER, 3)[0]       # a dot is seen at its place again and again
    near = lambda p: int((np.abs(p @ n-distance) < 2.5).sum())
    fit = dict(frames=len(fitted), frames_with_three_dots=sum(near(p) >= 3 for p in fitted), dots=int(on.sum()), places=len(places),
               span_mm=float(np.linalg.norm(places.max(0)-places.min(0))) if len(places) else 0., on_level_share=float(on.mean()),
               rms_mm=float(np.sqrt(np.mean((P[on] @ n-distance)**2))), tilt_deg=float(np.degrees(np.arccos(min(1., n @ axis)))))
    marked = [p for p in held if len(p) >= 3]; supported_frames = sum(near(p) >= 3 for p in marked)
    hold = dict(frames=len(held), marker_frames=len(marked), supported_frames=supported_frames,
                supported_frame_share=supported_frames/max(len(marked), 1),
                dot_near_plane_share=float(np.mean(np.abs(np.concatenate(marked) @ n-distance) < 2.5)) if marked else 0.)
    provenance = dict(version=VERSION, method='dots', fit=fit, heldout=hold)
    plane = dict(n=n.tolist(), d=distance, margin=1., keep_above=True, source=DOT_SOURCE, points=int(on.sum()), provenance=provenance)
    audit = dict(reliable=supported(plane), **provenance)
    return (plane if audit['reliable'] else None), audit


def main():
    ap=argparse.ArgumentParser(); ap.add_argument('side'); ap.add_argument('out'); a=ap.parse_args()
    try: plane, audit = recover(a.side)
    except (OSError, ValueError, KeyError) as e: plane, audit = None, {'reason': str(e)}
    out=Path(a.out); out.parent.mkdir(parents=True,exist_ok=True)
    out.with_suffix('.audit.json').write_text(json.dumps(audit,indent=2))
    if plane:
        temp=out.with_suffix('.tmp'); temp.write_text(json.dumps(plane,indent=2)); temp.replace(out)
    print('STAGE board_plane '+json.dumps(audit),flush=True)

if __name__ == '__main__': main()
