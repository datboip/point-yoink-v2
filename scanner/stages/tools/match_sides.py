# SPDX-License-Identifier: AGPL-3.0-or-later
"""Keep fused geometry supported by a placed, cleaned side mesh."""
import os

import numpy as np
from scipy.spatial import cKDTree

from .. import plyio
from ..keys import jload
from ..methods import Tool, register
from .common import run_tool_job
from .edits import apply_mask


def support_mask(query, sides, project, distance):
    """Find a cleaned side vertex within distance, in model coordinates."""
    query = np.asarray(query, np.float64)
    supported = np.zeros(len(query), bool)
    if not sides:
        raise ValueError("Match the cleaned sides needs at least one placed side")
    for side in sides:
        V, _, _ = plyio.read_mesh(os.path.join(project, side["mesh"]))
        if not len(V):
            continue
        T = np.asarray(side["T"], np.float64)
        placed = V @ T[:3, :3].T + T[:3, 3]
        tree = cKDTree(placed)
        for start in range(0, len(query), 100000):
            end = min(start + 100000, len(query))
            missing = np.flatnonzero(~supported[start:end]) + start
            if len(missing):
                d, _ = tree.query(query[missing], k=1, distance_upper_bound=distance, workers=1)
                supported[missing] = np.isfinite(d)
        del tree, placed, V
        if supported.all():
            break
    return supported


def one_sided_pieces(V, F, sides, project, distance, min_sides):
    """Faces of the loose pieces that fewer than min_sides cleaned sides saw (a side saw a piece when it backs over half
    of it). The biggest piece always stays. A base left on one side is such a piece: the part lay another way up on every
    other side, so no other side has anything there (2026-11-23: the tape on a RANGE bed came back from one uncut side)."""
    from scipy.sparse import coo_matrix
    from scipy.sparse.csgraph import connected_components
    drop = np.zeros(len(F), bool)
    if len(F) == 0 or len(sides) < 3 or min_sides < 2: return drop           # with one or two sides a real loose piece may be seen once
    e = np.concatenate((F[:, [0, 1]], F[:, [1, 2]]))
    _, vlab = connected_components(coo_matrix((np.ones(len(e), bool), (e[:, 0], e[:, 1])), shape=(len(V), len(V))), directed=False)
    lab = vlab[F[:, 0]]; ids, counts = np.unique(lab, return_counts=True)
    loose = lab != ids[counts.argmax()]
    if not loose.any(): return drop
    idx = np.flatnonzero(loose); centers = V[F[idx]].mean(axis=1); piece = lab[idx]
    seen = {i: 0 for i in np.unique(piece)}
    for side in sides:
        backed = support_mask(centers, [side], project, distance)
        for i in seen:
            if backed[piece == i].mean() > 0.5: seen[i] += 1
    gone = np.array([i for i, n in seen.items() if n < min_sides])
    drop[idx[np.isin(piece, gone)]] = True
    return drop


def apply(kind, data, sides, project, distance, loose_min_sides=1):
    extra = {}
    if kind == "mesh":
        V, F, _ = data
        centers = V[F].mean(axis=1) if len(F) else np.empty((0, 3))
        removed = ~support_mask(centers, sides, project, distance)
        if loose_min_sides > 1:
            kept = np.flatnonzero(~removed); loose = one_sided_pieces(V, F[kept], sides, project, distance, loose_min_sides)
            removed[kept[loose]] = True; extra = {"loose_removed": int(loose.sum()), "loose_min_sides": int(loose_min_sides)}
        out = apply_mask("mesh", data, removed)
    else:
        removed = ~support_mask(data["P"], sides, project, distance)
        out = {k: (v[~removed] if k in ("P", "N", "W", "NF", "S") else v)
               for k, v in data.items()}
    return out, removed, dict({"removed": int(removed.sum()), "removed_pct": round(100 * float(removed.mean()), 2) if len(removed) else 0,
                               "distance_mm": distance, "sides": len(sides)}, **extra)


def job_apply(job, kind, data):
    sides = jload(job["sides_json"])["sides"]
    return apply(kind, data, sides, job["project"], float(job["params"]["distance_mm"]), int(job["params"].get("loose_min_sides", 1)))


@register
class MatchCleanedSides(Tool):
    name = "match_cleaned_sides"; label = "Match the cleaned sides"; version = 2; mem_gb = 6
    kinds = ("mesh", "points")
    modules = ("tools/match_sides.py", "tools/common.py", "tools/edits.py", "plyio.py")
    libs = ("numpy", "scipy")

    def execute(self, ctx):
        if "lineup" not in ctx.inputs:
            raise ValueError("Match the cleaned sides needs the line-up")
        return run_tool_job(ctx, self)

    def summary(self, p):
        return "%s mm" % p["distance_mm"] + (", loose pieces from %d sides" % p["loose_min_sides"] if p.get("loose_min_sides", 1) > 1 else "")
