# SPDX-License-Identifier: AGPL-3.0-or-later
"""The Revopoint INSPIRE 2 on USB. It answers with the RANGE's USB id (2207:110c) and shares its ways: settings are text
lines through the same USB extension control, its calibration sits in /data/camparam/ and is read the same way. What
differs is told here.

  depth camera   Y16 640x1024, one frame = 1,310,720 bytes: the top half is the scanner's depth (u16, 0.1 mm, 640x512),
                 the bottom half the two infrared pictures (each as its even rows and its odd rows, as on a RANGE)
  color camera   MJPG 1280x800
  telling it     it offers Y16 640x1024 and not the RANGE's 640x800 (a tester's report, firmware 5.3.59, 2026-12-16)
  settings       only lines RevoScan itself sends it to scan (seen in a tester's Wi-Fi captures): infrared exposure and
                 gain, the depth range, the depth size, and the projector on or off. Any other line is refused.
  calibration    Pl.bin on the scanner is for 1280x1024; it is kept scaled to 640x512, the size its depth comes in.

With POINTYOINK_NO_DEVICE=1 nothing here talks to a scanner."""
import os, struct
import numpy as np
from app2.scan import profiles, range_device
from app2.scan.range_device import RangeError

PROFILE = profiles.INSPIRE2
W, H = PROFILE.size                                  # 640x512
FRAME_BYTES = PROFILE.frame_bytes
HEADER_PIXELS = PROFILE.header_pixels
DEPTH_MODE = ("Y16", "640x1024"); RANGE_MODE = ("Y16", "640x800")
SETTINGS = dict(range_device.SETTINGS,
                depth_size=("0x702", ((640, 640), (512, 512))),     # RevoScan: s 0x702 640 512 before it streams
                projector=("0xb04", ((0, 1),)))                     # RevoScan: 1 when the scan starts, 0 on pause
# RevoScan's start in FFHD (captures): depth range 250-400 mm, infrared exposures 7000 and 5000, gain 16, then the projector
START = (("depth_size", 640, 512), ("exposure", 7000), ("exposure2", 5000), ("gain", 16), ("depth_range", 150, 600), ("projector", 1))
STOP = (("projector", 0),)


def setting(name, *values):
    register, limits = SETTINGS[name]
    if len(values) != len(limits): raise ValueError("%s takes %d number(s)" % (name, len(limits)))
    numbers = [str(int(min(hi, max(lo, int(v))))) for v, (lo, hi) in zip(values, limits)]
    return "echo s %s %s >/dev/rk_preisp" % (register, " ".join(numbers))


def allowed(line):
    parts = line.split()
    if len(parts) < 5 or parts[:2] != ["echo", "s"] or parts[-1] != ">/dev/rk_preisp": return False
    for register, limits in SETTINGS.values():
        if parts[2] == register and len(parts) == 4 + len(limits):
            return all(p.isdigit() and lo <= int(p) <= hi for p, (lo, hi) in zip(parts[3:-1], limits))
    return False


def send(lines, node=None, pause=.05):
    """Send setting lines (made by setting()) in order. Any other line is refused before anything goes out."""
    lines = [lines] if isinstance(lines, str) else list(lines)
    bad = [l for l in lines if not allowed(l)]
    if bad: raise RangeError("not an INSPIRE 2 setting, refused: %r" % bad[0])
    return range_device.send(lines, node or nodes().get("depth"), pause=pause, allow=allowed)


def brightness(step):
    """The RANGE's IR gain steps: the same exposure and gain registers, all inside SETTINGS."""
    return range_device.brightness(step)


def _formats(node):
    from app2.scanner_check import node_formats
    try: return set(node_formats(node) or [])
    except Exception: return set()


def nodes(root="/sys/class/video4linux"):
    """{'depth': '/dev/videoN', 'color': '/dev/videoM'} of a plugged-in INSPIRE 2: the RANGE-id camera offering Y16
    640x1024 is its depth, the one offering only MJPG 1280x800 its color. Reads sysfs and lists formats (no stream)."""
    out = {}
    if range_device._no_device(): return out
    from app2.scan.usb_mode import camera_model
    try: names = sorted((n for n in os.listdir(root) if n[5:].isdigit()), key=lambda n: int(n[5:]))
    except OSError: return out
    for n in names:
        try:
            if camera_model("/dev/" + n, root) != profiles.RANGE.id: continue          # the shared USB id
            with open(os.path.join(root, n, "index")) as f:
                if f.read().strip() != "0": continue
        except OSError: continue
        fm = _formats("/dev/" + n)
        if DEPTH_MODE in fm and "depth" not in out: out["depth"] = "/dev/" + n
        elif fm and {f for f, _s in fm} == {"MJPG"} and ("MJPG", "1280x800") in fm and "color" not in out: out["color"] = "/dev/" + n
    return out


def is_inspire(root="/sys/class/video4linux"):
    """True when the scanner on the RANGE's USB id is an INSPIRE 2 (it offers Y16 640x1024 and not 640x800)."""
    if range_device._no_device(): return False
    from app2.scan.usb_mode import camera_model
    try: names = [n for n in os.listdir(root) if n[5:].isdigit()]
    except OSError: return False
    seen = set()
    for n in names:
        if camera_model("/dev/" + n, root) == profiles.RANGE.id: seen |= _formats("/dev/" + n)
    return DEPTH_MODE in seen and RANGE_MODE not in seen


def weave(tiles, row0):
    o = np.empty((H, W), np.uint8); o[0::2] = tiles[row0:row0 + H // 2, :W]; o[1::2] = tiles[row0:row0 + H // 2, W:]
    return o


def split(buf):
    """(depth, ir, ir_other) of one Y16 640x1024 frame, as range_device.split does for a RANGE's 640x800."""
    d = np.frombuffer(buf, np.uint16, W * H).reshape(H, W).copy(); d[0, :HEADER_PIXELS] = 0
    tiles = np.frombuffer(buf, np.uint8, W * H * 2, W * H * 2).reshape(H, W * 2)
    return d, weave(tiles, 0), weave(tiles, H // 2)


def scale_pl(raw, size=(W, H)):
    """A Pl.bin made for another size (the scanner's own is 1280x1024) as one for `size`: fx, fy, cx, cy scaled."""
    if len(raw) < 40: raise RangeError("The scanner's Pl.bin is too short.")
    w0, h0 = struct.unpack_from("<HH", raw); v = list(struct.unpack_from("<9f", raw, 4))
    if w0 < 16 or h0 < 16: raise RangeError("The scanner's Pl.bin has no size.")
    kx, ky = size[0] / float(w0), size[1] / float(h0)
    if abs(kx - ky) > 1e-6: raise RangeError("The scanner's Pl.bin is for %dx%d, not a multiple of %dx%d." % (w0, h0, size[0], size[1]))
    v[0] *= kx; v[2] *= kx; v[4] *= ky; v[5] *= ky                  # fx, cx, fy, cy (the 3x3 after the size, row major)
    return struct.pack("<HH9f", size[0], size[1], *v) + raw[40:]


def read_calibration(folder, node=None):
    """Read the scanner's calibration into `folder` (made if missing), Pl.bin scaled to 640x512. Nothing is saved unless
    every needed file is good."""
    node = node or nodes().get("depth"); files = {}
    for name in range_device.CALIBRATION:
        data = range_device.read_file(name, node)
        if len(data) == range_device.CALIBRATION[name]: files[name] = data
    if "Pl.bin" not in files: raise RangeError("The scanner's Pl.bin could not be read.")
    files["Pl.bin"] = scale_pl(files["Pl.bin"])
    for name in ("Prgb.bin", "LC_RT.bin"):
        if len(files.get(name, b"")) != range_device.CALIBRATION[name]: raise RangeError("The scanner's %s could not be read." % name)
    k = np.array(struct.unpack_from("<9f", files["Pl.bin"], 4))
    if not np.isfinite(k).all() or min(k[0], k[4]) <= 0: raise RangeError("The scanner's Pl.bin is not valid.")
    os.makedirs(folder, exist_ok=True)
    for name, data in files.items():
        tmp = os.path.join(folder, name + ".tmp.%d" % os.getpid())
        with open(tmp, "wb") as f: f.write(data)
        os.replace(tmp, os.path.join(folder, name))
    return files
