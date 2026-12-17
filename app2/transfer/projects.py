# SPDX-License-Identifier: AGPL-3.0-or-later
"""Import complete scanner projects from USB storage or a Wi-Fi receive folder.

The same inventory and copy path serves both transports. Device files are read
only; a project becomes visible in the PC library after every file is verified.
"""
import argparse
import json
import os
from pathlib import Path
import shutil
import signal
import sys
import tempfile
import time
import threading

from app2.transfer.captures import emit, mount_device, unmount_device
from scanner.adopt_device_scan import adopt_project, is_models_only


def _safe_name(name):
    if not isinstance(name, str) or not name or name in ('.', '..') or '/' in name or '\\' in name or ':' in name:
        raise ValueError('Invalid project name.')
    return name


def local_name(name):
    """The folder name on this PC for a scanner project. The MIRACO puts a lowercase "project" in front of a name typed on
    it ("judo trophy" is stored as "projectjudo trophy"), so that prefix goes (issue #2, 2026-12-09). Its own names
    ("Project12082026...", capital P) are kept as they are."""
    short = name[7:].strip() if name.startswith('project') and len(name) > 7 else name
    # "project.." must not become "..": anything that is not a plain folder name keeps the scanner's own name
    try: _safe_name(short)
    except ValueError: return name
    return name if short.startswith('.') else short


def library_folder(library, name):
    """Where a scanner project lives in the library: the name without the prefix, or the old prefixed name for a copy
    imported before that change."""
    for n in (local_name(name), name):
        if os.path.lexists(Path(library) / n): return Path(library) / n
    return Path(library) / local_name(name)


def side_frames(side):
    """Frames the scanner saved for this side: its own count (property.rvproj vf_count), else the frame files in cache/.
    None when neither says."""
    side = Path(side)
    try: n = json.loads((side / 'property.rvproj').read_text()).get('vf_count')
    except (OSError, ValueError, AttributeError): n = None
    if n is not None:
        try: return int(n)
        except (TypeError, ValueError): pass
    try: return sum(1 for f in (side / 'cache').iterdir() if f.suffix in ('.dph', '.dataset')) or 0
    except OSError: return None


def side_is_empty(side):
    """A scan start that saved nothing (no frames, no preview, no model). The scanner keeps these: 63 of 66 sides
    in one of the user's projects (2026-12-10). They are left out of the pictures and the import."""
    side = Path(side)
    if (side / 'preview.png').is_file(): return False
    try:
        if any(f.suffix.lower() == '.ply' for f in side.iterdir()): return False
    except OSError: return False
    return not side_frames(side)


MODELS_ONLY_MARK = '.pointyoink-models-only'      # a project imported without its raw frames: view and export, no rebuild


def _files(project, models_only=False):
    """Walk without following links, and reject files that could escape the project. models_only: leave out the raw
    frame folders (data/<side>/cache) without walking them: over USB each of those thousands of files costs a second."""
    found = []
    for folder, dirs, files in os.walk(project, followlinks=False):
        if models_only: dirs[:] = [d for d in dirs if d != 'cache']
        dirs.sort(); files.sort()
        for name in dirs + files:
            path = Path(folder) / name
            if path.is_symlink(): raise ValueError('Project contains a link: ' + str(path.relative_to(project)))
        for name in files:
            path = Path(folder) / name
            if not path.is_file(): raise ValueError('Project contains an unsupported file.')
            found.append((path.relative_to(project), path.stat().st_size))
            if len(found) > 200000: raise ValueError('Project contains too many files.')
    return found


def _model_counts(project):
    """(meshes, point clouds) the scanner finished for this project, from its <name>.revo index (a small JSON file, read
    in one go; the meshes themselves sit at data/<side>/fuse_mesh.ply, too deep to look for cheaply over USB)."""
    try:
        with open(project / (project.name + '.revo'), encoding='utf8') as f: index = json.load(f)
        return int(index.get('model_mesh_count') or 0), int(index.get('model_pointcloud_count') or 0)
    except (OSError, ValueError, TypeError, AttributeError): pass
    n = 0                                     # no index (a PC-made project): .ply files at the top and in each side folder
    for d in [project] + [p for p in (project / 'data').iterdir() if p.is_dir() and not p.is_symlink()]:
        try: n += sum(1 for f in d.iterdir() if f.suffix.lower() == '.ply' and f.is_file())
        except OSError: continue
    return n, 0


def list_projects(root, dest=None):
    """dest: the PC library; each row then says whether a project of that name is already in it (exists). Yields one
    row per project as it is read, and never walks every file: over USB File Transfer each file lookup is slow and a
    full walk of every project outlasted the app's no-progress timeout. Size and file count come with the import, which
    checks every file anyway (size None here)."""
    root = Path(root).expanduser().resolve(strict=True)
    library = Path(dest).expanduser().resolve() if dest else None
    source = root / 'Projects' if (root / 'Projects').is_dir() else root
    if source.is_symlink(): raise ValueError('The Projects folder is a link.')
    for project in sorted(source.iterdir(), key=lambda p: p.name.lower()):
        if project.is_symlink() or not project.is_dir() or not (project / 'data').is_dir(): continue
        sides = [p for p in (project / 'data').iterdir() if p.is_dir() and not p.is_symlink()]; counts = _model_counts(project)
        yield dict(name=project.name, sides=len(sides), files=None, size=None, mesh=sum(counts) > 0, meshes=counts[0],
                   modified=project.stat().st_mtime, exists=bool(library and os.path.lexists(library_folder(library, project.name))))


def _cache_path():
    """Sizes already read off the scanner, next to the app's config (POINTYOINK_CONFIG), so tests never touch the real one."""
    config = Path(os.environ.get('POINTYOINK_CONFIG') or Path.home() / '.config/pointyoink/config.json')
    return config.parent / 'device-sizes.json'


def _load_cache():
    try: return json.loads(_cache_path().read_text())
    except (OSError, ValueError): return {}


def _save_cache(cache):
    p = _cache_path(); p.parent.mkdir(parents=True, exist_ok=True); tmp = p.with_suffix('.tmp')
    tmp.write_text(json.dumps(cache)); tmp.replace(p)


def _stamp(project):
    """What changes when the project changes on the scanner: the .revo index's edit time and the side folders."""
    try:
        with open(project / (project.name + '.revo'), encoding='utf8') as f: edit = json.load(f).get('edit_time')
    except (OSError, ValueError, AttributeError): edit = None
    try: sides = sorted(d.name for d in (project / 'data').iterdir() if d.is_dir())
    except OSError: sides = []
    return '%s|%s' % (edit, ','.join(sides))


BAD_FILE_BYTES = 2 << 30          # no single scan file is this big; the MTP index can report garbage sizes


def project_sizes(root, notify=emit, every=400):
    """After the list: each project's size as models only (everything but data/<side>/cache, the raw frames) and in full,
    plus its file count. Over USB File Transfer each file costs about a second to copy, so the count gives the time.
    Reports every `every` files (size events with done=False) so a big project never looks stuck."""
    root = Path(root).expanduser().resolve(strict=True)
    source = root / 'Projects' if (root / 'Projects').is_dir() else root
    projects = [p for p in source.iterdir() if not p.is_symlink() and p.is_dir() and (p / 'data').is_dir()]
    sides = {p: sum(1 for d in (p / 'data').iterdir() if d.is_dir()) for p in projects}
    cache = _load_cache(); todo = []
    for project in sorted(projects, key=lambda p: (sides[p], p.name.lower())):     # fewest sides first: most rows fill fast
        stamp = _stamp(project); hit = cache.get(project.name)
        # a remembered size of 0 files is never trusted: it was written when the scanner had stopped answering (the walk
        # skips what it cannot read), and from then on real projects showed "0 B" (user 2026-12-10: "0b but there are a few?")
        if hit and hit.get('stamp') == stamp and hit.get('files'):   # unchanged since last read: shown at once, no walk over USB
            notify('size', name=project.name, models=hit['models'], full=hit['full'], files=hit['files'], mfiles=hit.get('mfiles'), bad=hit.get('bad', 0),
                   done=True, cached=True, state='seen', first_seen=hit.get('first_seen'))
        else:      # a remembered zero with the same stamp is a bad read, not a change: it said "Changed on scanner" on every such row
            state = 'new' if not hit else 'seen' if hit.get('stamp') == stamp else 'changed'
            todo.append((project, stamp, state, (hit or {}).get('first_seen') or time.time()))
    for project, stamp, state, first_seen in todo:
        models = full = files = bad = mfiles = 0
        for folder, dirs, names in os.walk(project, followlinks=False):
            dirs[:] = [d for d in dirs if not (Path(folder) / d).is_symlink()]
            raw = 'cache' in Path(folder).relative_to(project).parts
            for name in names:
                try: n = (Path(folder) / name).stat(follow_symlinks=False).st_size
                except OSError: continue
                if n > BAD_FILE_BYTES: bad += 1; continue        # the scanner's index sometimes holds a garbage size (seen: one frame at 129 TB)
                full += n; files += 1
                if not raw: models += n; mfiles += 1
                if files % every == 0: notify('size', name=project.name, models=models, full=full, files=files, mfiles=mfiles, bad=bad, done=False, state=state, first_seen=first_seen)
        notify('size', name=project.name, models=models, full=full, files=files, mfiles=mfiles, bad=bad, done=True, state=state, first_seen=first_seen)
        if files: cache[project.name] = dict(stamp=stamp, models=models, full=full, files=files, mfiles=mfiles, bad=bad, first_seen=first_seen); _save_cache(cache)


def import_projects(root, dest, names, notify=emit, chunk_size=1024*1024, existing='skip', what=None, sides=None):
    """existing: what to do when the library already has a project of that name. 'skip' leaves it and says so
    ('exists' event); 'copy' imports another copy as "Name (1)". what: {name: 'models' | 'full'} (default full); models
    copies the finished meshes, previews and index without the raw frames and marks the project models-only.
    sides: {name: [side folder names]} imports only those sides of that project. When the library already has the
    project, they are added to it (sides it already has are left alone) instead of being skipped."""
    if existing not in ('skip', 'copy'): raise ValueError('existing must be skip or copy')
    root = Path(root).expanduser().resolve(strict=True)
    source = root / 'Projects' if (root / 'Projects').is_dir() else root
    dest = Path(dest).expanduser().resolve()
    if dest == root or dest.is_relative_to(root): raise ValueError('Choose a PC project library outside scanner storage.')
    if not names or len(names) > 100 or len(names) != len(set(names)): raise ValueError('Select 1 to 100 distinct projects.')
    dest.mkdir(parents=True, exist_ok=True)
    for name in names:
        _safe_name(name)
        project = source / name
        if project.is_symlink() or not project.is_dir() or not (project / 'data').is_dir():
            raise ValueError('Project is unavailable: ' + name)
        only = set((sides or {}).get(name) or ())
        for side_name in only: _safe_name(side_name)
        add_to = library_folder(dest, name) if only and (library_folder(dest, name) / 'data').is_dir() else None
        if add_to is not None:
            only -= {d.name for d in (add_to / 'data').iterdir()}
            if not only: notify('exists', name=name, path=str(add_to)); continue
        models_only = (what or {}).get(name) == 'models'
        # a full import of a project the PC only has as finished models: bring the frames into that copy
        fill = library_folder(dest, name) if (add_to is None and not models_only and not only
                                              and is_models_only(library_folder(dest, name))
                                              and (library_folder(dest, name) / 'data').is_dir()) else None
        if add_to is None and fill is None and existing == 'skip' and os.path.lexists(library_folder(dest, name)):
            notify('exists', name=name, path=str(library_folder(dest, name))); continue
        files = _files(project, models_only)
        all_sides = [d for d in (project / 'data').iterdir() if d.is_dir() and not d.is_symlink()]
        if only:
            all_sides = [d for d in all_sides if d.name in only]
            if not all_sides: raise ValueError('Those sides are no longer on the scanner: ' + name)
            files = [f for f in files if not (len(f[0].parts) > 1 and f[0].parts[0] == 'data') or (len(f[0].parts) > 2 and f[0].parts[1] in only)]
        empty = {d.name for d in all_sides if side_is_empty(d)}
        if all_sides and len(empty) == len(all_sides):
            notify('allempty', name=name); continue
        if empty:
            files = [f for f in files if not (len(f[0].parts) > 1 and f[0].parts[0] == 'data' and f[0].parts[1] in empty)]
            notify('empty', name=name, count=len(empty))
        bad = [rel for rel, size in files if size > BAD_FILE_BYTES]        # garbage sizes in the scanner's index: skip, say so
        if bad: notify('badfiles', name=name, files=[str(r) for r in bad][:20], count=len(bad)); files = [f for f in files if f[1] <= BAD_FILE_BYTES]
        total = sum(size for _, size in files); copied = 0
        staging = Path(tempfile.mkdtemp(prefix='.pointyoink-import-', dir=dest))
        started = time.monotonic()
        try:
            for rel, size in files:
                origin = project / rel; target = staging / rel
                target.parent.mkdir(parents=True, exist_ok=True)
                with origin.open('rb') as input_file, target.open('wb') as output_file:
                    count = 0
                    while True:
                        block = input_file.read(chunk_size)
                        if not block: break
                        output_file.write(block); count += len(block); copied += len(block)
                        notify('progress', name=name, bytes=copied, total=total,
                               rate=round(copied/max(time.monotonic()-started, .01)))
                    output_file.flush(); os.fsync(output_file.fileno())
                if count != size or origin.stat().st_size != size:
                    raise ValueError('A scanner file changed during transfer: ' + str(rel))
                shutil.copystat(origin, target, follow_symlinks=False)
            if not (staging / 'data').is_dir(): raise ValueError('Project has no scan data.')
            if models_only: (staging / MODELS_ONLY_MARK).write_text('Imported without raw frames: finished models only.\n')
            prepared = adopt_project(staging) if not models_only and fill is None else None
            if fill is not None:                 # only what the models-only copy lacks: frames, and sides it never got
                for origin in sorted(staging.rglob('*')):
                    target = fill / origin.relative_to(staging)
                    if origin.is_file() and not origin.is_symlink() and not os.path.lexists(target):
                        target.parent.mkdir(parents=True, exist_ok=True); origin.rename(target)
                (fill / MODELS_ONLY_MARK).unlink(missing_ok=True)
                prepared = adopt_project(fill); candidate = fill
            elif add_to is not None:               # picked sides into the project already on the PC: one side folder at a time
                for side_dir in sorted((staging / 'data').iterdir()):
                    if side_dir.is_dir() and not (add_to / 'data' / side_dir.name).exists():
                        side_dir.rename(add_to / 'data' / side_dir.name)
                candidate = add_to
            else:
                local = local_name(name); candidate = dest / local; index = 1
                while os.path.lexists(candidate):
                    candidate = dest / f'{local} ({index})'; index += 1
                staging.rename(candidate)
            notify('saved', name=name, path=str(candidate), bytes=copied, prepared=prepared)
        finally:
            if staging.exists(): shutil.rmtree(staging)


def receive_wifi(dest, notify=emit, sessions=None):
    """Receive projects over Wi-Fi until stopped: after each transfer ends, listen again with the same code, so the
    scanner can send the next project without a new code (user 2026-12-13: the receiver turned off after one project)."""
    from wifi import Receiver
    dest = Path(dest).expanduser().resolve(); dest.mkdir(parents=True, exist_ok=True)
    class ProjectReceiver(Receiver):
        def __init__(self,*args,**kwargs):
            super().__init__(*args,**kwargs);self._transfer=threading.local()
        @property
        def current_file(self): return getattr(self._transfer,'path','')
        def _file(self,h,body):
            rel=str(h.get('path','')).replace('\\','/').strip('/')
            valid=rel and '..' not in rel.split('/') and not os.path.isabs(rel)
            if valid: self._transfer.path=rel
            super()._file(h,body)
            if not valid or not self._on or not (Path(self.stage)/rel).is_file(): return
            from app2.transfer.incoming import file_identity
            name,scan=file_identity(rel)
            if not name: return
            notify('received_file',name=name,scan=scan,relpath=rel,stage=self.stage,
                   file_bytes=(Path(self.stage)/rel).stat().st_size)
    code = None; count = 0
    while sessions is None or count < sessions:
        finished = threading.Event()
        def event(kind, info, finished=finished):
            if kind=='progress': info=dict(info,relpath=receiver.current_file)
            notify(kind,**info,stage=receiver.stage)
            if kind == 'done': finished.set()
        receiver = ProjectReceiver(str(dest), on_event=event) if code is None else ProjectReceiver(str(dest), code=code, on_event=event)
        receiver.start(); code = receiver.code; count += 1
        notify('listening', code=receiver.code, ip=receiver.ip, stage=receiver.stage)
        try:
            while not finished.wait(.2): pass
        finally:
            receiver.stop()


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('command', choices=['mount', 'unmount', 'list', 'sizes', 'import', 'wifi'])
    parser.add_argument('--root'); parser.add_argument('--dest'); parser.add_argument('--mountpoint'); parser.add_argument('--token')
    parser.add_argument('--names-json', default='[]')
    parser.add_argument('--existing', choices=['skip', 'copy'], default='skip')
    parser.add_argument('--what-json', default='{}')
    parser.add_argument('--sides-json', default='{}')
    args = parser.parse_args()
    signal.signal(signal.SIGTERM, lambda *_: (_ for _ in ()).throw(KeyboardInterrupt()))
    try:
        if args.command == 'mount': mount_device(args.mountpoint)
        elif args.command == 'unmount': unmount_device(args.mountpoint, args.token)
        elif args.command == 'list':
            for row in list_projects(args.root, args.dest): emit('project', **row)
        elif args.command == 'sizes': project_sizes(args.root)
        elif args.command == 'import':
            names = json.loads(args.names_json)
            if not isinstance(names, list) or not all(isinstance(n, str) for n in names): raise ValueError('Select projects to import.')
            import_projects(args.root, args.dest, names, existing=args.existing, what=json.loads(args.what_json), sides=json.loads(args.sides_json))
        elif args.command == 'wifi': receive_wifi(args.dest)
        emit('complete'); return 0
    except KeyboardInterrupt:
        emit('cancelled'); return 2
    except Exception as exc:
        emit('error', message=str(exc)); return 1


if __name__ == '__main__': sys.exit(main())
