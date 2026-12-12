# SPDX-License-Identifier: AGPL-3.0-or-later
"""Explicit distance calibrations from scanner exports, with saved provenance.

A distance preset cannot identify physical optics. Far needs an explicitly
selected export; neither focal length nor an undocumented index selects it.
"""
from pathlib import Path
import hashlib
import os
import json
import shutil
import struct
import numpy as np


class CalibrationUnavailable(ValueError):
    pass


SCAN_DEVICE = {'0': 'far', '1': 'near'}       # MIRACO property.rvproj scan_device. 1 = Near: zoomed (focal ~1143), close up. 0 = Far: wide (focal ~749), Excellent at ~41-48 cm. The scanner's mode button shows the mode it is IN (tapping 'Far' says 'Switching to Near Mode'; user's photos 2026-11-29)

def load(folder, mode, size=(800, 600), model='miraco'):
    """model: whose camera_profiles.json entry gives the working distance ('range' has one camera, used as 'far')."""
    if mode not in ('near', 'far'):
        raise CalibrationUnavailable('Choose Up close or Distance scan calibration.')
    folder = Path(folder)
    try:
        raw = (folder / 'Pl.bin').read_bytes()
        cw, ch = struct.unpack_from('<HH', raw)
        matrix = np.asarray(struct.unpack_from('<9f', raw, 4)).reshape(3, 3)
    except (OSError, struct.error):
        raise CalibrationUnavailable('Distance scan camera not set up: scan anything in Far mode on the scanner, then import it (Settings, Camera setup).' if mode == 'far'
                                     else 'Camera calibration is unavailable.') from None
    if len(raw) != 40 or min(cw, ch) <= 0 or not np.isfinite(matrix).all() or min(matrix[0, 0], matrix[1, 1]) <= 0:
        raise CalibrationUnavailable('The calibration file is invalid. Choose a scanner export.')
    width, height = size
    if min(width, height) <= 0:
        raise CalibrationUnavailable('The depth frame size is unknown.')
    intrinsic = (matrix[0, 0] * width / cw, matrix[1, 1] * height / ch,
                 matrix[0, 2] * width / cw, matrix[1, 2] * height / ch)
    try:
        prop = json.loads((folder.parent / 'property.rvproj').read_text())
    except (OSError, ValueError):
        prop = {}
    # A MIRACO says in property.rvproj which camera made the scan (SCAN_DEVICE). Frames read with the other camera's
    # lens come out 0.65x or 1.5x their size and the overlay misses the part (2026-11-29), so a scan from the wrong
    # camera is refused.
    device = str(prop.get('scan_device', '')).strip()
    camera = SCAN_DEVICE.get(device) if model == 'miraco' else None
    if camera is not None and camera != mode:
        raise CalibrationUnavailable('This scan was made with the %s camera (%s on the scanner). Pick a scan made in %s mode.'
                                     % ({'near': 'near', 'far': 'far'}[camera], {'near': 'Near', 'far': 'Far'}[camera],
                                        {'near': 'Near', 'far': 'Far'}[mode]))
    source = dict(kind='selected scanner export', declared_mode=mode,
                  source_side=prop.get('guid', folder.parent.name),
                  calibration_sha256=hashlib.sha256(raw).hexdigest(),
                  calibration_size=[cw, ch], depth_size=list(size),
                  hardware_mode_verified=camera == mode)
    profile=json.loads(Path(__file__).with_name('camera_profiles.json').read_text())[model]
    scan=profile.get('scan',{})
    working=profile.get('working_distance_mm',{}).get(mode) or [scan['near'],scan['far']]
    source['working_distance_mm']=working
    source['working_distance_source']=profile['source']
    if model!='miraco':source['scanner']=model
    serial = prop.get('scan_param', {}).get('scanner_sn')
    if serial:
        source['scanner_identity_sha256'] = hashlib.sha256(str(serial).encode()).hexdigest()
    saved = folder / 'calibration-source.json'
    if saved.exists():
        try:
            provenance = json.loads(saved.read_text())
        except (OSError, ValueError):
            raise CalibrationUnavailable('Calibration source information is invalid.') from None
        if provenance.get('declared_mode') != mode or provenance.get('calibration_sha256') != source['calibration_sha256']:
            raise CalibrationUnavailable('Calibration source does not match this mode or file.')
        source.update(provenance)
        source['depth_size'] = list(size)
    source['working_distance_mm']=working
    source['working_distance_source']=profile['source']
    source['distance_support_kind']='saved-frame observations, not optical limits'
    return dict(folder=str(folder), intrinsics=tuple(float(x) for x in intrinsic), source=source)


def copy_parameters(calibration, target):
    """Copy the complete selected camera bundle, not just its depth intrinsics."""
    origin, target = Path(calibration['folder']), Path(target)
    if origin.resolve() == target.resolve():
        return
    files = list(origin.iterdir())
    if any(file.is_symlink() for file in files):
        raise CalibrationUnavailable('Calibration contains a link.')
    snapshot={file.name:file.read_bytes() for file in files if file.is_file() and file.suffix=='.bin'}
    if hashlib.sha256(snapshot.get('Pl.bin',b'')).hexdigest()!=calibration['source']['calibration_sha256']:
        raise CalibrationUnavailable('The calibration changed while it was being copied.')
    target.mkdir(parents=True, exist_ok=True)
    for old in target.glob('*.bin'):
        old.unlink()
    for name,content in snapshot.items():
        (target/name).write_bytes(content)
    (target / 'calibration-source.json').write_text(json.dumps(calibration['source'], indent=2) + '\n')


def store(folder, config_folder, mode, size=(800, 600)):
    selected = load(folder, mode, size)
    seen = lens(folder)                 # the wrong camera's files gave models 0.65x or 1.5x their size; a scan made from the app does not say
    if seen is not None and seen != mode:
        raise CalibrationUnavailable('These are the %s camera\'s files. Pick a scan made in %s mode on the scanner.'
                                     % ({'near': 'Up close', 'far': 'Distance scan'}[seen], {'near': 'Near', 'far': 'Far'}[mode]))
    target = Path(config_folder) / 'calibrations' / mode / 'param'
    copy_parameters(selected, target)
    return load(target, mode, size)


def lens(folder):
    """'near' or 'far' for a MIRACO param folder, told by the lens itself, or None when it cannot be read. The two
    cameras differ plainly (focal about 1143 near, 749 far, for an 800 wide picture). What a project says it was is not
    used: sides scanned from the app carry the mode picked in the app, and some say near over the far camera's files."""
    try:
        raw = (Path(folder) / 'Pl.bin').read_bytes(); cw, ch = struct.unpack_from('<HH', raw); fx = struct.unpack_from('<f', raw, 4)[0]
    except (OSError, struct.error): return None
    if len(raw) != 40 or cw <= 0 or not np.isfinite(fx) or fx <= 0: return None
    if (cw, ch) != (800, 600): return None                                     # another scanner's picture (a RANGE is 640 x 400)
    return 'far' if fx < 950. else 'near'


def find_in_projects(projects_dir, mode, size=(800, 600), model='miraco', most=400):
    """The param folder of a scan in projects_dir made with this camera (near or far, told by lens()), newest project
    first, or None. Camera setup says "each import brings its camera's files", and nothing did: with Far scans in
    the projects folder, Distance scan still said "not set up" (user, 2026-12-07)."""
    if not projects_dir: return None
    try: names = sorted(os.listdir(projects_dir), reverse=True)
    except (OSError, TypeError): return None
    seen = 0
    for name in names:
        data = os.path.join(projects_dir, name, 'data')
        try: sides = sorted(os.listdir(data), reverse=True)
        except OSError: continue
        for side in sides:
            folder = os.path.join(data, side, 'param'); seen += 1
            if seen > most: return None
            if lens(folder) != mode: continue
            try: load(folder, mode, size, model)
            except (CalibrationUnavailable, OSError, ValueError, KeyError): continue
            return folder
    return None


def store_from_scanner(projects_dir, config_folder, size=(800, 600), most=150, only=None):
    """Copy the Near and the Far camera's files out of a scanner's Projects folder (over USB) into the settings folder,
    newest scan first, reading only each side's small param folder. Returns {'near': folder or None, 'far': ...}.
    Importing a whole project just for these took minutes and people did not know which one to pick (user 2026-12-10:
    "would be nice to have a import calibration somewhere here")."""
    import re
    def when(name):
        m = re.fullmatch(r'Project(\d{2})(\d{2})(\d{4})(\d{6})', name)
        return (m.group(3) + m.group(1) + m.group(2) + m.group(4)) if m else ''
    got = {'near': None, 'far': None}
    try: names = sorted(os.listdir(projects_dir), key=lambda n: (when(n), n), reverse=True)
    except (OSError, TypeError): return got
    if only: names = [n for n in names if n == only]         # right-click one project: just that one's
    seen = 0
    for name in names:
        data = os.path.join(projects_dir, name, 'data')
        try: sides = sorted(os.listdir(data), reverse=True)
        except OSError: continue
        for side in sides:
            folder = os.path.join(data, side, 'param'); seen += 1
            if seen > most or all(got.values()): return got
            mode = lens(folder)
            if mode is None or got[mode]: continue
            try: got[mode] = store(folder, config_folder, mode, size)['folder']
            except (CalibrationUnavailable, OSError, ValueError, KeyError): continue
    return got


def store_far(folder, config_folder, size=(800, 600)):
    return store(folder, config_folder, 'far', size)
