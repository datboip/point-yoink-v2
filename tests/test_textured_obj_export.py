"""The scanner's textured mesh (fuse_mesh_tex.ply + .jpg, issue #3) exports as OBJ + MTL + the same picture."""
import os, struct, tempfile
from pathlib import Path
os.environ.setdefault("POINTYOINK_CONFIG", str(Path(tempfile.mkdtemp(prefix="pointyoink-tex-")) / "config.json"))
os.environ.setdefault("POINTYOINK_NO_DEVICE", "1")
from PIL import Image

from app2.builder.export_model import texture_of, write_textured_obj
from app2.imported_projects import imported_project


def textured_ply(path, pic="fuse_mesh_tex.jpg"):
    """Two triangles, binary, texture coordinates per face corner (the layout MeshLab and the MIRACO write)."""
    V = [(0, 0, 0), (10, 0, 0), (10, 10, 0), (0, 10, 0)]
    F = [((0, 1, 2), (0, 0, 1, 0, 1, 1)), ((0, 2, 3), (0, 0, 1, 1, 0, 1))]
    head = ("ply\nformat binary_little_endian 1.0\ncomment TextureFile %s\nelement vertex 4\nproperty float x\n"
            "property float y\nproperty float z\nelement face 2\nproperty list uchar int vertex_indices\n"
            "property list uchar float texcoord\nend_header\n" % pic).encode()
    body = b"".join(struct.pack("<3f", *v) for v in V)
    for idx, uv in F: body += struct.pack("<B3i", 3, *idx) + struct.pack("<B6f", 6, *uv)
    Path(path).write_bytes(head + body)
    Image.new("RGB", (8, 8), (200, 40, 40)).save(Path(path).with_name(pic), quality=90)


def test_textured_ply_writes_obj_mtl_and_the_same_picture(tmp_path):
    ply = tmp_path / "fuse_mesh_tex.ply"; textured_ply(ply)
    assert texture_of(str(ply)) == str(tmp_path / "fuse_mesh_tex.jpg")
    out = tmp_path / "out" / "part_model.obj"; out.parent.mkdir()
    r = write_textured_obj(str(ply), str(out))
    text = out.read_text()
    assert "mtllib part_model.mtl" in text and text.count("\nv ") >= 4 and text.count("\nvt ") >= 4 and text.count("\nf ") == 2
    assert "/" in text.split("\nf ", 1)[1].splitlines()[0]
    assert "map_Kd part_model.jpg" in (tmp_path / "out" / "part_model.mtl").read_text()
    assert (tmp_path / "out" / "part_model.jpg").read_bytes() == (tmp_path / "fuse_mesh_tex.jpg").read_bytes()
    assert r["faces"] == 2 and not [p for p in os.listdir(out.parent) if p.endswith(".part")]


def test_missing_picture_means_no_texture(tmp_path):
    ply = tmp_path / "fuse_mesh_tex.ply"; textured_ply(ply); (tmp_path / "fuse_mesh_tex.jpg").unlink()
    assert texture_of(str(ply)) is None


def test_imported_side_knows_its_texture(tmp_path):
    side = tmp_path / "P" / "data" / "s1"; side.mkdir(parents=True)
    textured_ply(side / "fuse_mesh_tex.ply")
    (side / "fuse_mesh_rgb.ply").write_bytes((side / "fuse_mesh_tex.ply").read_bytes())
    kind, sides = imported_project(tmp_path / "P")
    assert kind == "models" and sides[0]["texture"] == str(side / "fuse_mesh_tex.ply")


def test_color_words(tmp_path):
    from app2.imported_projects import color_words, ply_has_color
    side = tmp_path / "s"; side.mkdir()
    grey = side / "grey.ply"; grey.write_bytes(b"ply\nformat ascii 1.0\nelement vertex 0\nproperty float x\nend_header\n")
    rgb = side / "rgb.ply"; rgb.write_bytes(b"ply\nformat ascii 1.0\nelement vertex 0\nproperty float x\nproperty uchar red\nend_header\n")
    assert not ply_has_color(grey) and ply_has_color(rgb)
    assert color_words(grey) == "" and color_words(rgb) == "Color"
    textured_ply(side / "fuse_mesh_tex.ply")
    assert color_words(grey, side) == "Color, with a photo texture"
