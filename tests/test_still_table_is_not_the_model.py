# SPDX-License-Identifier: AGPL-3.0-or-later
"""A build never keeps the still table under a turntable in place of the part. Made-up scenes: a table 45 mm under a
round bed, seen around it, and a part on the bed."""
import json, os, struct, subprocess, sys
from pathlib import Path

import numpy as np
import open3d as o3d

ROOT = Path(__file__).resolve().parents[1]

DESK = -45.0


def layer(r0, r1, z, step=1.0, a0=0.0, a1=360.0, wave=0.0):
    """A flat ring (or a sector of it) at height z, its surface wavy by wave mm."""
    r = np.arange(r0, r1 + step, step); a = np.radians(np.arange(a0, a1 + .1, 1.0)); A, Q = np.meshgrid(a, r)
    V = np.stack([Q * np.cos(A), Q * np.sin(A), z + wave * np.sin(Q / 4) * np.cos(3 * A)], -1).reshape(-1, 3)
    i = np.arange(len(V)).reshape(A.shape); a_, b, c, d = i[:-1, :-1].ravel(), i[1:, :-1].ravel(), i[1:, 1:].ravel(), i[:-1, 1:].ravel()
    return o3d.geometry.TriangleMesh(o3d.utility.Vector3dVector(V), o3d.utility.Vector3iVector(np.vstack([np.c_[a_, b, c], np.c_[a_, c, d]])))


def part(z0=12.0, z1=70.0):
    """The part's upper body: what stands under z0 was not seen."""
    return o3d.geometry.TriangleMesh.create_sphere(1.0, 40).scale(1.0, (0, 0, 0)).transform(
        np.array([[18., 0, 0, 0], [0, 12., 0, 0], [0, 0, (z1 - z0) / 2, (z0 + z1) / 2], [0, 0, 0, 1.]]))


def cut(tmp_path, mesh, plane=None):
    scan = tmp_path / "scan"; (scan / "cache").mkdir(parents=True, exist_ok=True); M = []
    for a in np.linspace(0, 2 * np.pi, 24, endpoint=False):
        T = np.eye(4); T[:3, 3] = [200 * np.cos(a), 200 * np.sin(a), 180]; M.append(T)
    (scan / "cache/pointyoink_register_pose.pose").write_bytes(
        struct.pack("<i", len(M)) + b"".join(struct.pack("<ii16d", 0, i, *T.ravel()) for i, T in enumerate(M)))
    raw, out, pout = tmp_path / "raw.ply", tmp_path / "cut.ply", tmp_path / "plane.json"
    mesh.compute_vertex_normals(); o3d.io.write_triangle_mesh(str(raw), mesh); args = []
    if plane: (tmp_path / "live.json").write_text(json.dumps(plane)); args = ["--plane", str(tmp_path / "live.json")]
    r = subprocess.run([sys.executable, str(ROOT / "scanner/strip_table.py"), str(scan), str(out), "--mesh", str(raw), "--plane-out", str(pout)] + args,
                       env=dict(os.environ, OMP_NUM_THREADS="2", OPENBLAS_NUM_THREADS="1"), capture_output=True, text=True)
    assert r.returncode == 0, r.stdout + r.stderr
    return np.asarray(o3d.io.read_triangle_mesh(str(out)).vertices), json.loads(pout.read_text()), r.stdout


def test_a_skin_of_the_table_over_the_cut_is_not_the_part(tmp_path):
    # the cut was found on the table itself: its wavy surface stays over the cut as the biggest piece, on one side only
    mesh = layer(80, 135, DESK + 3, 0.5, 0, 140, wave=1.5) + layer(20, 60, 0.0) + part()
    V, plane, text = cut(tmp_path, mesh, dict(n=[0, 0, 1], d=DESK, margin=1.0, source="auto"))
    assert "STAGE still_layer" in text
    assert np.hypot(*V[:, :2].T).max() < 70 and V[:, 2].max() > 65 and V[:, 2].min() > -1        # the part and the bed it stood on
    assert DESK + plane["margin"] > DESK + 4                                                       # and the final merge leaves the skin out too


def test_a_near_table_beside_a_found_bed_goes(tmp_path):
    mesh = layer(66, 135, DESK, 0.5) + layer(20, 60, 0.0) + part()
    V, plane, _ = cut(tmp_path, mesh, dict(n=[0, 0, 1], d=0.0, margin=1.0, source="bed", dots=7, centre=[0, 0, 0], radius_mm=62.0))
    assert V[:, 2].min() > 1 and V[:, 2].max() > 65 and np.hypot(*V[:, :2].T).max() < 25
    assert 5 < plane["outside_below_mm"] < 40 and plane["margin"] == 1.0


def test_a_base_plate_under_the_part_stays_with_what_stands_on_it(tmp_path):
    V, _, text = cut(tmp_path, layer(0.5, 50, 3.0, 0.5) + part(), dict(n=[0, 0, 1], d=0.0, margin=1.0))
    assert "still_layer" not in text
    assert V[:, 2].min() < 4 and V[:, 2].max() > 65


def test_a_low_ring_alone_is_the_part(tmp_path):
    V, _, text = cut(tmp_path, layer(30, 50, 3.0, 0.5), dict(n=[0, 0, 1], d=0.0, margin=1.0))
    assert "still_layer" not in text and len(V)


def test_an_overhang_joined_to_the_part_stays(tmp_path):
    # a wide shade whose rim hangs under the bed's level: one surface with the part, not a table
    r = np.linspace(4, 110, 200); prof = np.where(r < 90, 60 - 80 * (r / 90) ** 2, -20.0)
    a = np.radians(np.arange(0, 360.1, 2)); A, Q = np.meshgrid(a, r); Z = np.repeat(prof[:, None], len(a), 1)
    V = np.stack([Q * np.cos(A), Q * np.sin(A), Z], -1).reshape(-1, 3); i = np.arange(len(V)).reshape(A.shape)
    a_, b, c, d = i[:-1, :-1].ravel(), i[1:, :-1].ravel(), i[1:, 1:].ravel(), i[:-1, 1:].ravel()
    shade = o3d.geometry.TriangleMesh(o3d.utility.Vector3dVector(V), o3d.utility.Vector3iVector(np.vstack([np.c_[a_, b, c], np.c_[a_, c, d]])))
    out, _, _ = cut(tmp_path, shade, dict(n=[0, 0, 1], d=0.0, margin=1.0, source="bed", dots=9, centre=[0, 0, 0], radius_mm=62.0))
    assert np.hypot(*out[:, :2].T).max() > 105 and out[:, 2].min() < -19
