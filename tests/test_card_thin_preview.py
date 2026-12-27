"""A model too big to load whole still gets a card picture: every Nth triangle read straight from the file."""
import numpy as np

from app2 import project_preview as PP
from scanner.stages import plyio


def _grid_mesh(path, n=60):
    xs, ys = np.meshgrid(np.arange(n, dtype=np.float32), np.arange(n, dtype=np.float32))
    V = np.stack([xs.ravel(), ys.ravel(), np.sin(xs.ravel() / 5)], 1)
    F = []
    for y in range(n - 1):
        for x in range(n - 1):
            a = y * n + x; F += [(a, a + 1, a + n), (a + 1, a + n + 1, a + n)]
    plyio.write_mesh(str(path), V, np.array(F, np.int64))
    return V, np.array(F)


def test_thin_mesh_keeps_every_nth_face(tmp_path):
    V, F = _grid_mesh(tmp_path / "m.ply")
    P, G = PP.thin_mesh(str(tmp_path / "m.ply"), max_faces=500)
    step = (len(F) + 499) // 500
    assert len(G) == len(F[::step])
    assert np.allclose(P[G], V[F[::step]])          # same triangles, renumbered


def test_thin_mesh_refuses_ascii(tmp_path):
    p = tmp_path / "a.ply"
    p.write_text("ply\nformat ascii 1.0\nelement vertex 3\nproperty float x\nproperty float y\nproperty float z\n"
                 "element face 1\nproperty list uchar int vertex_indices\nend_header\n0 0 0\n1 0 0\n0 1 0\n3 0 1 2\n")
    assert PP.thin_mesh(str(p)) is None


def test_big_model_gets_a_picture(tmp_path, monkeypatch):
    _grid_mesh(tmp_path / "model.ply")
    monkeypatch.setattr(PP, "RENDER_LIMIT", 1)      # everything counts as too big
    raw = PP.preview_bytes({"path": str(tmp_path), "model": str(tmp_path / "model.ply"), "pictures": []})
    assert raw and raw[:4] == b"\x89PNG"
