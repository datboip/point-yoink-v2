# SPDX-License-Identifier: AGPL-3.0-or-later
"""Bring RevoScan 6 scans (INSPIRE 2 and newer) into PointYoink as a project.

A RevoScan 6 scan is a folder with one <stamp>.revox (JSON: the scan's settings under "scan"), cache/frames.dataset (its
frames) and param/ (its calibration). Each picked scan becomes one side of a new project: the frames file and the
calibration are copied, and a property.rvproj is written from the .revox settings, so Prepare unpacks the frames and
Build reads the right depth size. The scan folders themselves are never changed.
"""
import json
import os
import shutil
import struct
import time
from pathlib import Path

KEEP = ("accuracy_type", "depth_width", "depth_height", "depth_scale", "ir_width", "ir_height", "rgb_width", "rgb_height",
        "scan_mode", "scan_object", "scan_texture", "surface_type")      # settings only: no ids, paths or serials


def _revox(folder):
    try: found = [p for p in Path(folder).glob("*.revox") if p.is_file() and not p.is_symlink()]
    except OSError: return None
    return found[0] if len(found) == 1 else None


def is_scan(folder):
    """A RevoScan 6 scan folder with frames PointYoink can read."""
    f = Path(folder)
    return (not f.is_symlink() and _revox(f) is not None and (f / "cache" / "frames.dataset").is_file()
            and (f / "param" / "Pl.bin").is_file())


def find_scans(folder):
    """The scans in a picked folder: the folder itself when it is one, else the scan folders right inside it, oldest
    first. [] when there are none."""
    f = Path(folder)
    if is_scan(f): return [f]
    try: subs = [p for p in f.iterdir() if p.is_dir() and is_scan(p)]
    except OSError: return []
    return sorted(subs, key=lambda p: (_created(p), p.name))


def _settings(scan):
    with open(_revox(scan), encoding="utf8") as fh: d = json.load(fh)
    return d if isinstance(d, dict) else {}


def _created(scan):
    try: return int(_settings(scan).get("create_time") or 0)
    except (OSError, ValueError, TypeError): return 0


def _side_name(data, t):
    base = t or int(time.time())
    for k in range(10000):
        name = time.strftime("%m%d%Y%H%M%S", time.localtime(base + k))
        if not (data / name).exists() and not (data / (".copying-" + name)).exists(): return name
    raise ValueError("no free side name")


def property_for(settings):
    """The property.rvproj a side gets from its .revox settings."""
    scan = settings.get("scan") if isinstance(settings.get("scan"), dict) else {}
    sp = {k: scan[k] for k in KEEP if k in scan}
    sp.setdefault("depth_scale", 0.1)
    out = dict(version="1.0", scan_param=sp, source="RevoScan " + str(settings.get("version") or "6"))
    if isinstance(scan.get("vf_count"), int): out["vf_count"] = scan["vf_count"]
    if settings.get("edit_time"): out["edit_time"] = str(settings["edit_time"])
    return out


def _sources(scan):
    """(source, path inside the side) for every file a side needs; refuses links."""
    scan = Path(scan); out = []
    for name in ("frames.dataset", "frames.dataset-wal"):
        p = scan / "cache" / name
        if p.is_symlink(): raise ValueError("%s in %s is a link" % (name, scan.name))
        if p.is_file(): out.append((p, Path("cache") / name))
    param = scan / "param"
    if param.is_symlink(): raise ValueError("param in %s is a link" % scan.name)
    for p in sorted(param.iterdir()):
        if p.is_symlink() or not p.is_file(): raise ValueError("param in %s holds a link or a folder" % scan.name)
        out.append((p, Path("param") / p.name))
    for name in ("preview.png",):
        p = scan / name
        if p.is_file() and not p.is_symlink(): out.append((p, Path(name)))
    return out


def _fit_calibration(pl, sp):
    """The scanner's Pl.bin is for its full camera size (an INSPIRE 2's 1280x1024); the copy is scaled to the depth
    size the frames come in (640x512), so the app knows the scanner by it, as for a live scan."""
    from app2.scan import inspire_device
    size = (int(sp.get("depth_width") or 0), int(sp.get("depth_height") or 0))
    if not all(size): return
    raw = pl.read_bytes()
    try:
        if struct.unpack_from("<HH", raw) != size: pl.write_bytes(inspire_device.scale_pl(raw, size))
    except (struct.error, inspire_device.RangeError): pass         # left as it is: Build scales it anyway


def import_scans(scans, library, name=None, notify=lambda done, total, side: None):
    """Copy the scans into a new project in library, one side each. -> the project folder."""
    from app2.side_moves import new_project, note_history
    plans = [(Path(s), _sources(s), property_for(_settings(s))) for s in scans]
    if not plans: raise ValueError("no RevoScan scans picked")
    total = sum(os.path.getsize(a) for _s, files, _p in plans for a, _b in files); done = 0
    project = new_project(library, name); data = project / "data"; made = []
    try:
        for scan, files, prop in plans:
            side = _side_name(data, _created(scan)); temp = data / (".copying-" + side)
            (temp / "cache").mkdir(parents=True); (temp / "param").mkdir()
            for a, b in files:
                shutil.copyfile(a, temp / b); done += os.path.getsize(a); notify(done, total, side)
            _fit_calibration(temp / "param" / "Pl.bin", prop["scan_param"])
            prop["guid"] = side
            (temp / "property.rvproj").write_text(json.dumps(prop, indent=4))
            os.replace(temp, data / side); made.append(side)
    except BaseException:
        shutil.rmtree(project, ignore_errors=True); raise
    note_history(project, action="imported", sides=made, source="RevoScan 6")
    return project
