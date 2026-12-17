# SPDX-License-Identifier: AGPL-3.0-or-later
"""Test a scanner: a RANGE counts as supported, and --grab picks a known scanner's own depth mode. No hardware is touched."""
import os, tempfile
from pathlib import Path
os.environ.setdefault('POINTYOINK_CONFIG', str(Path(tempfile.mkdtemp()) / 'config.json'))
from app2 import scanner_check as sc

import pytest

RANGE = dict(id='3-2', vendor='2207', product='110c', name='REVO_PRODUCT', maker='Rockchip', serial='X' * 17, classes=['0e', '03'], speed='480')
MIRACO = dict(RANGE, product='0005')
OTHER = dict(RANGE, vendor='1234', product='5678', name='Cam', maker='Acme')
INFO = "Driver Info:\n\tCard type      : Fake cam\nDevice Caps      : 0x04200001\n\tVideo Capture\n\tStreaming\n"


def fmts(*modes):
    text = ""
    for i, (fourcc, sizes) in enumerate(modes):
        text += "\t[%d]: '%s ' (fake)\n" % (i, fourcc) + "".join("\t\tSize: Discrete %s\n" % s for s in sizes)
    return text


def node(*modes): return dict(dev='/fake/video0', formats=sc.formats(fmts(*modes)))


@pytest.fixture
def fake_report(monkeypatch):
    """report(grab_on=True) against fake USB devices and one fake camera node; returns the (fmt, size) each grab asked for."""
    grabs = []
    def setup(devs, fm):
        monkeypatch.setattr(sc, 'usb_devices', lambda root=None: devs)
        monkeypatch.setattr(sc.shutil, 'which', lambda name: '/fake/' + name)
        monkeypatch.setattr(sc.glob, 'glob', lambda pat: ['/fake/video0'])
        monkeypatch.setattr(sc, 'run', lambda argv, timeout=15: INFO if '--info' in argv else fm if '--list-formats-ext' in argv else pytest.fail(argv))
        monkeypatch.setattr(sc, 'grab', lambda dev, fmt, size, frames=3, save=None: grabs.append((fmt, size)) or ['faked'])
        return sc.report(grab_on=True, usb_root='/fake/usb', video_glob='/fake/video*'), grabs
    return setup


def test_range_verdict_says_supported():
    text = " ".join(sc.verdict([RANGE], [node(('Y16', ['640x800']))]))
    assert 'RANGE' in text and 'supports it' in text and 'still learning' not in text
    assert 'supports it' in " ".join(sc.verdict([RANGE], []))


def test_range_is_supported_in_assess_with_and_without_depth():
    depth = dict(fourcc='Y16', kind='16-bit depth', filled_pct=60.0, low=300, median=500, high=900)
    empty = dict(fourcc='Y16', kind='16-bit, first plane empty', filled_pct=0.0)
    assert sc.assess(RANGE, [depth], []) == ('supported', sc._assess(RANGE, [depth], [], {})[1])
    assert 'depth stream works' in sc.assess(RANGE, [depth], [])[1]
    for streams in ([empty], []):
        level, text = sc.assess(RANGE, streams, [])
        assert level == 'supported' and '640x800' in text


def test_miraco_verdicts_unchanged():
    assert 'PointYoink supports it' in sc.verdict([MIRACO], [node(('Y16', ['800x1200']))])[0]
    assert 'Is it in PC mode?' in sc.verdict([MIRACO], [node(('Y16', ['640x800']))])[0]
    assert sc.assess(MIRACO, [], [])[0] == 'supported'


def test_unknown_scanner_keeps_old_grab_rule_and_is_not_supported(fake_report):
    out, grabs = fake_report([OTHER], fmts(('MJPG', ['1920x1080']), ('Y16', ['640x400', '1280x800', '640x800'])))
    assert grabs == [('Y16', '1280x800')]
    assert 'supports' not in out.split('What this means:')[1]
    assert sc.assess(OTHER, [], [])[0] != 'supported'


def test_range_grabs_its_own_depth_mode(fake_report):
    out, grabs = fake_report([RANGE], fmts(('Y16', ['640x400', '1280x800', '640x800'])))
    assert grabs == [('Y16', '640x800')] and 'grab (Y16 640x800' in out


def test_miraco_grabs_its_own_depth_mode(fake_report):
    _, grabs = fake_report([MIRACO], fmts(('YUYV', ['1600x1200']), ('Y16', ['800x1200', '1600x1200'])))
    assert grabs == [('Y16', '800x1200')]


def test_same_id_without_the_range_depth_view_is_not_called_a_range():
    """An INSPIRE 2 shares the RANGE's USB id (2207:110c) but offers Y16 640x512/640x1024/1920x512, not 640x800."""
    inspire = node(('Y16', ['640x512', '640x1024', '1920x512']), ('YUYV', ['1280x1024']), ('MJPG', ['1280x1024']))
    text = " ".join(sc.verdict([RANGE], [inspire]))
    assert 'INSPIRE 2' in text and 'This looks like a Revopoint RANGE' not in text
    other = node(('Y16', ['640x512']))
    assert 'another Revopoint model' in " ".join(sc.verdict([RANGE], [other]))
    depth = dict(filled_pct=4.3, kind='16-bit values (depth?)', low=1008, high=5367)
    det = dict(sizes=['Y16 640x512', 'Y16 640x1024', 'Y16 1920x512', 'YUYV 1280x1024'])
    level, text = sc.assess(RANGE, [depth], [], det)
    assert level == 'supported' and 'INSPIRE 2' in text and 'This is a Revopoint RANGE' not in text
    level, text = sc.assess(RANGE, [depth], [], dict(sizes=['Y16 640x512']))
    assert level == 'promising' and 'not support it yet' in text
    assert sc.assess(RANGE, [depth], [], dict(sizes=['Y16 640x800']))[0] == 'supported'
