"""Scan color draws the scanner's photo when the side has fuse_mesh_tex.ply + .jpg with the same faces as the shown
mesh (issue #3: the textured mesh was used nowhere but OBJ export). Each face gets its own corners in the same face
order, so face i stays face i for flags and picking."""
import struct
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from app2.builder import scan_texture as ST
from app2.builder import view_data as VD

V = np.array([[0, 0, 0], [10, 0, 0], [10, 10, 0], [0, 10, 0]], np.float32)
F = np.array([[0, 1, 2], [0, 2, 3]], np.uint32)
UV = np.array([[0, 0, 1, 0, 1, 1], [0, 0, 1, 1, 0, 1]], np.float32)


def write_side(d, faces_tex=F, picture=True):
    d.mkdir(parents=True, exist_ok=True)
    n = np.zeros((len(V), 3), np.float32); n[:, 2] = 1
    rgb = b"".join(struct.pack("<6f4B", *V[i], *n[i], 200, 50, 50, 255) for i in range(len(V)))
    head = ("ply\nformat binary_little_endian 1.0\nelement vertex %d\nproperty float x\nproperty float y\nproperty float z\n"
            "property float nx\nproperty float ny\nproperty float nz\nproperty uchar red\nproperty uchar green\nproperty uchar blue\n"
            "property uchar alpha\nelement face %d\nproperty list uchar uint vertex_indices\nend_header\n" % (len(V), len(F)))
    (d / "fuse_mesh_rgb.ply").write_bytes(head.encode() + rgb + b"".join(struct.pack("<B3I", 3, *f) for f in F))
    head = ("ply\nformat binary_little_endian 1.0\ncomment TextureFile fuse_mesh_tex.jpg\nelement vertex %d\nproperty float x\n"
            "property float y\nproperty float z\nproperty float nx\nproperty float ny\nproperty float nz\nelement face %d\n"
            "property list uchar uint vertex_indices\nproperty list uchar float texcoord\nend_header\n" % (len(V), len(faces_tex)))
    verts = b"".join(struct.pack("<6f", *V[i], *n[i]) for i in range(len(V)))
    faces = b"".join(struct.pack("<B3IB6f", 3, *f, 6, *uv) for f, uv in zip(faces_tex, UV))
    (d / "fuse_mesh_tex.ply").write_bytes(head.encode() + verts + faces)
    if picture:
        from PIL import Image
        a = np.zeros((32, 64, 3), np.uint8); a[:16] = (255, 0, 0); a[16:] = (0, 0, 255)       # top red, bottom blue
        Image.fromarray(a).save(d / "fuse_mesh_tex.jpg", quality=95)
    return d / "fuse_mesh_rgb.ply"


def test_the_photo_coordinates_are_read_per_corner_and_turned_for_opengl(tmp_path):
    mesh = write_side(tmp_path / "side")
    uv, pic = ST.texcoords_for(str(mesh), F)
    assert pic.endswith("fuse_mesh_tex.jpg") and uv.shape == (6, 2)
    assert np.allclose(uv[:, 0], UV.reshape(-1, 2)[:, 0]) and np.allclose(uv[:, 1], 1 - UV.reshape(-1, 2)[:, 1])
    a = ST.load_picture(pic)
    assert a.shape == (32, 64, 3) and a[2, 2, 0] > 200 and a[-2, 2, 2] > 200       # top row first


def test_no_photo_when_faces_differ_or_the_picture_is_missing(tmp_path):
    assert ST.texcoords_for(str(write_side(tmp_path / "a", faces_tex=F[::-1])), F) is None
    assert ST.texcoords_for(str(write_side(tmp_path / "b", picture=False)), F) is None
    other = tmp_path / "b" / "model.ply"; other.write_bytes((tmp_path / "b" / "fuse_mesh_rgb.ply").read_bytes())
    assert ST.texcoords_for(str(other), F) is None                                   # only the scanner's own meshes


def test_scan_color_draws_the_photo_and_keeps_the_face_order(tmp_path):
    mesh = write_side(tmp_path / "side")
    got = []
    w = VD.ViewLoader(got.append)
    try:
        req = dict(items=[dict(key="m", path=str(mesh))], mode="scan_color", check_mem=False)
        o = w._load(req)["items"][0]
        assert o["uv"].shape == (6, 2) and o["picture"].shape == (32, 64, 3)
        assert o["F"].tolist() == [[0, 1, 2], [3, 4, 5]] and np.allclose(o["V"], V[F.reshape(-1)])
        assert o["vertex_rgb"].shape == (6, 3)
        shaded = w._load(dict(req, mode="shaded"))["items"][0]
        assert "uv" not in shaded and shaded["F"].tolist() == F.tolist()
    finally:
        w.close()
