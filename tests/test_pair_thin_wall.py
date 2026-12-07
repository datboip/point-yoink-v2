"""A thin sheet part scanned top then bottom: the pair fit must not lay the bottom face on the top face (2026-12-04,
"3 wheel dolly": the middle plate cancelled out in fusion and was removed)."""
import os, sys
import numpy as np
sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "scanner"))
import open3d as o3d
import pair_all as pa

THICK = 2.0


def _cloud(P, N):
    c = o3d.geometry.PointCloud(); c.points = o3d.utility.Vector3dVector(P); c.normals = o3d.utility.Vector3dVector(N)
    return dict(B=c, C=c.voxel_down_sample(2.5), voxel=1.0)


def _ball(center, r=9.0, n=2500):
    rng = np.random.default_rng(3); d = rng.normal(size=(n, 3)); d /= np.linalg.norm(d, axis=1)[:, None]
    return center + r * d, d


def _sides(thick=THICK):
    """Side 1 sees the plate's top face, side 2 its bottom face; both see three balls (the wheels)."""
    g = np.mgrid[-40:40.5:1.0, -30:30.5:1.0].reshape(2, -1).T; z = np.zeros(len(g))
    top = np.c_[g, z + thick], np.tile([0, 0, 1.0], (len(g), 1)); bot = np.c_[g, z], np.tile([0, 0, -1.0], (len(g), 1))
    balls = [_ball(np.array(c, float)) for c in ((-48, -20, 1), (48, -20, 1), (0, 38, 1))]
    bp = np.vstack([b[0] for b in balls]); bn = np.vstack([b[1] for b in balls])
    return _cloud(np.vstack([top[0], bp]), np.vstack([top[1], bn])), _cloud(np.vstack([bot[0], bp]), np.vstack([bot[1], bn]))


def _pressed():
    T = np.eye(4); T[2, 3] = THICK - 0.2; return T      # what plain ICP lands on: the bottom face 0.2 mm under the top face


def test_pressed_flat_wall_is_seen():
    base, mov = _sides()
    assert pa.opposed(base, mov, _pressed()) > pa.OPPOSED
    assert pa.opposed(base, mov, np.eye(4)) < 0.05      # at its real thickness nothing faces the wrong way within reach


def test_the_fit_gets_its_thickness_back():
    base, mov = _sides(); T, took = pa.faced(base, mov, _pressed())
    assert took and abs(T[2, 3]) < 0.3 and np.linalg.norm(T[:2, 3]) < 0.3


def test_a_good_fit_is_left_exactly_alone():
    base, mov = _sides(); T0 = np.eye(4); T, took = pa.faced(base, mov, T0)
    assert not took and T is T0


def test_no_same_facing_overlap_keeps_the_fit():
    """A bare sheet, top only against bottom only: nothing to carry the finish, so the fit it had stays."""
    g = np.mgrid[-40:40.5:1.0, -30:30.5:1.0].reshape(2, -1).T; z = np.zeros(len(g))
    base = _cloud(np.c_[g, z + THICK], np.tile([0, 0, 1.0], (len(g), 1))); mov = _cloud(np.c_[g, z], np.tile([0, 0, -1.0], (len(g), 1)))
    T0 = _pressed(); T, took = pa.faced(base, mov, T0)
    assert not took and T is T0
