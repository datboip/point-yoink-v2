# SPDX-License-Identifier: AGPL-3.0-or-later
"""The scanner's photo texture for the 3D view (issue #3). With color or texture on, the MIRACO saves its model twice
in the side folder: fuse_mesh_rgb.ply (a color per vertex) and fuse_mesh_tex.ply (the same vertices and faces in the
same order, plus three texture coordinates per face) with fuse_mesh_tex.jpg, an 8192 px photo. Vertex colors smear
small detail such as printed text; the photo keeps it. Scan color draws the photo when it is there.

  texcoords_for(mesh_path, F) -> (uv, picture path) or None
      uv: (m*3, 2) float32, one per face corner in face order, v already turned for OpenGL (row 0 = top of the photo).
  load_picture(path) -> (h, w, 3) uint8, top row first, at most MAX_SIDE px on its long side.
"""
import os
import numpy as np

TEX_PLY = "fuse_mesh_tex.ply"
MESHES = ("fuse_mesh_rgb.ply", "fuse_mesh.ply")     # the scanner meshes that share the textured mesh's faces
MAX_SIDE = 8192
_SIZES = {"char": 1, "uchar": 1, "int8": 1, "uint8": 1, "short": 2, "ushort": 2, "int16": 2, "uint16": 2,
          "int": 4, "uint": 4, "int32": 4, "uint32": 4, "float": 4, "float32": 4, "double": 8, "float64": 8}


def _header(path):
    with open(path, "rb") as f: head = f.read(8192)
    end = head.find(b"end_header")
    if end < 0: return None
    nl = head.find(b"\n", end)
    if nl < 0: return None
    lines = head[:end].decode("latin-1").splitlines()
    if not lines or lines[0].strip() != "ply": return None
    fmt = None; elems = []
    for line in lines[1:]:
        t = line.split()
        if not t: continue
        if t[0] == "format": fmt = t[1]
        elif t[0] == "element": elems.append([t[1], int(t[2]), []])
        elif t[0] == "property" and elems: elems[-1][2].append(t[1:])
    return fmt, elems, nl + 1


def texcoords_for(mesh_path, F):
    """The photo's texture coordinates for a scanner mesh whose side also has the textured mesh with the very same
    faces; None when there is none or it does not match (then the view keeps the vertex colors)."""
    if os.path.basename(mesh_path) not in MESHES: return None
    ply = os.path.join(os.path.dirname(os.path.abspath(mesh_path)), TEX_PLY)
    if not os.path.isfile(ply) or os.path.islink(ply): return None
    from app2.builder.export_model import texture_of
    pic = texture_of(ply)
    if pic is None: return None
    try:
        h = _header(ply)
        if h is None or h[0] != "binary_little_endian": return None
        _fmt, elems, start = h
        if [e[0] for e in elems] != ["vertex", "face"]: return None
        (_, nv, vprops), (_, nf, fprops) = elems
        if any(p[0] == "list" or p[0] not in _SIZES for p in vprops): return None
        if nf != len(F) or len(fprops) != 2: return None
        (l1, c1, i1, n1), (l2, c2, t2, n2) = fprops
        if (l1, c1, n1, l2, c2, t2, n2) != ("list", "uchar", "vertex_indices", "list", "uchar", "float", "texcoord") or i1 not in ("uint", "int", "uint32", "int32"):
            return None
        rec = np.dtype([("n", "u1"), ("f", "<u4" if i1.startswith("u") else "<i4", 3), ("k", "u1"), ("uv", "<f4", 6)])
        at = start + nv * sum(_SIZES[p[0]] for p in vprops)
        if os.path.getsize(ply) < at + nf * rec.itemsize: return None
        r = np.fromfile(ply, rec, nf, offset=at)
        if len(r) != nf or (r["n"] != 3).any() or (r["k"] != 6).any(): return None
        if not np.array_equal(r["f"].astype(np.int64), np.asarray(F, np.int64)): return None
        uv = np.ascontiguousarray(r["uv"].reshape(-1, 2), np.float32)
        if not np.isfinite(uv).all(): return None
        uv[:, 1] = 1.0 - uv[:, 1]                   # PLY / OBJ v points up; the photo goes to OpenGL top row first
        return uv, pic
    except (OSError, ValueError):
        return None


def load_picture(path, max_side=MAX_SIDE):
    from PIL import Image
    with Image.open(path) as im:
        im = im.convert("RGB")
        if max(im.size) > max_side:
            k = max_side / max(im.size); im = im.resize((max(1, round(im.size[0] * k)), max(1, round(im.size[1] * k))), Image.LANCZOS)
        return np.ascontiguousarray(np.asarray(im, np.uint8))
