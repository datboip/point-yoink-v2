"""A side the scanner processed with color has fuse_mesh_rgb.ply and no fuse_mesh.ply: that mesh is opened and drawn on
the card, not the fuse.ply point cloud (issue #3, MIRACO Plus)."""
import os
os.environ.setdefault("POINTYOINK_NO_DEVICE", "1")
from app2.imported_projects import imported_project, scanner_mesh, SCANNER_MESHES

PLY = "ply\nformat ascii 1.0\nelement vertex 3\nproperty float x\nproperty float y\nproperty float z\nelement face %d\nproperty list uchar int vertex_indices\nend_header\n0 0 0\n1 0 0\n0 1 0\n%s"


def side(tmp_path, *names):
    d = tmp_path / "p" / "data" / "11292026204401"; d.mkdir(parents=True)
    for n in names: (d / n).write_text(PLY % ((1, "3 0 1 2\n") if "mesh" in n else (0, "")))
    return d


def test_the_color_mesh_wins_over_the_point_cloud(tmp_path):
    d = side(tmp_path, "fuse.ply", "fuse_mesh_rgb.ply", "fuse_mesh_tex.ply")
    assert scanner_mesh(d).name == "fuse_mesh_rgb.ply"
    kind, models = imported_project(tmp_path / "p")
    assert kind == "models" and models[0]["path"].endswith("fuse_mesh_rgb.ply") and models[0]["faces"]


def test_plain_mesh_and_point_cloud_still_work(tmp_path):
    assert scanner_mesh(side(tmp_path / "a", "fuse.ply", "fuse_mesh.ply")).name == "fuse_mesh.ply"
    assert scanner_mesh(side(tmp_path / "b", "fuse.ply")).name == "fuse.ply"
    assert SCANNER_MESHES[0] == "fuse_mesh_rgb.ply"


def test_the_project_card_draws_the_color_mesh(tmp_path):
    from app2.project_preview import project_rows
    side(tmp_path, "fuse.ply", "fuse_mesh_rgb.ply")
    (tmp_path / "p" / ".pointyoink-models-only").write_text("")
    row = project_rows(tmp_path)[0]
    assert row["model"].endswith("fuse_mesh_rgb.ply")
