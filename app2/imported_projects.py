# SPDX-License-Identifier: AGPL-3.0-or-later
"""Identify scanner projects that have models but no PointYoink tracking."""
from pathlib import Path


# The scanner's own model of a side, best first: with color or texture on it writes fuse_mesh_rgb.ply and no fuse_mesh.ply,
# and fuse.ply is only the point cloud (issue #3, MIRACO Plus, 2026-12-09).
SCANNER_MESHES = ("fuse_mesh_rgb.ply", "fuse_mesh.ply", "fuse.ply")


def scanner_mesh(side):
    """The best model file the scanner left in a side folder, or None."""
    side = Path(side)
    return next((p for p in (side / n for n in SCANNER_MESHES) if p.is_file() and not p.is_symlink()), None)


def ply_has_color(path):
    """True when a PLY's vertices carry colors (red/green/blue in its header). Reads only the header."""
    try:
        with open(path, "rb") as f: head = f.read(8192).split(b"end_header", 1)[0].decode("latin-1")
    except OSError: return False
    vertex = False
    for line in head.splitlines():
        t = line.split()
        if t[:1] == ["element"]: vertex = t[1:2] == ["vertex"]
        elif vertex and t[:1] == ["property"] and t[-1] in ("red", "r", "diffuse_red"): return True
    return False


def color_words(model, side=None):
    """What the model's color is, in a few words, or "" for none: "Color, with a photo texture" when the scanner also
    made its textured mesh, "Color" when the mesh has colors."""
    tex = side is not None and (Path(side) / "fuse_mesh_tex.ply").is_file() and (Path(side) / "fuse_mesh_tex.jpg").is_file()
    if tex: return "Color, with a photo texture"
    return "Color" if model and ply_has_color(model) else ""


RAW_ONLY_MESSAGE = ("This project only has raw scan frames. Choose Prepare on its card in Your projects to make "
                    "its sides available in Build.")

# Some scanners (MIRACO Plus, issue #3) keep a side's frames in one cache/frames.dataset file that this version can't read.
PACKED_MESSAGE = ("This project's scan frames are stored in a format this version of PointYoink can't read yet, "
                  "so it can't be built here. Models the scanner made from it still open.")


def imported_project(path):
    """Return (kind, model sides). Tracked PointYoink projects keep their normal Build flow."""
    data = Path(path) / "data"
    try:
        sides = sorted(p for p in data.iterdir() if p.is_dir() and not p.is_symlink())
    except OSError:
        return "empty", []
    if any((side / "cache" / "pointyoink_track.json").is_file() for side in sides):
        return "tracked", []

    models = []
    for side in sides:
        model = scanner_mesh(side)
        if model is None:
            continue
        try:
            from stages import plyio
            faces = bool(plyio.counts(str(model)).get("face", 0))
        except (OSError, ValueError, KeyError):
            faces = False
        tex = side / "fuse_mesh_tex.ply"            # the same mesh with the color photo wrapped on (texture on)
        from app2.builder.export_model import texture_of
        texture = str(tex) if tex.is_file() and not tex.is_symlink() and texture_of(str(tex)) else None
        models.append(dict(name=side.name, path=str(model), preview=str(side / "preview.png"), faces=faces, texture=texture))
    if models:
        return "models", models
    if any(any(cache.glob("*.dph")) or any(cache.glob("*.inf")) for cache in (side / "cache" for side in sides) if cache.is_dir()):
        return "raw_only", []
    if any((side / "cache" / "frames.dataset").is_file() for side in sides):
        return "packed", []
    return "empty", []
