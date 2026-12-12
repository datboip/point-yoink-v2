# SPDX-License-Identifier: AGPL-3.0-or-later
"""A camera that was never set up takes its files from a scan in the projects folder (2026-12-07: Distance scan said "not
set up" with Far scans sitting in the projects folder; Camera setup says each import brings its camera's files). Near and
far are told by the lens, not by what a project says: sides scanned from the app carry the mode picked in the app."""
import json, os, struct
from types import SimpleNamespace as NS
from app2.scan import calibration as C
from app2.scan import settings


def param(root, project, side, fx, size=(800, 600), prop=None):
    folder = root / project / 'data' / side / 'param'; folder.mkdir(parents=True)
    (folder / 'Pl.bin').write_bytes(struct.pack('<HH9f', size[0], size[1], fx, 0, size[0] / 2, 0, fx, size[1] / 2, 0, 0, 1))
    (folder / 'Prgb.bin').write_bytes(b'rgb')
    if prop is not None: (folder.parent / 'property.rvproj').write_text(json.dumps(prop))
    return str(folder)


def test_lens_tells_the_two_cameras_apart(tmp_path):
    assert C.lens(param(tmp_path, 'A', '1', 1143.0)) == 'near' and C.lens(param(tmp_path, 'B', '1', 748.7)) == 'far'
    assert C.lens(param(tmp_path, 'R', '1', 617.3, (640, 400))) is None and C.lens(str(tmp_path / 'none')) is None


def test_the_newest_scan_with_that_lens_is_found_whatever_it_says_it_was(tmp_path):
    param(tmp_path, 'ProjectLive1', 's1', 1143.0); far = param(tmp_path, 'ProjectLive2', 's1', 748.7)
    param(tmp_path, 'ProjectLive3', 's1', 748.7, prop=dict(scan_device='1'))            # the scanner says near: refused for far
    param(tmp_path, 'ProjectLive4', 's1', 617.3, (640, 400))                              # a RANGE project
    assert C.find_in_projects(str(tmp_path), 'far') == far
    assert C.find_in_projects(str(tmp_path), 'near').startswith(str(tmp_path / 'ProjectLive1'))
    assert C.find_in_projects(str(tmp_path / 'missing'), 'far') is None and C.find_in_projects(None, 'far') is None


def test_the_session_copies_them_into_the_settings_folder_and_remembers(tmp_path, monkeypatch):
    from app2.scan.session import ScanSession
    monkeypatch.setenv('POINTYOINK_CONFIG', str(tmp_path / 'cfg' / 'config.json'))
    far = param(tmp_path / 'scans', 'ProjectLive2', 's1', 748.7); said = []
    s = NS(cfg=NS(model='miraco', projects_dir=str(tmp_path / 'scans'), w=800, h=600), _log=said.append)
    got = ScanSession._calibration_from_projects(s, 'far')
    kept = tmp_path / 'cfg' / 'calibrations' / 'far' / 'param'
    assert got is not None and os.path.samefile(got['folder'], kept) and (kept / 'Pl.bin').read_bytes() == open(os.path.join(far, 'Pl.bin'), 'rb').read()
    assert settings.load().get('far_param') == str(kept) and s.cfg.far_param == str(kept) and 'ProjectLive2' in said[0]
    assert ScanSession._calibration_from_projects(s, 'near') is None                    # no near scan there: nothing is made up
    s.cfg.model = 'range'; assert ScanSession._calibration_from_projects(s, 'far') is None


def test_the_other_cameras_files_are_refused_when_chosen_by_hand(tmp_path):
    import pytest
    near = param(tmp_path, 'ProjectLive1', 's1', 1143.0)
    with pytest.raises(C.CalibrationUnavailable, match='Up close camera'): C.store(near, str(tmp_path / 'cfg'), 'far')
    assert C.store(near, str(tmp_path / 'cfg'), 'near')['folder']


def test_get_camera_files_takes_one_of_each_camera_newest_first(tmp_path):
    """Import page, Get camera files: only the param folders are read, the newest scan of each camera wins."""
    from app2.scan.calibration import store_from_scanner
    dev = tmp_path / 'Projects'
    param(dev, 'Project11082026174415', 's1', 1143.0); newest_near = param(dev, 'Project12092026101010', 's1', 1150.0)
    far = param(dev, 'Project12102026010504', 's1', 749.0); param(dev, 'Project12202023025621', 's1', 760.0)     # 2023: old, though its name sorts last
    got = store_from_scanner(str(dev), tmp_path / 'cfg')
    assert got['near'] and got['far']
    assert open(os.path.join(got['far'], 'Pl.bin'), 'rb').read() == open(os.path.join(far, 'Pl.bin'), 'rb').read()
    assert open(os.path.join(got['near'], 'Pl.bin'), 'rb').read() == open(os.path.join(newest_near, 'Pl.bin'), 'rb').read()


def test_get_camera_files_says_which_camera_is_missing(tmp_path):
    from app2.scan.calibration import store_from_scanner
    dev = tmp_path / 'Projects'; param(dev, 'Project11082026174415', 's1', 1143.0)
    got = store_from_scanner(str(dev), tmp_path / 'cfg')
    assert got['near'] and got['far'] is None and store_from_scanner(str(tmp_path / 'none'), tmp_path / 'cfg') == {'near': None, 'far': None}
    param(dev, 'Project12102026010504', 's1', 749.0)
    assert store_from_scanner(str(dev), tmp_path / 'cfg2', only='Project12102026010504')['near'] is None       # only that project is read
