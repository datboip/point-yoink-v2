# SPDX-License-Identifier: AGPL-3.0-or-later
"""The Revopoint RANGE on USB (2207:110c): where its cameras are, what one frame holds, its calibration files, and the
few settings PointYoink sends it. Found by testing the scanner; nothing here comes from a maker's SDK.

  depth camera   Y16 640x800, one frame = 1,024,000 bytes: the top half is the scanner's own depth (u16, 0.1 mm,
                 640x400), the bottom half the two infrared pictures, each sent as its even rows and its odd rows
  color camera   MJPG 1280x800
  settings       text lines to the scanner's camera chip through a USB extension control (unit 4, selector 7)
  calibration    /data/camparam/ on the scanner, read through selectors 1 and 2

The camera numbers (/dev/videoN) change every time the scanner restarts, and it restarts when a stream is closed, so
they are looked up by USB id each time. Only the lines `setting()` makes are ever sent: exposure, gain and the depth
range. Other lines are refused (one line RevoScan sends restarts the scanner). Nothing is ever written to the
scanner's files. With POINTYOINK_NO_DEVICE=1 nothing here talks to a scanner."""
import ctypes, fcntl, os, struct, time
import numpy as np
from app2.scan import profiles
from app2.scan.usb_mode import camera_model

PROFILE = profiles.RANGE                            # identity, sizes and camera names come from the scanner profile
VENDOR, PRODUCT = PROFILE.usb_id                    # "2207", "110c"
W, H = PROFILE.size                                 # the depth picture, 640x400
FRAME_BYTES = PROFILE.frame_bytes                   # depth u16 on top, the infrared bytes below: W * H * 4
COLOR_W, COLOR_H = PROFILE.color_size               # 1280x800
HEADER_PIXELS = PROFILE.header_pixels               # 40: the frame counter and other numbers sit in the first depth pixels
IOC_XU = 0xC0107521                                 # UVCIOC_CTRL_QUERY
SET_CUR, GET_CUR, GET_LEN = 0x01, 0x81, 0x85
UNIT, SEL_FILE, SEL_DATA, SEL_COMMAND = 4, 1, 2, 7
# name: (register, lowest, highest) for each number of the setting
SETTINGS = {"exposure": ("0x911", ((4000, 60000),)),            # infrared exposure: brighter and slower as it rises
            "exposure2": ("0x910", ((4000, 60000),)),           # the second exposure the scanner alternates with
            "gain": ("0x903", ((16, 200),)),
            "depth_range": ("0x707", ((100, 3000), (100, 3000)))}   # nearest and farthest depth the scanner keeps, mm
# The app's IR gain slider on a RANGE: step 1 to 15 as (exposure, gain). Each step is about 1.28 times brighter than
# the one before, and step 9 is the fixed start the app used before (8000, 56). Measured 2026-11-23, light gray part on
# a black turntable at 33 cm: step 1 blew out 0.2% of the part's IR, (4000, 30) 31%, (8000, 30) 76%, yet under 2% of
# the part lost its depth at any of them. Step 9 gave the better scan: at step 1 the turntable had almost no depth
# and the tracker drifted. So a blown out IR picture alone is no reason to go lower.
BRIGHTNESS = ((4000, 16), (4000, 20), (4000, 26), (4000, 33), (4000, 42), (4000, 54), (8000, 34), (8000, 44), (8000, 56),
              (8000, 71), (8000, 91), (8000, 116), (8000, 148), (8000, 189), (8000, 200))
START_STEP = 9
CALIBRATION = {"Pl.bin": 40, "Prgb.bin": 40, "LC_RT.bin": 48, "Distort.bin": 20}    # file: its size in bytes
CALIBRATION_DIR = "/data/camparam/"


def brightness(step):
    """The setting lines of an IR gain step (1 to 15; anything else is pulled to the nearest)."""
    e, g = BRIGHTNESS[max(1, min(len(BRIGHTNESS), int(step))) - 1]
    return [setting("exposure", e), setting("exposure2", e), setting("gain", g)]


class RangeError(RuntimeError):
    pass


def _no_device():
    return os.environ.get("POINTYOINK_NO_DEVICE") == "1"


def nodes(root="/sys/class/video4linux"):
    """{'depth': '/dev/videoN', 'color': '/dev/videoM'} of a plugged-in RANGE (a key is missing while that camera is
    not there). Reads sysfs only: nothing is opened and nothing is sent."""
    out = {}
    if _no_device(): return out
    try: names = sorted((n for n in os.listdir(root) if n[5:].isdigit()), key=lambda n: int(n[5:]))
    except OSError: return out
    for n in names:
        try:
            if camera_model("/dev/" + n, root) != PROFILE.id: continue                      # another scanner's camera, or a webcam
            with open(os.path.join(root, n, "index")) as f: index = f.read().strip()
            with open(os.path.join(root, n, "name")) as f: name = f.read()
        except OSError: continue
        if index != "0": continue                                                          # index 1 is the metadata node
        kind = next((k for k, word in PROFILE.node_names.items() if word in name), None)     # "Depth" before "RGB", as the profile lists them
        if kind and kind not in out: out[kind] = "/dev/" + n
    return out


def weave(tiles, row0):
    """One infrared camera's 640x400 picture from the frame's bottom half viewed as bytes (400 x 1280): its even rows
    are the 640x200 block on the left, its odd rows the block on the right."""
    o = np.empty((H, W), np.uint8); o[0::2] = tiles[row0:row0 + H // 2, :W]; o[1::2] = tiles[row0:row0 + H // 2, W:]
    return o


def split(buf):
    """(depth, ir, ir_other) of one Y16 640x800 frame. depth: 400x640 u16 in 0.1 mm, 0 = nothing, the counter pixels
    cleared. ir: the infrared camera the depth is drawn from (the calibration's right camera). ir_other: the left one."""
    d = np.frombuffer(buf, np.uint16, W * H).reshape(H, W).copy(); d[0, :HEADER_PIXELS] = 0
    tiles = np.frombuffer(buf, np.uint8, W * H * 2, W * H * 2).reshape(H, W * 2)
    return d, weave(tiles, 0), weave(tiles, H // 2)


def setting(name, *values):
    """The text line for one setting, numbers held inside the range that was tested."""
    register, limits = SETTINGS[name]
    if len(values) != len(limits): raise ValueError("%s takes %d number(s)" % (name, len(limits)))
    numbers = [str(int(min(hi, max(lo, int(v))))) for v, (lo, hi) in zip(values, limits)]
    return "echo s %s %s >/dev/rk_preisp" % (register, " ".join(numbers))


def _allowed(line):
    parts = line.split()
    if len(parts) < 5 or parts[:2] != ["echo", "s"] or parts[-1] != ">/dev/rk_preisp": return False
    for register, limits in SETTINGS.values():
        if parts[2] == register and len(parts) == 4 + len(limits):
            return all(p.isdigit() and lo <= int(p) <= hi for p, (lo, hi) in zip(parts[3:-1], limits))
    return False


class _Query(ctypes.Structure):
    _fields_ = [("unit", ctypes.c_uint8), ("selector", ctypes.c_uint8), ("query", ctypes.c_uint8),
                ("size", ctypes.c_uint16), ("data", ctypes.POINTER(ctypes.c_uint8))]


def _query(fd, selector, query, data=b"", size=60):
    buf = (ctypes.c_uint8 * size)(*data[:size])
    fcntl.ioctl(fd, IOC_XU, _Query(UNIT, selector, query, size, buf))
    return bytes(buf)


def _open(node):
    if _no_device(): raise RangeError("POINTYOINK_NO_DEVICE=1: nothing is sent to the scanner")
    if node is None: raise RangeError("The RANGE's depth camera was not found.")
    return os.open(node, os.O_RDWR)


def send(lines, node=None, pause=.05, allow=None):
    """Send setting lines (made by setting()) to the scanner, in order. Any other line is refused before anything goes
    out. allow: another model's own check (inspire_device.allowed) in place of the RANGE's."""
    lines = [lines] if isinstance(lines, str) else list(lines)
    bad = [l for l in lines if not (allow or _allowed)(l)]
    if bad: raise RangeError("not a RANGE setting, refused: %r" % bad[0])
    fd = _open(node or nodes().get("depth"))
    try:
        for i, line in enumerate(lines):
            if i: time.sleep(pause)
            _query(fd, SEL_COMMAND, GET_LEN, size=2)
            _query(fd, SEL_COMMAND, SET_CUR, line.encode().ljust(60, b"\0"))
    finally: os.close(fd)


def read_file(name, node=None, max_blocks=600):
    """One calibration file's bytes, read from the scanner (never written). name: a key of CALIBRATION."""
    if name not in CALIBRATION: raise RangeError("not a calibration file: %r" % name)
    fd = _open(node or nodes().get("depth")); out = b""
    try:
        _query(fd, SEL_FILE, SET_CUR, (b"\x01" + (CALIBRATION_DIR + name).encode() + b"\0").ljust(60, b"\0"))   # which file to read
        try:
            for _ in range(max_blocks):
                block = _query(fd, SEL_DATA, GET_CUR, b"\0" * 60); n = int.from_bytes(block[:4], "little")
                if n == 0 or n > 56: break
                out += block[4:4 + n]
        finally: _query(fd, SEL_FILE, SET_CUR, b"\0" * 60)                                                     # done reading
    finally: os.close(fd)
    return out


def check_calibration(files):
    """Raise RangeError unless the files are a usable RANGE calibration: the right sizes, a 640x400 depth camera and
    sane numbers. files: {name: bytes}."""
    for name in ("Pl.bin", "Prgb.bin", "LC_RT.bin"):
        if len(files.get(name, b"")) != CALIBRATION[name]: raise RangeError("The scanner's %s could not be read." % name)
    for name in ("Pl.bin", "Prgb.bin"):
        w, h = struct.unpack_from("<HH", files[name]); k = np.array(struct.unpack_from("<9f", files[name], 4))
        if not np.isfinite(k).all() or min(k[0], k[4]) <= 0 or w < 16 or h < 16: raise RangeError("The scanner's %s is not valid." % name)
        if name == "Pl.bin" and (w, h) != (W, H): raise RangeError("The scanner's depth calibration is for %dx%d, not %dx%d." % (w, h, W, H))
    if not np.isfinite(np.array(struct.unpack("<12f", files["LC_RT.bin"]))).all(): raise RangeError("The scanner's LC_RT.bin is not valid.")


def read_calibration(folder, node=None):
    """Read the scanner's calibration into `folder` (made if missing) and return {name: bytes}. Nothing is saved unless
    every needed file is good."""
    node = node or nodes().get("depth"); files = {}
    for name in CALIBRATION:
        data = read_file(name, node)
        if len(data) == CALIBRATION[name]: files[name] = data
    check_calibration(files)
    os.makedirs(folder, exist_ok=True)
    for name, data in files.items():
        tmp = os.path.join(folder, name + ".tmp.%d" % os.getpid())
        with open(tmp, "wb") as f: f.write(data)
        os.replace(tmp, os.path.join(folder, name))
    return files
