#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""PointYoink scanner check: a small, read-only test for owners of other 3D scanners on Linux.

It looks at what your scanner shows the computer and writes a plain text report you can post, so we can tell whether
PointYoink could work with it. It needs only Python 3 (v4l-utils, the v4l2-ctl program, is used when it is installed).

Safe by default: it reads the USB list and the camera listings only. It sends nothing to the scanner, installs nothing,
uses no network and saves no pictures. Only with --grab does it open each camera for a moment and read a few frames, to
report their size and depth range (the frames themselves are not kept unless you add --save DIR).

usage: python3 tools/scanner_check.py [--grab] [--save DIR] [--out report.txt] [--show-serials]"""
import argparse, glob, os, platform, re, shutil, subprocess, sys, tempfile, time

# What PointYoink's MIRACO support relies on (from its own capture code). Used only to say "this looks the same".
MIRACO = dict(vendor="2207", product_ids=("0005", "110c"), depth_bytes=800 * 1200 * 2 * 2, depth_size="800x1200", depth_format="Y16")
KNOWN_DEPTH = {("2207", "0005"): ("Y16", "800x1200"), ("2207", "110c"): ("Y16", "640x800")}     # the depth mode PointYoink streams from each scanner it supports
RANGE_ID = ("2207", "110c")                         # the Revopoint RANGE's USB id
FIRMWARE_XU = {"2207": (4, 6)}       # maker -> (extension unit, selector) holding the version text; read on a MIRACO Pro and a RANGE
try:        # inside the app these come from the scanner profiles; the lines above are for this file run by itself (tests keep the two the same)
    from app2.scan import profiles as _P
    MIRACO.update(vendor=_P.MIRACO.vendor, product_ids=(_P.MIRACO.pc_product, _P.RANGE.pc_product), depth_bytes=2 * _P.MIRACO.frame_bytes,
                  depth_size=_P.MIRACO.depth_mode[1], depth_format=_P.MIRACO.depth_mode[0])
    KNOWN_DEPTH = {p.usb_id: p.depth_mode for p in _P.PROFILES.values() if p.usb_modes}    # not a model that borrows another's USB id
    RANGE_ID = _P.RANGE.usb_id
    FIRMWARE_XU = {p.vendor: p.firmware_xu for p in _P.PROFILES.values() if p.firmware_xu}
except ImportError: pass
VIDEO_CLASS = "0e"
NOT_SCANNER = re.compile(r"hub|bluetooth|keyboard|mouse|receiver|led|aura|rgb|fan|power|psu|audio|headset|wireless adapter|wi-?fi|ethernet|card reader|storage|gamepad|controller", re.I)               # USB class code of camera (UVC) interfaces


def read(path):
    try:
        with open(path) as f: return f.read().strip()
    except OSError: return ""


def hide_ids(text):
    """Camera names can carry the scanner's serial (e.g. 'DepthCamA00B00702'): keep the word, hide the code."""
    text = re.sub(r"([A-Za-z]*Cam)([A-Z0-9]{6,})", lambda m: m.group(1) + "*" * (len(m.group(2)) - 4) + m.group(2)[-4:], text)
    text = re.sub(r"(Users(?:\\\\|\\|/))[^\\/\"\n]+", r"\1(name)", text, flags=re.I)          # C:\Users\<name>, also JSON-escaped
    return re.sub(r"(/(?:home|media|run/media)/)[^/\"\s]+", r"\1(name)", text)


def mask(serial, show):
    return serial if show or len(serial) <= 4 else "*" * (len(serial) - 4) + serial[-4:]


def usb_devices(root="/sys/bus/usb/devices"):
    """Every USB device that could be a scanner: a camera interface, the MIRACO's vendor id, or a vendor-specific / still-image
    interface (scanners that talk their own USB protocol), minus the obvious non-scanners (hubs, Bluetooth, keyboards, mice, lights).
    [{id, vendor, product, name, maker, serial, classes, speed}]"""
    out = []
    try: names = sorted(os.listdir(root))
    except OSError: return out
    for n in names:
        d = os.path.join(root, n)
        vendor = read(os.path.join(d, "idVendor")); product = read(os.path.join(d, "idProduct"))
        if not vendor or ":" in n: continue
        classes = sorted({read(os.path.join(i, "bInterfaceClass")) for i in glob.glob(os.path.join(d, n + ":*"))} - {""})
        name = read(os.path.join(d, "product")) + " " + read(os.path.join(d, "manufacturer"))
        other = ("ff" in classes or "06" in classes) and "e0" not in classes and set(classes) != {"09"} and not NOT_SCANNER.search(name)
        if VIDEO_CLASS in classes or vendor == MIRACO["vendor"] or other:
            out.append(dict(id=n, vendor=vendor, product=product, name=read(os.path.join(d, "product")), maker=read(os.path.join(d, "manufacturer")),
                            serial=read(os.path.join(d, "serial")), classes=classes, speed=read(os.path.join(d, "speed"))))
    return out


def run(argv, timeout=15):
    try:
        r = subprocess.run(argv, capture_output=True, timeout=timeout)
        return ((r.stdout or b"") + (r.stderr or b"")).decode("utf-8", "replace")
    except (OSError, subprocess.TimeoutExpired) as e:
        return "(%s)" % e


def formats(text):
    """[(pixelformat, 'WxH', ...)] from `v4l2-ctl --list-formats-ext` output."""
    found = []; fmt = None
    for line in text.splitlines():
        m = re.search(r"\[\d+\]: '(\w+)\s*'", line)
        if m: fmt = m.group(1); continue
        m = re.search(r"Size: Discrete (\d+x\d+)", line)
        if m and fmt: found.append((fmt, m.group(1)))
    return found


def depth_stats(buf, width, height):
    """For a frame that may start with a 16-bit depth plane: how much of it is filled and its value range (raw units)."""
    from array import array
    n = width * height
    if len(buf) < n * 2: return None
    a = array("H"); a.frombytes(bytes(buf[: n * 2]))
    if sys.byteorder == "big": a.byteswap()
    filled = [v for v in a if v]
    if not filled: return dict(filled_pct=0.0)
    filled.sort()
    return dict(filled_pct=round(100.0 * len(filled) / n, 1), low=filled[len(filled) // 100], median=filled[len(filled) // 2], high=filled[-len(filled) // 100 - 1])


def grab(dev, fmt, size, frames=3, save=None):
    """Open one camera node and read a few frames. Returns a list of notes."""
    w, h = (int(x) for x in size.split("x"))
    path = os.path.join(save, "%s_%s_%s.raw" % (os.path.basename(dev), fmt, size)) if save else None
    own = None if path else tempfile.mkdtemp(prefix="scanner_check_")        # a private folder: a fixed /tmp name could be a planted link
    tmp = path or os.path.join(own, "grab.raw")
    argv = ["v4l2-ctl", "-d", dev, "--set-fmt-video", "width=%d,height=%d,pixelformat=%s" % (w, h, fmt.ljust(4)), "--stream-mmap", "--stream-count=%d" % frames, "--stream-to=%s" % tmp]
    t = time.monotonic(); text = run(argv, timeout=25); secs = time.monotonic() - t
    try: return _read_grab(tmp, text, secs, fmt, w, h, frames)
    finally:
        if own: shutil.rmtree(own, ignore_errors=True)


def _read_grab(tmp, text, secs, fmt, w, h, frames):
    notes = []
    try: size_b = os.path.getsize(tmp)
    except OSError: return ["could not read frames: %s" % text.strip().splitlines()[-1:] ]
    per = size_b // frames if frames else 0
    notes.append("got %d bytes in %.1f s, %d bytes per frame (%.1f frames/s counting start-up, so a rough low figure)" % (size_b, secs, per, frames / secs if secs else 0))
    if fmt in ("Y16", "Z16", "GREY16") or per == w * h * 2 * 2:
        with open(tmp, "rb") as f: buf = f.read(w * h * 2)
        st = depth_stats(buf, w, h)
        if st: notes.append("first plane read as 16-bit values: %s" % ", ".join("%s %s" % (k, v) for k, v in st.items()))
    return notes


def verdict(devs, nodes):
    """Plain words on what was found. Only the MIRACO's own USB id with its Y16 800x1200 depth stream counts as supported."""
    lines = []
    offers = any(fmt == MIRACO["depth_format"] and size == MIRACO["depth_size"] for n in nodes for fmt, size in n["formats"])
    same_id = [d for d in devs if d["vendor"] == MIRACO["vendor"] and d["product"] == MIRACO["product_ids"][0]]
    same_maker = [d for d in devs if d["vendor"] == MIRACO["vendor"] and d not in same_id]
    # one line per scanner found: with a MIRACO and a RANGE both plugged in, only the MIRACO got a verdict (2026-12-01)
    range_dev = [d for d in devs if (d["vendor"], d["product"]) == RANGE_ID]
    same_maker = [d for d in same_maker if d not in range_dev]
    if same_id and offers: lines.append("This looks like the MIRACO in PC mode (%s:%s, Y16 800x1200 depth). PointYoink supports it." % (same_id[0]["vendor"], same_id[0]["product"]))
    elif same_id: lines.append("The USB id matches the MIRACO, but it does not offer Y16 800x1200 depth. Is it in PC mode?")
    range_view = any(fmt == "Y16" and size == "640x800" for n in nodes for fmt, size in n["formats"])
    inspire_view = any(fmt == "Y16" and size == "640x1024" for n in nodes for fmt, size in n["formats"])
    if range_dev and nodes and not range_view and inspire_view:
        lines.append("This looks like a Revopoint INSPIRE 2 (it has the RANGE's USB id and a Y16 640x1024 depth view). PointYoink scans with it; support is new, so please send this report.")
    elif range_dev and nodes and not range_view:
        lines.append("It has the RANGE's USB id (2207:110c) but not the RANGE's Y16 640x800 depth view: another Revopoint model on the same chip%s. PointYoink does not support it yet." % (" (it looks like a MetroX)" if any(("Y16", "1600x3600") in n["formats"] for n in nodes) else ""))
    elif range_dev:
        lines.append("This looks like a Revopoint RANGE (2207:110c). PointYoink supports it: it streams its Y16 640x800 depth.")
    if same_maker:
        lines.append("A scanner from the same chip maker (%s:%s) is present, but it is not one PointYoink knows." % (same_maker[0]["vendor"], same_maker[0]["product"]))
        lines.append("PointYoink does not support it yet. %s" % ("It does not offer the MIRACO's Y16 800x1200 depth stream, so the frame handling would need new work." if not offers else "It offers the MIRACO's depth format, so it may need little work."))
    if not lines:
        if devs: lines.append("A USB camera is present, but it is not one PointYoink knows. The listing above says what it offers.")
        else: lines.append("No USB camera was found. Is the scanner plugged in, on, and in its PC or camera mode?")
    return lines


def report(grab_on=False, save=None, show_serials=False, usb_root="/sys/bus/usb/devices", video_glob="/dev/video*", cli=True, meaning=True):
    out = ["PointYoink scanner check", "=" * 24, "", "System: %s, Python %s" % (platform.platform(), platform.python_version()),
           "v4l2-ctl: %s" % (shutil.which("v4l2-ctl") or "not installed (install v4l-utils for the camera listing)")]
    devs = usb_devices(usb_root); out += ["", "USB devices that may be a scanner:"]
    for d in devs:
        out.append("  %s  %s:%s  %s %s  serial %s  classes %s  speed %s Mb/s" % (d["id"], d["vendor"], d["product"], d["maker"], d["name"],
                   mask(d["serial"], show_serials) or "-", ",".join(d["classes"]) or "-", d["speed"] or "?"))
    if not devs: out.append("  (none)")
    nodes = []; known = {KNOWN_DEPTH[(d["vendor"], d["product"])] for d in devs if (d["vendor"], d["product"]) in KNOWN_DEPTH}
    if shutil.which("v4l2-ctl"):
        for dev in sorted(glob.glob(video_glob)):
            info = run(["v4l2-ctl", "-d", dev, "--info"]); fm = run(["v4l2-ctl", "-d", dev, "--list-formats-ext"])
            card = (re.search(r"Card type\s*:\s*(.*)", info) or [None, "?"])[1]
            own = re.search(r"Device Caps[^\n]*\n((?:[ \t]+[^\n]*\n?)+)", info)               # the node's own caps, not the whole device's
            caps = "Video Capture" in (own.group(1) if own else info)
            nodes.append(dict(dev=dev, card=card, capture=caps, formats=formats(fm), raw=fm))
        out += ["", "Camera nodes:"]
        for n in nodes:
            vn = globals().get("video_nodes")                         # defined further down; run as a script it is not there yet
            owner = next((d["id"] for d in devs if vn and any(v["dev"] == n["dev"] for v in vn(d["id"]))), None)   # which scanner it belongs to
            out.append("  %s  %s  %s%s" % (n["dev"], hide_ids(n["card"]), "captures video" if n["capture"] else "no video capture (metadata or control only)",
                                            "  (USB %s)" % owner if owner and len(devs) > 1 else ""))
            for fmt, size in n["formats"][:12]: out.append("      %s %s" % (fmt, size))
            if grab_on and n["capture"] and n["formats"]:
                # a scanner PointYoink supports: the mode it streams (a RANGE's biggest Y16, 1280x800, holds no depth); else
                # depth (16-bit) first, then the biggest picture
                fmt, size = max(n["formats"], key=lambda f: (tuple(f) in known, f[0] in ("Y16", "Z16"), int(f[1].split("x")[0]) * int(f[1].split("x")[1])))
                out.append("    grab (%s %s, 3 frames):" % (fmt, size)); out += ["      " + x for x in grab(n["dev"], fmt, size, 3, save)]
        if not nodes: out.append("  (no /dev/video nodes)")
    if meaning: out += ["", "What this means:"] + ["  " + x for x in verdict(devs, nodes)]
    if not grab_on and cli: out += ["", "Run again with --grab to read a few frames from each camera (it opens the cameras briefly; nothing is saved)."]
    return "\n".join(out) + "\n"


def main():
    ap = argparse.ArgumentParser(description="Read-only PointYoink scanner check.")
    ap.add_argument("--grab", action="store_true", help="open each camera and read 3 frames to report size and depth range")
    ap.add_argument("--save", metavar="DIR", help="with --grab: keep the raw frames in DIR")
    ap.add_argument("--out", default="scanner-check-report.txt", help="where to write the report (default: scanner-check-report.txt)")
    ap.add_argument("--show-serials", action="store_true", help="show full serial numbers (hidden except the last 4 characters by default)")
    a = ap.parse_args()
    if a.save: os.makedirs(a.save, exist_ok=True)
    text = report(a.grab, a.save, a.show_serials)
    print(text)
    try:
        with open(a.out, "w") as f: f.write(text)
        print("Report saved to %s. Check it before you post it." % os.path.abspath(a.out))
    except OSError as e: print("Could not save the report: %s" % e)
    return 0


# ---------------------------------------------------------------- for the Test a scanner window (Help menu)
CLASS_NAMES = {"0e": "camera (UVC)", "06": "file transfer (MTP/PTP)", "ff": "vendor-specific", "08": "storage", "03": "HID", "02": "serial", "0a": "serial data"}


def video_nodes(usb_id, root="/sys/class/video4linux"):
    """The /dev/videoN nodes that belong to one USB device (by its sysfs id, e.g. '3-2.4'), with their kernel names."""
    out = []
    for n in sorted(glob.glob(os.path.join(root, "video*")), key=lambda p: int(re.sub(r"\D", "", os.path.basename(p)) or 0)):
        dev = os.path.realpath(os.path.join(n, "device"))
        if ("/%s:" % usb_id) in dev:                                        # .../3-2/3-2:1.0/video4linux/... -> interface of that device
            out.append(dict(dev="/dev/" + os.path.basename(n), name=read(os.path.join(n, "name"))))
    return out


def _ioctl_caps(dev):
    """VIDIOC_QUERYCAP: (capture, metadata) for one node, or None when it cannot be asked (no permission, gone)."""
    import fcntl, struct
    try:
        fd = os.open(dev, os.O_RDWR | os.O_NONBLOCK)
        buf = bytearray(104)
        try: fcntl.ioctl(fd, 0x80685600, buf)                              # fills buf in place
        finally: os.close(fd)
    except OSError: return None
    caps, dcaps = struct.unpack_from("<II", buf, 84)
    use = dcaps if caps & 0x80000000 else caps                         # V4L2_CAP_DEVICE_CAPS: per-node caps are valid
    return bool(use & 0x1), bool(use & 0x00800000)


def _ioctl_formats(dev):
    """VIDIOC_ENUM_FMT + VIDIOC_ENUM_FRAMESIZES, so v4l2-ctl is not needed: [(fourcc, 'WxH')]."""
    import fcntl, struct
    out = []
    try: fd = os.open(dev, os.O_RDWR | os.O_NONBLOCK)
    except OSError: return out
    try:
        for i in range(32):
            fd_buf = bytearray(64); struct.pack_into("<II", fd_buf, 0, i, 1)
            try: fcntl.ioctl(fd, 0xC0405602, fd_buf)
            except OSError: break
            pix = struct.unpack_from("<I", fd_buf, 44)[0]; cc = pix.to_bytes(4, "little").decode("ascii", "replace").strip()
            for k in range(32):
                fs = bytearray(44); struct.pack_into("<II", fs, 0, k, pix)
                try: fcntl.ioctl(fd, 0xC02C564A, fs)
                except OSError: break
                typ, w, h = struct.unpack_from("<III", fs, 8)
                if typ == 1: out.append((cc, "%dx%d" % (w, h)))
                else: break
    finally: os.close(fd)
    return out


def usb_bandwidth_short(usb_id, minutes=15, since=None):
    """True when the kernel said lately (or after the time.time() `since`) that this USB device's port has no room for its
    picture stream ("Not enough bandwidth"): it is plugged into a busy hub or port, so the cameras open but send nothing."""
    if not usb_id or not shutil.which("journalctl"): return False
    when = "@%d" % int(since) if since else "-%d min" % minutes
    text = run(["journalctl", "-k", "--no-pager", "-q", "--since", when, "-g", "bandwidth"], timeout=5) or ""
    return any(("usb %s:" % usb_id) in line and "Not enough bandwidth" in line for line in text.splitlines())


def usb_trouble(usb_id, since):
    """Kernel lines about this USB device since the time.time() `since`: dropped off USB, USB errors (-71), no room. [text]"""
    if not usb_id or not shutil.which("journalctl"): return []
    text = run(["journalctl", "-k", "--no-pager", "-q", "-o", "short-precise", "--since", "@%d" % int(since)], timeout=5) or ""
    out = []
    for line in text.splitlines():
        if ("usb %s:" % usb_id) not in line and (" %s:" % usb_id) not in line: continue
        what = ("dropped off USB" if "disconnect" in line else "plugged in again" if "New USB device found" in line else
                "USB error (-71)" if "-71" in line else "not enough USB bandwidth" if "bandwidth" in line else "")
        if what and (not out or out[-1][1] != what): out.append((line[:15].strip(), what))
    return ["%s %s" % x for x in out][:20]


def port_info(usb_id, root="/sys/bus/usb/devices"):
    """Where a USB device is plugged in: its bus and controller, the hubs on the way (some are built into the PC), and the
    other devices that share the last hub. {bus, controller, hubs: [name], shares: [name], speed, port}"""
    def name(i): return (read(os.path.join(root, i, "product")) or "USB device") + ("" if not read(os.path.join(root, i, "manufacturer")) else " (%s)" % read(os.path.join(root, i, "manufacturer")))
    bus, _, path = usb_id.partition("-"); parts = path.split(".")
    ctrl = os.path.basename(os.path.dirname(os.path.realpath(os.path.join(root, "usb" + bus))))
    hubs = ["%s-%s" % (bus, ".".join(parts[:k])) for k in range(1, len(parts))]
    shares = []
    if hubs:
        last = hubs[-1]
        for n in sorted(os.listdir(root)):
            if n.startswith(last + ".") and ":" not in n and n != usb_id and n.count(".") == usb_id.count(".") and read(os.path.join(root, n, "bDeviceClass")) != "09":
                shares.append(name(n))
    return dict(bus=bus, controller=ctrl, port=usb_id, speed=read(os.path.join(root, usb_id, "speed")),
                hubs=[name(h) + " " + read(os.path.join(root, h, "speed")) + " Mb/s" for h in hubs], shares=shares)


def node_formats(dev):
    """[(fourcc, 'WxH')] a node gives pictures in; None when it gives no picture at all (a metadata node)."""
    try: caps = _ioctl_caps(dev)
    except Exception: caps = None                                          # an odd driver: fall back to listing
    if caps is not None and not caps[0]: return None
    try: found = _ioctl_formats(dev)
    except Exception: found = []
    if not found and shutil.which("v4l2-ctl"): found = formats(run(["v4l2-ctl", "-d", dev, "--list-formats-ext"], timeout=8))
    return found


def desktop_mtp(name):
    """When the desktop (gvfs) opened the device as mtp://, list its top folders read-only: (uri, [names]) or (None, [])."""
    if not shutil.which("gio"): return None, []
    for line in run(["gio", "mount", "-l"], timeout=8).splitlines():
        m = re.search(r"(mtp://\S+)", line)
        if m and (not name or name.lower().split()[0] in line.lower()):
            listing = run(["gio", "list", m.group(1)], timeout=15).split()
            return m.group(1), listing[:40]
    return None, []


COMPRESSED = ("MJPG", "JPEG", "H264", "HEVC", "H265")


def describe(fourcc, size):
    """Plain words for a stream format."""
    kind = {"Y16": "depth or IR", "Z16": "depth", "MJPG": "color", "YUYV": "picture or IR", "GREY": "gray / IR", "NV12": "color",
            "H264": "video"}.get(fourcc, "picture")
    return "%s %s  (%s)" % (fourcc or "default", size, kind)


def frame_view(raw, fourcc, w, h, as_bytes=False):
    """A picture (BGR uint8) and notes from one raw frame. 16-bit formats show as a depth color map of the first plane
    when it has values, else as the raw bytes in gray (that is how IR pictures packed into a 16-bit stream look)."""
    import numpy as np, cv2
    a = np.asarray(raw); notes = {}
    if as_bytes:                                                           # any stream as its raw bytes in gray: packed IR pictures show as they are
        b = a.reshape(-1).view(np.uint8)
        if b.size >= w * h: row = w * 2 if b.size >= w * h * 2 else w; rows = min(b.size // row, h * 2 if row == w else h)
        else: row = max(16, int(np.sqrt(b.size))); rows = max(1, b.size // row)          # less than a picture (compressed): fold it square
        notes["kind"] = "raw bytes (%d per row)" % row
        return cv2.cvtColor(np.ascontiguousarray(b[: row * rows].reshape(rows, row)), cv2.COLOR_GRAY2BGR), notes
    if fourcc in ("MJPG", "JPEG"):
        img = cv2.imdecode(a.reshape(-1).astype(np.uint8), cv2.IMREAD_COLOR); notes["kind"] = "color (JPEG)"
        return img, notes
    if fourcc in ("YUYV", "YUY2"):
        b = a.reshape(-1).view(np.uint8)
        if b.size >= w * h * 2: img = cv2.cvtColor(b[: w * h * 2].reshape(h, w, 2), cv2.COLOR_YUV2BGR_YUYV); notes["kind"] = "YUYV picture"; return img, notes
    if fourcc in ("GREY", "Y8  ", "Y800"):
        b = a.reshape(-1).view(np.uint8)[: w * h].reshape(h, w); notes["kind"] = "8-bit picture"; return cv2.cvtColor(b, cv2.COLOR_GRAY2BGR), notes
    b = a.reshape(-1).view(np.uint8)
    if b.size >= w * h * 2:                                                 # 16-bit: Y16 / Z16 and unknown wide formats
        d = b[: w * h * 2].view("<u2").reshape(h, w); top = d[: h // 2] if h > w else d
        filled = top > 0; notes["filled_pct"] = round(100.0 * float(filled.mean()), 1)
        v = top[filled] if filled.any() else top.reshape(-1)[:1]
        packed = filled.mean() > 0.01 and (np.percentile(v, 90) > 40000 or float(np.median(np.abs(np.diff(top.astype(np.int32), axis=1)))) > 2000)
        if packed:                                                          # two 8-bit pictures side by side look like this, not depth
            notes["kind"] = "16-bit stream holding pictures (likely IR), not depth"; notes.pop("filled_pct", None)
            return cv2.cvtColor(b[: w * h * 2].reshape(h, w * 2), cv2.COLOR_GRAY2BGR), notes
        if filled.mean() > 0.01:
            v = top[filled]; lo, hi = np.percentile(v, (2, 98)); notes.update(kind="16-bit values (depth?)", low=int(lo), high=int(hi))
            norm = np.clip((d.astype(np.float32) - lo) / max(1.0, hi - lo) * 255, 0, 255).astype(np.uint8)
            img = cv2.applyColorMap(255 - norm, cv2.COLORMAP_TURBO); img[d == 0] = 0
        else:
            notes["kind"] = "16-bit stream, first plane empty (shown as raw bytes)"
            img = cv2.cvtColor(b[: w * h * 2].reshape(h, w * 2), cv2.COLOR_GRAY2BGR)
        return img, notes
    notes["kind"] = "unknown (%d bytes)" % b.size
    return None, notes


def assess(dev, streams, mtp_folders, det=None):
    """The verdict for one device, in plain words: (level, text). Levels: supported, promising, capture, files, nothing."""
    level, text = _assess(dev, streams, mtp_folders, det or {})
    if det and det.get("warnings"): text += " " + " ".join(det["warnings"])
    return level, text


def _assess(dev, streams, mtp_folders, det):
    is_miraco = dev["vendor"] == MIRACO["vendor"] and dev["product"] == MIRACO["product_ids"][0]
    is_range = (dev["vendor"], dev["product"]) == RANGE_ID
    depth = [s for s in streams if s.get("filled_pct", 0) > 1
             and not (s.get("high", 0) >= 65000 and s.get("low", 0) >= 1000)]     # full scale with no near values: 16-bit pictures (IR), not depth
    empty16 = [s for s in streams if "first plane empty" in s.get("kind", "") or "not depth" in s.get("kind", "")]
    pictures = [s for s in streams if s.get("kind") and "16-bit" not in s["kind"] and "unknown" not in s["kind"]]
    depth = [s for s in depth if "not depth" not in s.get("kind", "")]
    if is_miraco and depth: return "supported", "This is a MIRACO in PC mode, and its depth stream works. PointYoink supports it."
    if is_miraco and not any(s.get("fourcc") in ("Y16", "Z16") for s in streams):
        return "supported", "This is a MIRACO in PC mode, which PointYoink supports. Try a Y16 camera view to check its depth."
    if is_miraco: return "supported", ("This is a MIRACO in PC mode, which PointYoink supports, but its depth sent nothing during this test. "
                                       "This happens after it has scanned on its own screen. Leave PC mode on the scanner, pick it again, and test again.")
    if is_range and det.get("sizes") and "Y16 640x800" not in det["sizes"] and "Y16 640x1024" in det["sizes"]:
        return "supported", ("This is a Revopoint INSPIRE 2. PointYoink scans with it: support is new, so please send this report"
                             + (", and tell us how a scan goes." if depth else ". Its depth sent nothing in this test; a scan in PointYoink turns its projector on."))
    if is_range and det.get("sizes") and "Y16 640x800" not in det["sizes"]:     # an INSPIRE 2 has the RANGE's USB id but not its depth view
        return ("promising" if depth else "capture"), (
            "It has the RANGE's USB id (2207:110c) but not the RANGE's Y16 640x800 depth view, so it is another Revopoint model on the "
            "same chip (it looks like %s). PointYoink does not support it yet: please send this report."
            % ("a MetroX" if "Y16 1600x3600" in det["sizes"] else "an INSPIRE 2" if "Y16 640x1024" in det["sizes"] else "one we have not seen"))
    if is_range and depth: return "supported", "This is a Revopoint RANGE, and its depth stream works. PointYoink supports it."
    if is_range: return "supported", ("This is a Revopoint RANGE, which PointYoink supports. Its depth comes in the Y16 640x800 view; "
                                      "the other Y16 sizes carry none.")
    real = sorted(set(det.get("fourccs", [])) & DEPTH_FOURCCS)
    if real: return "promising", ("Its camera offers a standard depth format (%s), like Intel RealSense or Orbbec cameras. PointYoink could "
                                  "most likely read it directly: please send this report." % ", ".join(real))
    if depth: return "promising", "Your scanner sends depth-like data on its own. PointYoink could probably learn to read it: please send this report."
    if empty16 or pictures:
        return "capture", ("Found it: it streams%s, but no depth comes out by itself. It most likely needs start commands that only its "
                           "Windows app sends. A short USB capture made on Windows would show them." % (" pictures" if pictures else ""))
    if not streams and (VIDEO_CLASS not in dev["classes"] and "ff" in dev["classes"] or det.get("unclaimed")):
        return "capture", ("Found it, but it does not act like a camera: it talks its own USB language. A short USB capture made on Windows, "
                           "while its own app scans, is the only way to learn it.")
    if det.get("storage"): return "files", "It shows up as a USB drive. PointYoink's Import may be able to copy its scans from there; please send this report."
    if det.get("serial_ports") and not streams:
        return "capture", ("Found it: it has a serial (command) port but no camera here. Its own app probably sends start commands over it; "
                           "a short USB capture made on Windows would show them.")
    if mtp_folders: return "files", "Your scanner offers file transfer only. PointYoink's Import may be able to copy its projects; please send this report."
    if streams: return "capture", "Found it, but its streams sent nothing readable. A short USB capture made on Windows would show how its own app starts it."
    return "nothing", "Found a USB device, but it offers no camera or file transfer here. Check that the scanner is on and in its PC or USB mode."


# ---------------------------------------------------------------- USB details: everything a developer asks first, read from sysfs only
DEPTH_FOURCCS = {"Z16", "INVZ", "INZI", "INVR", "INRI", "Y12I", "Y8I", "Z16H"}       # RealSense, Orbbec, Kinect-style real depth or stereo IR pairs
EP_TYPES = ("control", "isochronous", "bulk", "interrupt")


def parse_descriptors(blob):
    """Interfaces, endpoints and UVC extension units from a raw USB configuration descriptor blob."""
    out = dict(interfaces=[], xu=[]); i = 0; cur = None
    while i + 2 <= len(blob):
        n, t = blob[i], blob[i + 1]
        if n < 2: break
        x = blob[i:i + n]
        if t == 4 and n >= 9:
            cur = dict(number=x[2], alt=x[3], cls="%02x/%02x/%02x" % (x[5], x[6], x[7]), endpoints=[]); out["interfaces"].append(cur)
        elif t == 5 and n >= 7 and cur is not None:
            cur["endpoints"].append(dict(address="0x%02x" % x[2], type=EP_TYPES[x[3] & 3], max_packet=x[4] | (x[5] << 8) & 0x7ff))
        elif t == 0x24 and n >= 22 and cur is not None and cur["cls"].startswith("0e/01") and x[2] == 0x06:     # UVC extension unit
            g = x[4:20]
            guid = "%02x%02x%02x%02x-%02x%02x-%02x%02x-%s-%s" % (g[3], g[2], g[1], g[0], g[5], g[4], g[7], g[6], g[8:10].hex(), g[10:16].hex())
            out["xu"].append(dict(unit=x[3], guid=guid, controls=x[20], interface=cur["number"]))
        i += n
    return out


def usb_details(usb_id, root="/sys/bus/usb/devices", mounts="/proc/mounts"):
    """What the PC can see about one device without touching it: interfaces (and which have no driver), endpoints, extension
    units, serial ports, storage, the formats its cameras offer, and whether a USB 3 device runs at USB 2 speed."""
    d = os.path.join(root, usb_id); out = dict(interfaces=[], xu=[], unclaimed=[], serial_ports=[], storage=[], fourccs=[], warnings=[])
    try:
        with open(os.path.join(d, "descriptors"), "rb") as f: blob = f.read()
        out.update(parse_descriptors(blob)); out["raw"] = blob.hex()
    except OSError: pass
    for intf in sorted(glob.glob(os.path.join(d, usb_id + ":*"))):
        num = int(read(os.path.join(intf, "bInterfaceNumber")) or "0", 16)
        drv = os.path.basename(os.path.realpath(os.path.join(intf, "driver"))) if os.path.exists(os.path.join(intf, "driver")) else ""
        for it in out["interfaces"]:
            if it["number"] == num: it["driver"] = drv
        if not drv: out["unclaimed"].append(num)
        out["serial_ports"] += ["/dev/" + os.path.basename(t) for t in glob.glob(os.path.join(intf, "tty", "*")) + glob.glob(os.path.join(intf, "tty*")) if os.path.basename(t) != "tty"]
        out["storage"] += ["/dev/" + os.path.basename(b) for b in glob.glob(os.path.join(intf, "host*", "target*", "*", "block", "*"))]
    out["unclaimed"] = sorted(set(out["unclaimed"])); out["serial_ports"] = sorted(set(out["serial_ports"]))
    if out["storage"]:
        try:
            with open(mounts) as f: m = [l.split()[:2] for l in f]
            out["mounted"] = [mp.replace("\040", " ") for dev, mp in m if any(dev.startswith(b) for b in out["storage"])]
        except OSError: pass
    ver = read(os.path.join(d, "version")).strip(); speed = read(os.path.join(d, "speed"))
    out["usb_version"] = ver
    if ver and ver.split(".")[0] >= "3" and speed in ("480", "12", "1.5"):
        out["warnings"].append("It is a USB 3 device running at USB 2 speed: plug it straight into a blue (USB 3) port, with its own cable.")
    for n in video_nodes(usb_id):
        try:
            fm = node_formats(n["dev"]) or []
            out["fourccs"] += [f for f, _s in fm]; out.setdefault("sizes", []).extend("%s %s" % (f, sz) for f, sz in fm)
        except Exception: pass
        if not out.get("firmware"):
            try: out["firmware"] = firmware(n["dev"], read(os.path.join(d, "idVendor")).strip())
            except Exception: pass
    out["fourccs"] = sorted(set(out["fourccs"]))
    return out


def firmware(dev, vendor):
    """The version text a scanner's camera reports about itself, e.g. 'v2.3.103.20231212|v301.2.15.1204', or '' when it
    has none we know how to ask for. Two standard UVC read queries (GET_LEN, GET_CUR): nothing is written to the scanner."""
    where = FIRMWARE_XU.get((vendor or "").lower())
    if not where: return ""
    import ctypes, fcntl

    class Query(ctypes.Structure):
        _fields_ = [("unit", ctypes.c_uint8), ("selector", ctypes.c_uint8), ("query", ctypes.c_uint8), ("size", ctypes.c_uint16), ("data", ctypes.POINTER(ctypes.c_uint8))]

    def ask(fd, kind, size):
        buf = (ctypes.c_uint8 * size)(); fcntl.ioctl(fd, 0xC0107521, Query(where[0], where[1], kind, size, buf)); return bytes(buf)     # UVCIOC_CTRL_QUERY
    try: fd = os.open(dev, os.O_RDWR | os.O_NONBLOCK)
    except OSError: return ""
    try:
        size = int.from_bytes(ask(fd, 0x85, 2), "little")                    # GET_LEN
        if not 0 < size <= 512: return ""
        text = ask(fd, 0x81, size).split(b"\0")[0].decode("ascii", "replace").strip()     # GET_CUR
    except OSError: return ""
    finally: os.close(fd)
    return text if re.fullmatch(r"v?\d+(\.\d+)+[\w.|\- ]{0,80}", text) else ""        # a version, not some other control's bytes


def details_text(det):
    """The USB details as report lines."""
    out = ["USB details:"]
    for it in det.get("interfaces", []):
        eps = ", ".join("%s %s %d" % (e["address"], e["type"], e["max_packet"]) for e in it["endpoints"]) or "no endpoints"
        out.append("  interface %d alt %d  class %s  driver: %s  [%s]" % (it["number"], it["alt"], it["cls"], it.get("driver") or "NONE", eps))
    if not det.get("interfaces"): out.append("  (none)")
    for x in det.get("xu", []): out.append("  extension unit %d on interface %d: %s (%d controls)" % (x["unit"], x["interface"], x["guid"], x["controls"]))
    if det.get("unclaimed"): out.append("  no Linux driver on interface(s): %s" % ", ".join(map(str, det["unclaimed"])))
    if det.get("serial_ports"): out.append("  serial ports: " + ", ".join(det["serial_ports"]))
    if det.get("storage"): out.append("  shows up as a drive: %s%s" % (", ".join(det["storage"]), (" mounted as " + ", ".join(os.path.basename(m.rstrip("/")) for m in det["mounted"])) if det.get("mounted") else ""))
    if det.get("fourccs"): out.append("  camera formats: " + ", ".join(det["fourccs"]))
    if det.get("firmware"): out.append("  camera firmware, read from the scanner: " + det["firmware"])
    out += ["  WARNING: " + w for w in det.get("warnings", [])]
    if det.get("raw"): out.append("  raw descriptors: " + det["raw"])
    return out


# ---------------------------------------------------------------- the scanner's own button: listen only, never write
def device_inputs(usb_id, input_root="/sys/class/input", hid_root="/sys/class/hidraw"):
    """Nodes a USB device reports button presses on: input event nodes (e.g. the UVC camera button) and raw HID nodes."""
    out = []
    for root, pat, kind in ((input_root, "event*", "input"), (hid_root, "hidraw*", "hid")):
        for n in sorted(glob.glob(os.path.join(root, pat))):
            if ("/%s:" % usb_id) in os.path.realpath(os.path.join(n, "device")): out.append(dict(dev="/dev/" + os.path.basename(n), kind=kind))
    return out


class ButtonWatch:
    """Reads (never writes) a device's input and HID nodes and remembers what came in. poll() returns new events as text."""
    def __init__(self, nodes):
        self.fds = {}; self.blocked = []
        for n in nodes:
            try: self.fds[os.open(n["dev"], os.O_RDONLY | os.O_NONBLOCK)] = n
            except OSError as e: self.blocked.append("%s (%s)" % (n["dev"], e.strerror))
        self.seen = []

    def poll(self):
        import select, struct
        new = []
        if not self.fds: return new
        ready, _, _ = select.select(list(self.fds), [], [], 0)
        for fd in ready:
            n = self.fds[fd]
            try: data = os.read(fd, 4096)
            except OSError: continue
            if n["kind"] == "input":
                for i in range(0, len(data) - 23, 24):
                    _s, _us, typ, code, val = struct.unpack_from("<qqHHi", data, i)
                    if typ == 1: new.append("key %d %s" % (code, {1: "pressed", 0: "released", 2: "held"}.get(val, val)))
            elif data: new.append("HID message %s" % data[:16].hex(" "))
        self.seen += new
        return new

    def close(self):
        for fd in self.fds: os.close(fd)
        self.fds = {}


if __name__ == "__main__":
    sys.exit(main())
