# SPDX-License-Identifier: AGPL-3.0-or-later
"""The desktop's own MTP mount of the scanner is released before USB import (only the Revopoint one)."""
from types import SimpleNamespace
from app2.transfer import captures


def test_only_the_scanner_mount_is_released(monkeypatch):
    monkeypatch.setattr('shutil.which', lambda name: '/usr/bin/gio')
    calls = []
    listing = ("Drive(0): Samsung SSD\n"
               "Mount(0): MIRACO -> mtp://Revopoint_MIRACO_A1B2/\n"
               "Mount(1): Phone -> mtp://SAMSUNG_Android_XYZ/\n")
    def run(cmd, **kw):
        calls.append(cmd)
        return SimpleNamespace(stdout=listing if cmd[:3] == ['gio', 'mount', '-l'] else '', returncode=0)
    assert captures.release_desktop_mount(run) == ['mtp://Revopoint_MIRACO_A1B2/']
    assert ['gio', 'mount', '-u', 'mtp://SAMSUNG_Android_XYZ/'] not in calls


def test_no_gio_does_nothing(monkeypatch):
    monkeypatch.setattr('shutil.which', lambda name: None)
    assert captures.release_desktop_mount(lambda *a, **k: 1 / 0) == []


def test_the_name_the_miraco_really_gives_is_released(monkeypatch):
    """It shows up as "Chishine3d REVO_PRODUCT", with no Revopoint or MIRACO in the line (user 2026-12-10: Connect USB failed)."""
    monkeypatch.setattr('shutil.which', lambda name: '/usr/bin/gio')
    listing = ("  Mount(0): REVO PRODUCT -> mtp://Chishine3d_REVO_PRODUCT_X1/\n"
               "Mount(1): Phone -> mtp://SAMSUNG_Android_XYZ/\n")
    run = lambda cmd, **kw: SimpleNamespace(stdout=listing if cmd[:3] == ['gio', 'mount', '-l'] else '', returncode=0)
    assert captures.release_desktop_mount(run) == ['mtp://Chishine3d_REVO_PRODUCT_X1/']


def test_the_desktops_own_view_of_the_scanner_is_found(tmp_path):
    """When the desktop keeps taking the scanner back, the app reads it through the desktop's mount (user 2026-12-10)."""
    (tmp_path / 'mtp:host=SAMSUNG_Android_XYZ' / 'Internal shared storage').mkdir(parents=True)
    assert captures.desktop_mount(wait=0, base=str(tmp_path)) is None
    mine = tmp_path / 'mtp:host=Chishine3d_REVO_PRODUCT_X1'; (mine / 'Internal shared storage').mkdir(parents=True)
    assert captures.desktop_mount(wait=0, base=str(tmp_path)) == str(mine)
    assert captures.desktop_mount(wait=0, base=str(tmp_path / 'none')) is None
