# SPDX-License-Identifier: AGPL-3.0-or-later
"""Organize sides across projects (user 2026-12-10): copy or move scanned sides from any PC projects into a new project
or an existing one. A side is one self-contained folder, data/<stamp>/ (its frames, poses, calibration copy, pictures),
so a side moves by copying that folder. Only sides the build can use (a cache/pointyoink_track.json) are offered.

Safety: every side is copied into a hidden folder in the target's data/ first and renamed into place when complete, so
a crash never leaves half a side the build would read. A move deletes the originals only after every copy is in place.
The scanner's own projects are never touched: this works on the PC library only."""
import json
import os
import shutil
import time
from pathlib import Path

from app2.scan import fmt

HISTORY = ".pointyoink-history.jsonl"     # one JSON line per change to the project's sides, oldest first


def note_history(project, **entry):
    """Add one line to the project's own history (it travels with the project folder). Never raises."""
    import datetime
    entry = dict(time=datetime.datetime.now().isoformat(timespec="seconds"), **entry)
    try:
        with open(Path(project) / HISTORY, "a", encoding="utf8") as f: f.write(json.dumps(entry) + "\n")
    except OSError: pass
    return entry


def read_history(project):
    out = []
    try:
        for line in (Path(project) / HISTORY).read_text(encoding="utf8").splitlines():
            try: out.append(json.loads(line))
            except ValueError: pass
    except OSError: pass
    return out


PICTURES = ("thumb_model.png", "preview.png", "thumb_rgb.jpg")      # best first: the side's model, the scanner's, the color camera


def side_rows(project):
    """Every side folder of one project, in side order: {name, path, no, frames, picture, usable, why, bytes}."""
    data = Path(project) / "data"
    try: names = sorted(p.name for p in data.iterdir() if p.is_dir() and not p.is_symlink() and not p.name.startswith("."))
    except OSError: return []
    rows = []; no = 0
    for name in names:
        side = data / name; track = side / "cache" / fmt.TRACK_JSON
        usable = track.is_file()
        if usable: no += 1
        frames = None
        if usable:
            try: frames = int(json.loads(track.read_text()).get("frames") or 0)
            except (OSError, ValueError, TypeError, AttributeError): frames = None
        picture = next((str(side / p) for p in PICTURES if (side / p).is_file()), None)
        why = "" if usable else ("Prepare this project first" if any((side / "cache").glob("*.dph")) else "Model only, no scan frames")
        rows.append(dict(name=name, path=str(side), no=no if usable else None, frames=frames, picture=picture,
                         usable=usable, why=why))
    return rows


def folder_bytes(path):
    n = 0
    for folder, _dirs, files in os.walk(path, followlinks=False):
        for f in files:
            try: n += os.lstat(os.path.join(folder, f)).st_size
            except OSError: pass
    return n


def _free_name(data, name):
    """The side's own name, or the next free second after it (names are %m%d%Y%H%M%S stamps and set the side order)."""
    if not (data / name).exists(): return name
    try: t = time.mktime(time.strptime(name, "%m%d%Y%H%M%S"))
    except ValueError: t = None
    for k in range(1, 10000):
        cand = time.strftime("%m%d%Y%H%M%S", time.localtime(t + k)) if t is not None else "%s_%d" % (name, k)
        if not (data / cand).exists(): return cand
    raise ValueError("No free side name for " + name)


def new_project(library, name=None):
    """A new, empty ProjectLive<stamp> folder in the library, with its name if one is given."""
    from app2.scan.project import Project
    path = Path(Project.new_path(str(library))); (path / "data").mkdir(parents=True)
    if name and name.strip():
        from app2.project_preview import rename_project
        rename_project(path, name)
    return path


def plan(picks, target, busy=(), sizes=None):
    """Check a copy or move before it starts. picks: side folder paths; target: a project folder (None = a new one).
    busy: project folders that must not be touched (the one open in the app). -> {"bytes", "free", "errors": [...]}"""
    errors = []
    busy = {os.path.realpath(b) for b in busy if b}
    if not picks: errors.append("Tick at least one side.")
    for p in picks:
        side = Path(p); project = side.parent.parent
        if not (side / "cache" / fmt.TRACK_JSON).is_file(): errors.append("%s can't be moved: it has no scan frames PointYoink can build." % side.name)
        if os.path.realpath(project) in busy: errors.append("Close the open project before moving its sides.")
        if target and os.path.realpath(project) == os.path.realpath(target): errors.append("A side is already in that project.")
    if target and os.path.realpath(target) in busy: errors.append("Close the open project before adding sides to it.")
    if target and not (Path(target) / "data").is_dir(): errors.append("That project folder has no data folder.")
    need = sum((sizes or {}).get(p) if (sizes or {}).get(p) is not None else folder_bytes(p) for p in picks)
    where = Path(target) if target else (Path(picks[0]).parent.parent.parent if picks else Path("."))
    try: free = shutil.disk_usage(where).free
    except OSError: free = None
    if free is not None and need > free - (512 << 20): errors.append("Not enough free disk space for the copy.")
    return dict(bytes=need, free=free, errors=sorted(set(errors), key=errors.index))


def copy_sides(picks, target=None, library=None, name=None, move=False, busy=(), notify=lambda *a: None):
    """Copy (or move) the picked side folders into target, or into a new project in library named name.
    notify(done_bytes, total_bytes, side_name) as it goes. -> the target project's folder."""
    check = plan(picks, target, busy)
    if check["errors"]: raise ValueError(check["errors"][0])
    total = check["bytes"]; done = 0
    made = target is None
    dest = Path(target) if target else new_project(library, name)
    data = dest / "data"; placed = []
    try:
        for p in picks:
            src = Path(p); final = data / _free_name(data, src.name)
            temp = data / (".copying-" + final.name)
            if temp.exists(): shutil.rmtree(temp)
            def copy2(a, b):
                nonlocal done
                shutil.copy2(a, b); done += os.lstat(b).st_size; notify(done, total, src.name)
            shutil.copytree(src, temp, symlinks=True, copy_function=copy2)
            os.replace(temp, final); placed.append(final)
        if not (dest / "bed.json").exists():          # the bed the first source project was scanned with, when it had one
            bed = next((Path(p).parent.parent / "bed.json" for p in picks if (Path(p).parent.parent / "bed.json").is_file()), None)
            if bed is not None: shutil.copy2(bed, dest / "bed.json")
    except BaseException:
        for f in placed: shutil.rmtree(f, ignore_errors=True)
        for t in data.glob(".copying-*"): shutil.rmtree(t, ignore_errors=True)
        if made: shutil.rmtree(dest, ignore_errors=True)
        raise
    if move:
        for p in picks: shutil.rmtree(p)
    how = "moved" if move else "copied"; renamed = dict(zip((Path(p).name for p in picks), (f.name for f in placed)))
    by_source = {}
    for p in picks: by_source.setdefault(str(Path(p).parent.parent), []).append(Path(p).name)
    for source, names in by_source.items():
        # folder names only: a project shared as a ZIP must not carry this PC's paths (user name) in its history
        note_history(dest, action=how + " in", sides=[renamed[n] for n in names], source=Path(source).name, source_name=_display(source))
        note_history(source, action=how + " out", sides=names, target=Path(dest).name, target_name=_display(dest))
        print("organize sides: %s %d side(s) %s -> %s" % (how, len(names), source, dest), flush=True)
    return dest


def _display(project):
    from app2.project_preview import project_name
    return project_name(project) or Path(project).name
