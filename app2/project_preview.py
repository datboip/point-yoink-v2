# SPDX-License-Identifier: AGPL-3.0-or-later
"""Project cards and small PNG previews, separate from scan/model data."""
import json
from datetime import datetime
import os
import re
import tempfile
from pathlib import Path

from scanner.adopt_device_scan import is_models_only

PREVIEW_NAME = '.pointyoink-preview.png'
# How a saved preview was made, written into the PNG itself (a text field). Cards trust only these (2.0.8, "why this green,
# rest not"): a preview with no tag, or an older number, was a grab of the Build view in whatever look it had, and is redone once.
PREVIEW_TAG = 'pointyoink-preview'
RENDERED = 'gray-3'          # drawn here from the model, plain shaded, the same way for every project
CHOSEN = 'chosen'            # View > Use this view as the project picture: the user's own pick stays
VIEW = 'view-2'              # a grab of the Build view in a plain look: only for a model too big to draw here
RENDER_LIMIT = 256 * 1024 ** 2
CARD_FACES = 40000           # the card draws at most this many triangles


def thin_mesh(path, max_faces=CARD_FACES):
    """Every Nth triangle of a binary PLY, read straight from the file (memory-mapped): (V float32 (k,3), F (m,3)) with
    only the vertices those triangles use, or None for a file this can't read (ASCII, mixed polygons, no faces). A model
    too big to load whole still gets a card picture this way."""
    import numpy as np
    from scanner.stages import plyio
    try:
        fmt, els, off = plyio.read_header(path)
        if fmt not in ('binary_little_endian', 'binary_big_endian') or [e[0] for e in els] != ['vertex', 'face']: return None
        end = '<' if fmt == 'binary_little_endian' else '>'
        (_, nv, vprops), (_, nf, fprops) = els
        if not nf or any(len(p) != 2 for p in vprops) or len(fprops) != 1 or len(fprops[0]) != 4: return None
        vdt = np.dtype([(p[0], end + p[1]) for p in vprops])
        rec = np.dtype([('c', end + fprops[0][2]), ('i', end + fprops[0][3], (3,))])
        if os.path.getsize(path) != off + nv * vdt.itemsize + nf * rec.itemsize: return None     # not all triangles
        V = np.memmap(path, vdt, 'r', offset=off, shape=(nv,))
        Fm = np.memmap(path, rec, 'r', offset=off + nv * vdt.itemsize, shape=(nf,))
        pick = Fm[::max(1, (nf + max_faces - 1) // max_faces)]
        if not (pick['c'] == 3).all(): return None
        F = pick['i'].astype(np.int64)
        if not len(F) or F.max() >= nv: return None
        used, F = np.unique(F, return_inverse=True)
        Vs = V[used]; P = np.stack([Vs['x'], Vs['y'], Vs['z']], 1).astype(np.float32)
        return P, F.reshape(-1, 3)
    except (OSError, ValueError, KeyError, IndexError):
        return None


def preview_tag(path):
    """How the preview at path was made (RENDERED, CHOSEN, VIEW), or '' for one saved before 2.0.8 or by anything else."""
    from PIL import Image
    try:
        with Image.open(path) as im: return str((getattr(im, 'text', None) or {}).get(PREVIEW_TAG, ''))
    except (OSError, ValueError, SyntaxError):
        return ''


META_NAME = '.pointyoink-home.json'


def project_name(project):
    try:
        meta = json.loads((Path(project) / META_NAME).read_text())
        return str(meta.get('name') or '') if isinstance(meta, dict) else ''
    except (OSError, ValueError):
        return ''


def needs_name(name):
    return not name.strip() or bool(re.fullmatch(r'Project(?:Live)?[0-9]+', name, re.IGNORECASE))


def rename_project(project, name):
    """Store a friendly name, keeping the folder, scans, and other metadata intact."""
    name = name.strip()
    if not name: raise ValueError('Enter a project name.')
    if len(name) > 100: raise ValueError('Use 100 characters or fewer.')
    dest = Path(project) / META_NAME
    meta = json.loads(dest.read_text()) if dest.exists() else {}
    if not isinstance(meta, dict): raise ValueError('Project details could not be read.')
    meta['name'] = name
    _atomic_write(dest, (json.dumps(meta, indent=2) + '\n').encode())
    return name


def _atomic_write(dest, raw):
    temporary = None
    try:
        with tempfile.NamedTemporaryFile(dir=dest.parent, prefix='.pointyoink-', delete=False) as f:
            temporary = f.name; f.write(raw)
        os.replace(temporary, dest); temporary = None
    finally:
        if temporary:
            try: os.unlink(temporary)
            except OSError: pass


def scan_time(folder_name):
    """The time a scanner project was scanned, from its folder name (ProjectMMDDYYYYHHMMSS or ProjectLive...), or None."""
    m = re.fullmatch(r'Project(?:Live)?(\d{2})(\d{2})(\d{4})(\d{2})(\d{2})(\d{2})', folder_name)
    if not m: return None
    mo, d, y, h, mi, se = map(int, m.groups())
    try: return datetime(y, mo, d, h, mi, se).timestamp()
    except ValueError: return None


BACKUP_WORDS = {
    "none": ("only copy", "Scanned with this app, so these frames exist only on this PC. There is no backup."),
    "scanner": ("from scanner", "This project came from the scanner, which still has its own copy unless you deleted it there."),
    "unknown": ("", ""),
}


def backup_kind(path):
    """Where else the scan data lives: "scanner" (a project the MIRACO made: Project<14 digits>, or a models-only import),
    "none" (scanned live with this app: ProjectLive..., the only copy), else "unknown"."""
    p = Path(path); name = p.name
    if name.startswith("ProjectLive"): return "none"
    if re.fullmatch(r"Project\d{14}", name) or (p / ".pointyoink-models-only").is_file(): return "scanner"
    return "unknown"


def _color(model, sides):
    from app2.imported_projects import color_words
    words = next((w for w in (color_words(model, side) for side in sides) if w), "") if sides else ""
    return words or color_words(model)


def project_rows(folder):
    root = Path(folder).expanduser()
    projects = [root] if (root / 'data').is_dir() else list(root.iterdir())
    rows = []
    for p in projects:
        if not p.is_dir() or not (p / 'data').is_dir():
            continue
        try:
            meta = json.loads((p / '.pointyoink-home.json').read_text())
            if not isinstance(meta, dict): meta = {}
        except (OSError, ValueError):
            meta = {}
        models = [f for f in p.glob('*.ply') if f.is_file()]
        models.sort(key=lambda f: f.stat().st_mtime, reverse=True)
        model = p / 'model.ply' if (p / 'model.ply').is_file() else next(iter(models), None)
        if model is None:                         # a model-only project: its first side's finished mesh is the model the card draws (not the scanner's white preview sheet)
            from app2.imported_projects import SCANNER_MESHES
            model = next((f for n in SCANNER_MESHES[:2] for f in sorted((p / 'data').glob('*/' + n)) if f.is_file() and not f.is_symlink()), None)
        sides = [f for f in (p / 'data').iterdir() if f.is_dir()]
        stamp = scan_time(p.name) or max([f.stat().st_mtime for f in sides + models] or [(p / 'data').stat().st_mtime])   # a scanner project: when it was scanned
        pictures = [p / PREVIEW_NAME, p / 'model.png']
        pictures.extend(f for f in sorted(p.glob('*.png'), key=lambda f: f.stat().st_mtime, reverse=True)
                        if not any(w in f.name for w in ('needs', 'compare', 'plane')))      # a coverage map or a comparison is not the model
        pictures.extend(sorted((p / 'data').glob('*/preview.png')))        # the scanner's own side pictures
        name = str(meta.get('name') or p.name); t = scan_time(p.name)
        shown = ('Scan · ' + datetime.fromtimestamp(t).strftime('%b %d, %I:%M %p').replace(' 0', ' ')) if needs_name(name) and t else name
        rows.append(dict(backup=backup_kind(p), path=str(p.resolve()), name=shown, unnamed=needs_name(name), folder=p.name, models_only=is_models_only(p),
                         date=stamp, sides=len(sides), model=str(model) if model else None, color=_color(model, sides),
                         pictures=[str(f) for f in pictures if f.is_file()]))
    return sorted(rows, key=lambda row: row['date'], reverse=True)


def preview_bytes(row, force=False):
    """Read an existing image or render a bounded mesh preview on a worker thread."""
    import io
    from PIL import Image
    cache = Path(row['path']) / PREVIEW_NAME
    stale = False; tag = preview_tag(cache) if cache.is_file() else ''
    if cache.is_file() and row['model']:
        try: stale = cache.stat().st_mtime_ns < Path(row['model']).stat().st_mtime_ns
        except OSError: stale = True
        if tag not in (RENDERED, CHOSEN): stale = True      # made another way (an old view grab, maybe in a coverage look): draw it again
    pictures = [] if force or stale else ([str(cache)] if cache.is_file() else []) + row['pictures']
    if row['model']:
        pictures = [p for p in pictures if Path(p).name == PREVIEW_NAME]
    for path in pictures:
        try:
            with Image.open(path) as source:
                source.thumbnail((560, 320)); image = source.convert('RGB')
                data = io.BytesIO(); image.save(data, format='PNG'); return data.getvalue()
        except (OSError, ValueError):
            continue
    if not row['model']:
        if force: raise ValueError('Build a model to generate its preview.')
        return None
    from app2.builder.view_data import estimate_bytes, load_file
    import numpy as np
    import shade
    if estimate_bytes(row['model']) > RENDER_LIMIT:
        thin = thin_mesh(row['model'], CARD_FACES)          # a big model: only the triangles the card draws, read from the file
        if thin is None:
            if force: raise ValueError('Open the model in Build to save its preview.')
            if tag == VIEW:                                 # unreadable this way: the plain-look grab Build saved is its picture
                try:
                    with Image.open(cache) as source:
                        source.thumbnail((560, 320)); data = io.BytesIO(); source.convert('RGB').save(data, format='PNG'); return data.getvalue()
                except (OSError, ValueError): pass
            return None
        model = dict(kind='mesh', V=thin[0], F=thin[1])
    else:
        model = load_file(row['model'])
    if model['kind'] != 'mesh' or not len(model['V']) or not len(model['F']):
        return None
    vertices = model['V'].astype(np.float64)
    vertices -= (vertices.min(0) + vertices.max(0)) / 2
    vertices *= .85 / max(float(np.abs(vertices).max()), 1e-9)
    faces = model['F'][::max(1, (len(model['F']) + CARD_FACES - 1) // CARD_FACES)]
    # Plain gray for every project, a colored scan too: a black part drawn in its own color was a dark smudge on the dark card
    # (2026-12-03: "does this have color or something"). The Build page still shows the color.
    image = shade.render(vertices, faces, size=(560, 320), grid=False, gizmo=False)
    from PIL.PngImagePlugin import PngInfo
    info = PngInfo(); info.add_text(PREVIEW_TAG, RENDERED)
    data = io.BytesIO(); image.save(data, format='PNG', pnginfo=info); raw = data.getvalue()
    dest = Path(row['path']) / PREVIEW_NAME
    if force or stale or not dest.exists():
        try: _atomic_write(dest, raw)
        except OSError:
            if force: raise
    return raw
