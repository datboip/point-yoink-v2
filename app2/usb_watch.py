#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""The small part of "Record Revo Scan" that runs as administrator: it listens to one USB device and writes what it hears
to its standard output. Python standard library only; it imports nothing from the app.

It only listens (Linux usbmon). It never sends anything to a device, writes no files and runs no shell. As administrator
it loads the usbmon module if needed and opens the one bus; then it goes on as the user who started it.

usage: usb_watch.py BUS DEVICE       two numbers, as lsusb shows them

It stops when its standard input closes, on Ctrl+C, after 5 minutes, or after 256 MB. If the device is unplugged and
comes back on the same bus it is followed (it gets a new number).

Output: the line "PYK-USB 1", then frames: one letter, the length (4 bytes, little endian), the content.
  E  one usbmon event: its 64-byte header as the kernel gives it, then the data
  J  a note as JSON: {"s": "ready" | "devices" | "tick" | "end" | "error", ...}
Picture data stays out: isochronous transfers, and bulk transfers over 4 KB, come as their header alone."""
import ctypes, errno, fcntl, json, os, re, select, signal, stat, struct, subprocess, sys, time

MAGIC = b"PYK-USB 1\n"
SECONDS = 300
BYTES = 256 << 20
KEEP = 65536                    # a control transfer cannot be longer than this
SMALL = 4096                    # a bulk transfer up to this size may be a command or a reply
RINGS = (65536, 32768, 16384, 8192, 1200)       # KB, the biggest one Linux takes: many versions allow no more than 1200
SYSFS = "/sys/bus/usb/devices"
# Documentation/usb/usbmon.rst and drivers/usb/mon/mon_bin.c
HEADER = 64                     # struct usbmon_packet, as MON_IOCX_GETX returns it
ISO, INTERRUPT, CONTROL, BULK = 0, 1, 2, 3
GET = struct.Struct("@PPN")     # struct mon_get_arg {hdr, data, alloc}
def _ioc(way, nr, size): return way << 30 | size << 16 | 0x92 << 8 | nr
MON_IOCG_STATS = _ioc(2, 3, 8)
MON_IOCT_RING_SIZE = _ioc(0, 4, 0)
MON_IOCX_GETX = _ioc(1, 10, GET.size)


class Stop(Exception):
    """Cannot start: the reason, as one word the app knows."""


def numbers(argv):
    """(bus, device) from the command line, or Stop: nothing but two plain numbers from 1 to 127 gets through."""
    if len(argv) != 2 or not all(re.fullmatch(r"[1-9][0-9]{0,2}", a, re.ASCII) and int(a) <= 127 for a in argv): raise Stop("args")
    return int(argv[0]), int(argv[1])


def read(path):
    try:
        with open(path) as f: return f.read().strip()
    except (OSError, ValueError): return ""


def devices(root=SYSFS):
    """Every USB device now: [{bus, dev, vendor, product, serial}]. Only reads what Linux already knows about them."""
    out = []
    try: names = os.listdir(root)
    except OSError: return out
    for n in names:
        d = os.path.join(root, n); bus, dev = read(os.path.join(d, "busnum")), read(os.path.join(d, "devnum"))
        if ":" in n or not bus.isdigit() or not dev.isdigit(): continue
        out.append(dict(bus=int(bus), dev=int(dev), **{k: read(os.path.join(d, f)) for k, f in (("vendor", "idVendor"), ("product", "idProduct"), ("serial", "serial"))}))
    return out


def same(a, b):
    """The same scanner: maker and serial number (some show up as several USB parts); without a serial, maker and product."""
    if a["vendor"] != b["vendor"]: return False
    return a["serial"] == b["serial"] if a["serial"] or b["serial"] else a["product"] == b["product"]


def load_module():
    """Load usbmon, by its fixed path and without a shell."""
    for p in ("/usr/sbin/modprobe", "/sbin/modprobe", "/usr/bin/modprobe", "/bin/modprobe"):
        if os.path.exists(p):
            try: subprocess.run([p, "usbmon"], stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=20)
            except (OSError, subprocess.TimeoutExpired): pass
            return


def open_bus(bus, dev_dir="/dev", load=load_module, loaded=lambda: os.path.exists("/sys/class/usbmon"), wait=3.0):
    """The open usbmon device of one bus, or Stop with the reason."""
    path = os.path.join(dev_dir, "usbmon%d" % bus)
    if not os.path.exists(path):
        load(); end = time.monotonic() + wait
        while not os.path.exists(path) and time.monotonic() < end: time.sleep(0.05)
    try: fd = os.open(path, os.O_RDONLY | os.O_NONBLOCK | os.O_CLOEXEC | os.O_NOFOLLOW)
    except FileNotFoundError: raise Stop("nodev" if loaded() else "module")
    except PermissionError: raise Stop("denied")
    except OSError: raise Stop("nodev")
    if not stat.S_ISCHR(os.fstat(fd).st_mode): os.close(fd); raise Stop("nodev")
    return fd


def drop_admin(env=os.environ):
    """Go on as the user who asked (pkexec and sudo say who): the bus is open, nothing else needs an administrator."""
    if os.geteuid() != 0: return
    uid = env.get("PKEXEC_UID") or env.get("SUDO_UID") or ""
    if not uid.isdigit() or int(uid) == 0: return
    import pwd
    try: gid = pwd.getpwuid(int(uid)).pw_gid
    except KeyError: return
    os.setgroups([]); os.setgid(gid); os.setuid(int(uid))


class Monitor:
    """One open usbmon device."""
    def __init__(self, fd):
        self.fd = fd; self.lost = 0; self.hdr = ctypes.create_string_buffer(HEADER); self.buf = ctypes.create_string_buffer(KEEP)
        self.arg = GET.pack(ctypes.addressof(self.hdr), ctypes.addressof(self.buf), KEEP)
        for kb in RINGS:                                                    # pictures pass through the kernel's buffer too: the default 300 KB is a few of them
            try: fcntl.ioctl(fd, MON_IOCT_RING_SIZE, kb << 10); break
            except OSError: continue

    def fileno(self): return self.fd

    def get(self):
        """(header, data) of the next event, or None when there is none right now."""
        try: fcntl.ioctl(self.fd, MON_IOCX_GETX, self.arg)
        except OSError as e:
            if e.errno in (errno.EAGAIN, errno.EINTR): return None
            raise
        head = self.hdr.raw; return head, ctypes.string_at(self.buf, min(KEEP, struct.unpack_from("=I", head, 36)[0]))

    def dropped(self):
        """How many events the kernel had no room for, so far."""
        try: self.lost += struct.unpack("=II", fcntl.ioctl(self.fd, MON_IOCG_STATS, bytes(8)))[1]
        except OSError: pass
        return self.lost


def frame(kind, body): return kind + struct.pack("<I", len(body)) + body
def note(**what): return frame(b"J", json.dumps(what).encode())


def trim(head, data):
    """The event without picture data."""
    kind = head[9]; length = struct.unpack_from("=I", head, 32)[0]
    return head + (b"" if kind == ISO or kind == BULK and length > SMALL else data)


def watch(mon, bus, dev, write, stdin, find=devices, seconds=SECONDS, most=BYTES, every=0.5):
    """Pass on the events of one scanner until told to stop. write(bytes) sends them; stdin is a file number. Says why it ended."""
    all_ = find(); who = next((d for d in all_ if (d["bus"], d["dev"]) == (bus, dev)), None)
    if who is None: raise Stop("gone")
    mine = lambda ds: sorted((d["dev"], d["product"]) for d in ds if d["bus"] == bus and same(d, who))
    away = lambda ds: {(d["bus"], d["dev"]) for d in ds if d["bus"] != bus and same(d, who)}
    now = mine(all_); before = away(all_); wanted = {n for n, _p in now}; sent = 0; t0 = look = time.monotonic(); why = ""
    write(note(s="ready", devices=now))
    poll = select.poll(); poll.register(mon.fileno(), select.POLLIN); poll.register(stdin, select.POLLIN)
    while not why:
        for fd, _ev in poll.poll(200):
            if fd != stdin: continue
            try: said = os.read(stdin, 4096)
            except OSError: said = b""
            if not said: why = "stopped"
        out = []
        for _ in range(2000):                                               # then look at the clock and the input again
            got = mon.get()
            if got is None: break
            if got[0][11] in wanted: out.append(frame(b"E", trim(*got)))
        t = time.monotonic()
        if t - look >= every:
            look = t; ds = find(); is_ = mine(ds)
            if is_ != now: now = is_; wanted = {n for n, _p in now}; out.append(note(s="devices", devices=now))
            if not any(d["bus"] == bus for d in ds): why = why or "busgone"      # its root hub is always there while the bus is
            elif not now and away(ds) - before: why = why or "moved"
            out.append(note(s="tick", dropped=mon.dropped()))
        if out: out = b"".join(out); sent += len(out); write(out)
        if t - t0 >= seconds: why = why or "time"
        elif sent >= most: why = why or "size"
    write(note(s="end", why=why, dropped=mon.dropped())); return why


def main(argv=None):
    def write(b):
        while b: b = b[os.write(1, b):]
    signal.alarm(SECONDS + 60)                                              # ends it even when nobody reads its output any more
    try:
        write(MAGIC)
        try:
            bus, dev = numbers(sys.argv[1:] if argv is None else argv)
            if not any((d["bus"], d["dev"]) == (bus, dev) for d in devices()): raise Stop("gone")
            fd = open_bus(bus); drop_admin(); watch(Monitor(fd), bus, dev, write, 0)
        except Stop as e: write(note(s="error", why=str(e))); return 3
        except KeyboardInterrupt: write(note(s="end", why="stopped"))
        except BrokenPipeError: raise
        except OSError as e: write(note(s="error", why="lost", errno=e.errno)); return 3
    except (BrokenPipeError, KeyboardInterrupt): pass                       # the app went away: nothing left to do
    return 0


if __name__ == "__main__":
    sys.exit(main())
