# SPDX-License-Identifier: AGPL-3.0-or-later
"""Record what a scanner's own app (Revo Scan under Wine) sends to the scanner over USB, on this PC.

app2/usb_watch.py listens as administrator and passes on the raw events; everything else happens here as the normal user:
pairing them into transfers, leaving out picture data, taking out the serial number, and writing one zip. Nothing here
ever opens or sends anything to the scanner."""
import glob, json, os, re, select, shlex, shutil, struct, subprocess, tempfile, threading, time, zipfile

from app2 import scanner_check as sc, usb_watch as uw

HELPER = os.path.abspath(uw.__file__)
EVENT = struct.Struct("=QBBBBHBBqiiII8siiII")       # struct usbmon_packet, 64 bytes
KINDS = {uw.ISO: "isochronous", uw.INTERRUPT: "interrupt", uw.CONTROL: "control", uw.BULK: "bulk"}
REPLIES = ("ff", "0a", "03", "02")      # interface classes whose small bulk replies are kept; the rest (camera, drive, file transfer) are counted
PICTURES = 200000               # bytes from one camera that count as real pictures
MOST = 96 << 20                 # stop when the file gets this big
CAM_ID = re.compile(r"Cam([A-Z0-9]{6,})")       # camera names can end in the serial number, as in scanner_check.hide_ids
ABOUT = [
    "USB traffic between a 3D scanner and its own app, recorded with Linux usbmon. One JSON object per line; the first line is this header.",
    "Times (t, t0, t1, took) are in seconds from the first event. All data is hexadecimal, bytes in the order they were sent.",
    "row=transfer: one finished transfer, written when it finished. n is its place by finish, t when it started, took how long it ran.",
    "  type control, interrupt or bulk; ep is the endpoint address; dir is out (computer to scanner) or in (scanner to computer).",
    "  setup is the 8-byte USB setup packet: bmRequestType, bRequest, wValue, wIndex, wLength (the last three little endian).",
    "  UVC camera controls: bRequest 01 = SET_CUR, 81 = GET_CUR, 85 = GET_LEN; wValue high byte = selector, wIndex high byte = unit, low byte = interface.",
    "  status is the Linux result (0 = fine, -32 = refused by the scanner, -2 or -104 = canceled); length is what was really moved.",
    "  missing: how many bytes of data were left out of data. unfinished: it had not finished when the recording ended.",
    "row=video: picture transfers on one endpoint, counted and never stored: transfers, packets, bytes, smallest, largest, errors, from t0 to t1.",
    "  A new video row starts at least every second and after each command, so the order against the commands is kept.",
    "row=note: something that happened, for example the scanner was unplugged. row=end: why it stopped, and how many events were lost.",
    "dev is the scanner's USB device number (it changes when the scanner is plugged in again).",
    "The serial number, where it was found, is replaced with X of the same length. Other private data may still be in here.",
]
PRIVATE = "It can hold your scanner's calibration, and maybe other private data. Send it privately, as a private share link, never in a public post."
UNMASKED = "Your scanner's serial number may still be in this file, so do not send it. Free up some space on the disk, then record again."


# ---------------------------------------------------------------- the serial number
class Mask:
    """Replaces known codes with X of the same length: plain text or UTF-16, upper or lower case."""
    def __init__(self, *codes): self.codes = []; self.add(*codes)

    def add(self, *codes):
        """True when one of them is new."""
        new = [c.lower() for c in codes if c and len(c) >= 4 and c.isascii() and c.lower() not in self.codes and set(c.lower()) != {"x"}]
        self.codes = sorted(set(self.codes + new), key=len, reverse=True); return bool(new)

    def data(self, b):
        for code in self.codes:
            for enc in ("ascii", "utf-16-le", "utf-16-be"):
                find, low = code.encode(enc), b.lower()
                at = low.find(find)
                while at >= 0: b = b[:at] + ("X" * len(code)).encode(enc) + b[at + len(find):]; at = low.find(find, at + len(find))
        return b

    def text(self, t):
        for code in self.codes: t = re.sub(re.escape(code), "X" * len(code), t, flags=re.I)
        return re.sub(r"\*{2,}[A-Za-z0-9]{4}\b", lambda m: "X" * len(m.group()), t)     # the report keeps the last 4 characters; this file does not

    def header(self, h):
        """The first line: its names as text and its descriptors as bytes. Its numbers and dates stay, even when the serial number is short."""
        return dict(h, scanner=dict(h["scanner"], **{k: self.text(h["scanner"][k]) for k in ("maker", "name")}),
                    parts=[dict(p, descriptors=self.data(bytes.fromhex(p["descriptors"])).hex()) for p in h["parts"]])


# ---------------------------------------------------------------- events to transfers
def usb_part(usb_id, root="/sys/bus/usb/devices"):
    """What is needed to read one USB part's traffic, from sysfs: {product, serial, classes: {endpoint: interface class}, cameras: [endpoint], units, raw}."""
    d = os.path.join(root, usb_id)
    try:
        with open(os.path.join(d, "descriptors"), "rb") as f: raw = f.read()
    except OSError: raw = b""
    p = sc.parse_descriptors(raw)
    names = [sc.read(i) for i in glob.glob(os.path.join(d, usb_id + ":*", "interface"))] + [sc.read(os.path.join(d, "product"))]
    return dict(product=sc.read(os.path.join(d, "idProduct")), serial=sc.read(os.path.join(d, "serial")), raw=raw.hex(),
                classes={int(e["address"], 16): i["cls"][:2] for i in p["interfaces"] for e in i["endpoints"]},
                cameras=sorted({int(e["address"], 16) for i in p["interfaces"] if i["cls"].startswith("0e/02") for e in i["endpoints"] if int(e["address"], 16) & 0x80}),
                units=sorted({x["unit"] for x in p["xu"]}), codes=[c for n in names for c in CAM_ID.findall(n)])


class Traffic:
    """Takes the helper's output in any pieces and calls write(row) for each finished transfer. Keeps the live counts."""
    def __init__(self, parts, write):
        self.parts = {p["product"]: p for p in parts}; self.write = write; self.mask = Mask(*[c for p in parts for c in [p["serial"]] + p["codes"]])
        self.buf = b""; self.begun = False; self.pending = {}; self.video = {}; self.product = {}; self.t0 = None; self.last = 0.0
        self.n = self.commands = self.own = self.picture_bytes = self.dropped = 0; self.sent = {}; self.big = set(); self.serial_at = {}
        self.ready = False; self.gone = False; self.error = ""; self.why = ""; self.bad = False
        for p in parts:                                                     # byte 16 of the device descriptor: which text holds the serial number
            raw = bytes.fromhex(p["raw"][:36]); self.serial_at[p["product"]] = raw[16] if len(raw) == 18 else 0

    def feed(self, data):
        self.buf += data
        if not self.begun:
            if len(self.buf) < len(uw.MAGIC): return
            if not self.buf.startswith(uw.MAGIC): self.bad = True; self.buf = b""; return
            self.begun = True; self.buf = self.buf[len(uw.MAGIC):]
        at = 0
        while len(self.buf) - at >= 5:
            size = struct.unpack_from("<I", self.buf, at + 1)[0]
            if len(self.buf) - at < 5 + size: break
            kind, body = self.buf[at:at + 1], self.buf[at + 5:at + 5 + size]; at += 5 + size
            if kind == b"E" and size >= EVENT.size: self.event(EVENT.unpack_from(body), body[EVENT.size:])
            elif kind == b"J": self.said(json.loads(body))
        self.buf = self.buf[at:]

    def said(self, m):
        s = m.get("s"); self.dropped = m.get("dropped", self.dropped)
        if s in ("ready", "devices"):
            self.product.update({d: p for d, p in m["devices"]})
            if s == "ready": self.ready = True
            else:
                gone = not m["devices"]; self.flush_video()
                self.write(dict(row="note", t=self.last, text="The scanner is no longer on USB." if gone else "The scanner's USB parts changed.", devices=[d for d, _p in m["devices"]]))
                self.gone = gone
        elif s == "end": self.why = m.get("why", "")
        elif s == "error": self.error = m.get("why", "lost")

    def when(self, sec, usec):
        t = sec + usec / 1e6
        if self.t0 is None: self.t0 = t
        self.last = round(t - self.t0, 6); return self.last

    def event(self, e, data):
        urb, typ, kind, ep, dev, _bus, fs, _fd, sec, usec, status, length, _cap, setup, _i, _sf, _fl, _nd = e
        typ = chr(typ); t = self.when(sec, usec)
        if kind not in KINDS or typ not in "SCE": return
        if self.counted(kind, ep, dev, length, typ):
            if typ != "S": self.pending.pop(urb, None); self.count(kind, ep, dev, t, length if typ == "C" else 0, struct.unpack_from("=i", setup, 4)[0] if kind == uw.ISO else 1, status)
            return
        if typ == "S":
            old = self.pending.pop(urb, None)
            if old: self.finish(old, None)                                  # its end was lost
            self.pending[urb] = dict(t=t, kind=kind, ep=ep, dev=dev, asked=length, setup=setup if kind == uw.CONTROL and not fs else b"", data=data)
            return
        s = self.pending.pop(urb, None) or dict(t=None, kind=kind, ep=ep, dev=dev, asked=None, setup=b"", data=b"")
        self.finish(s, dict(t=t, status=status, length=length if typ == "C" else 0, data=data))

    def counted(self, kind, ep, dev, length, typ):
        """True for picture and file data, which is counted and not kept."""
        if kind in (uw.CONTROL, uw.INTERRUPT): return False
        cls = self.parts.get(self.product.get(dev), {}).get("classes", {}).get(ep, "")
        if kind == uw.ISO or cls in ("0e", "08", "06"): return True
        if ep & 0x80 and typ == "S": return False                           # only asks: how much came shows when it ends
        if length > 4 * uw.SMALL: self.big.add((dev, ep))
        return length > uw.SMALL or bool(ep & 0x80) and (cls not in REPLIES or (dev, ep) in self.big)

    def count(self, kind, ep, dev, t, length, packets, status):
        v = self.video.get((dev, ep))
        if v and t - v["t0"] >= 1.0: self.flush_video((dev, ep)); v = None
        if v is None:
            v = self.video[(dev, ep)] = dict(row="video", dev=dev, ep="0x%02x" % ep, type=KINDS[kind], t0=t, t1=t, transfers=0, packets=0, bytes=0, smallest=length, largest=length, errors=0)
        v["t1"] = t; v["transfers"] += 1; v["packets"] += max(packets, 0); v["bytes"] += length; v["errors"] += status != 0
        v["smallest"] = min(v["smallest"], length); v["largest"] = max(v["largest"], length)
        if ep & 0x80 and length > 64 * max(packets, 1):                     # an idle camera sends 12-byte headers with no picture behind them
            self.picture_bytes += length
            p = self.sent.setdefault((self.product.get(dev), ep), dict(bytes=0, secs=0.0, last=t))
            p["bytes"] += length; p["secs"] += min(max(t - p["last"], 0), 1.0); p["last"] = t      # a pause is not counted as pictures

    def flush_video(self, key=None):
        for k in [key] if key else list(self.video): self.write(self.video.pop(k))

    def finish(self, s, c):
        out = not (s["setup"][0] if s["setup"] else s["ep"]) & 0x80; data = s["data"] if out else c["data"] if c else b""
        length = c["length"] if c else s["asked"] or 0
        setup = s["setup"]; product = self.product.get(s["dev"])
        if setup and setup[:2] == b"\x80\x06" and data: data = self.text_reply(setup, data, product)
        if out and (s["kind"] != uw.CONTROL or setup and setup[0] & 0x60):  # not the plain USB housekeeping every device gets
            self.flush_video(); self.commands += 1
            units = self.parts.get(product, {}).get("units") or []
            if s["kind"] != uw.CONTROL or setup[0] & 0x60 == 0x40 or setup[0] & 0x1f == 1 and (setup[1] == 9 or setup[5] and (setup[5] in units or not units)):     # 9: a HID SET_REPORT
                if c and c["status"] == 0:                                  # not one the scanner refused
                    self.own += 1
                    if self.own == 1: self.sent = {}                        # only pictures after it say something about a start
        self.n += 1; row = dict(row="transfer", n=self.n, t=s["t"] if s["t"] is not None else c["t"], dev=s["dev"], type=KINDS[s["kind"]], ep="0x%02x" % s["ep"], dir="out" if out else "in")
        if setup: row["setup"] = setup.hex()
        if c: row.update(took=round(c["t"] - s["t"], 6) if s["t"] is not None else None, status=c["status"])
        else: row["unfinished"] = True
        row.update(asked=s["asked"], length=length, data=self.mask.data(data).hex())
        if (s["asked"] or 0 if out else length) > len(data): row["missing"] = (s["asked"] if out else length) - len(data)
        self.write(row)

    def text_reply(self, setup, data, product):
        """A USB descriptor reply: learn where the serial number is and what it says, and blank it out."""
        index, what = setup[2], setup[3]
        if what == 1 and len(data) >= 17: self.serial_at[product] = data[16]
        if what != 3 or not index or len(data) < 4: return data
        text = data[2:].decode("utf-16-le", "replace").rstrip("\0")
        if index == self.serial_at.get(product): self.mask.add(text); return data[:2] + ("X" * (len(data) // 2)).encode("utf-16-le")[:len(data) - 2]
        self.mask.add(*CAM_ID.findall(text)); return data

    def close(self):
        for s in list(self.pending.values()): self.finish(s, None)
        self.pending = {}; self.flush_video()

    def cameras(self):
        """(how many of the scanner's cameras sent pictures, how many it has); once the maker's own commands came, only pictures after them."""
        on = {k for k, p in list(self.sent.items()) if p["bytes"] > PICTURES}
        return len(on), len(on | {(n, ep) for n, p in self.parts.items() for ep in p["cameras"]})

    def seconds(self):
        """How long every camera has sent pictures: 0 while one of them is silent."""
        on, all_ = self.cameras(); return min([p["secs"] for p in list(self.sent.values()) if p["bytes"] > PICTURES], default=0.0) if on == all_ else 0.0

    def scan_started(self):
        """The maker's own commands, then pictures from every camera: with one silent, the start of the depth camera may be what is missing."""
        on, all_ = self.cameras(); return self.own > 0 and 0 < on == all_


def mask_file(src, write, mask):
    """The finished recording once more, with every code learned on the way, also where one was split over several replies."""
    streams = {}; where = []
    key = lambda r: (r["dev"], r["ep"], r["dir"], r.get("setup"))
    with open(src) as f:
        for line in f:
            try: r = json.loads(line)
            except ValueError: where.append(None); continue                 # a line cut short
            if r.get("row") != "transfer": where.append(None); continue
            s = streams.setdefault(key(r), bytearray()); b = bytes.fromhex(r["data"]); where.append(len(s)); s += b
    streams = {k: mask.data(bytes(v)) for k, v in streams.items()}
    with open(src) as f:
        for line, at in zip(f, where):
            if at is None:
                try: r = json.loads(line)
                except ValueError: continue
                write(json.dumps(mask.header(r)) + "\n" if r.get("row") == "header" else line); continue
            r = json.loads(line); n = len(r["data"]) // 2; r["data"] = streams[key(r)][at:at + n].hex(); write(json.dumps(r) + "\n")


# ---------------------------------------------------------------- the recording
PROBLEMS = {   # why: (heading, what to do)
    "nopkexec": ("This computer cannot show the password window", "The program for it (pkexec) is not installed. You can start the recording from a terminal instead."),
    "noagent": ("The password window did not open", "Linux has no password window running here. You can start the recording from a terminal instead."),
    "refused": ("The password was not accepted", "Try again with the password of an administrator of this computer, or start the recording from a terminal."),
    "dismissed": ("The password window was closed", "Nothing was recorded. Linux only lets an administrator watch USB, so the recording needs the password."),
    "nopython": ("Python is missing", "The recording needs this computer's own Python 3 (the python3 package). Install it, then try again."),
    "module": ("USB recording is not available", "Linux could not load its USB recording part (usbmon). If the system was updated lately, restart the computer and try again."),
    "nodev": ("This USB port cannot be recorded", "Linux gave no recording device for it. Restart the computer, or use another USB port, then try again."),
    "denied": ("Linux does not allow it", "This computer's security settings block USB recording, even for an administrator."),
    "gone": ("The scanner is not there", "It is not on USB any more. Plug it in, wait until it shows up, then try again."),
    "busy": ("PointYoink is still using the scanner", "Close PointYoink, unplug the scanner, plug it in again, then open this test and try again."),
    "write": ("Could not write the file", "Check that your disk has room and that the folder can be written, then try again."),
    "failed": ("The recording did not start", "Something went wrong while starting it. Try again, or start it from a terminal."),
}
TERMINAL = ("nopkexec", "noagent", "refused", "dismissed", "failed")        # a terminal gets around these
ENDED = {
    "stopped": "", "time": "It stopped by itself after 5 minutes, the longest it runs.", "size": "It stopped by itself because the file got too big.",
    "moved": "The scanner came back on another USB connection, so the recording stopped there. Keep it in one port and record again.",
    "busgone": "The USB port went away, so the recording stopped there. Try another port and record again.",
    "cut": "The recording broke off early. What came in until then is saved.", "write": "The disk is full or the folder went away, so the recording stopped there.",
}


def can_record(dev, det):
    """Offered for a scanner PointYoink does not support: not a MIRACO, and not a RANGE (told apart by its depth view)."""
    if not dev: return False
    if (dev["vendor"], dev["product"]) == (sc.MIRACO["vendor"], sc.MIRACO["product_ids"][0]): return False
    return (dev["vendor"], dev["product"]) != sc.RANGE_ID or "Y16 640x800" not in (det or {}).get("sizes", [])


def app_name(dev): return "Revo Scan" if dev and dev["vendor"] == sc.MIRACO["vendor"] else "the scanner's app"


def system_python(paths=("/usr/bin/python3", "/bin/python3", "/usr/local/bin/python3")): return next((p for p in paths if os.access(p, os.X_OK)), None)


def helper_args(usb_id, root="/sys/bus/usb/devices"):
    """[bus, device] of the scanner right now, or None when it is not there."""
    out = [sc.read(os.path.join(root, usb_id, f)) for f in ("busnum", "devnum")]
    return out if all(x.isdigit() for x in out) else None


def still_open(nodes, proc="/proc"):
    """True while this app, or a program it started, has one of these device files open."""
    kids = {os.getpid()}; parent = {}; nodes = set(nodes)
    for p in glob.glob(os.path.join(proc, "[0-9]*", "stat")):
        try: parent[int(p.split("/")[-2])] = int(sc.read(p).rsplit(")", 1)[1].split()[1])
        except (IndexError, ValueError): pass
    for _ in range(4): kids |= {p for p, up in parent.items() if up in kids}
    for pid in kids:
        for fd in glob.glob(os.path.join(proc, str(pid), "fd", "*")):
            try:
                if os.readlink(fd) in nodes: return True
            except OSError: pass
    return False


class Recorder(threading.Thread):
    """One recording, from the password window to the finished zip. The window reads its state; stop() ends it.
    state: asking, terminal, recording, saving, done, problem."""
    def __init__(self, dev, folder, report="", parts=None, args=None, argv=None, terminal=False):
        super().__init__(daemon=True); self.dev = dev; self.report = report; self.argv = argv; self.terminal = terminal; self.folder = folder
        self.args = args or helper_args(dev["id"]); self.parts = parts or [usb_part(i) for i in dev.get("ids", [dev["id"]])]
        self.state = "terminal" if terminal else "asking"; self.problem = ""; self.path = ""; self.size = 0; self.t0 = None; self.quit = False; self.proc = None
        self.traffic = Traffic(self.parts, self.row); self.out = None; self.wrote = 0; self.full = False; self.unmasked = False; self.pipe_dir = ""; self.command = ""; self.seconds = 0.0
        self.flushed = 0.0
        if terminal and self.args: self._pipe()

    # -- the helper
    def _pipe(self):
        """A pipe only this user can open: the terminal command writes into it, so nothing raw ever lands on the disk."""
        self.pipe_dir = tempfile.mkdtemp(prefix="pointyoink-usb-"); pipe = os.path.join(self.pipe_dir, "pipe"); os.mkfifo(pipe, 0o600)
        self.fd = os.open(pipe, os.O_RDONLY | os.O_NONBLOCK)
        self.command = "sudo %s -I %s %s %s > %s" % (system_python() or "python3", shlex.quote(HELPER), *self.args, shlex.quote(pipe))

    def _start(self):
        """Start the helper behind the password window. The problem's name, or ''."""
        if not self.args: return "gone"
        if not os.access(self.folder, os.W_OK): return "write"                # before the password, not after
        if self.terminal: return ""
        argv = self.argv
        if argv is None:
            if os.environ.get("POINTYOINK_NO_DEVICE") == "1": return "failed"
            pk, py = shutil.which("pkexec"), system_python()
            if not py: return "nopython"
            if not pk: return "nopkexec"
            argv = [pk, "--disable-internal-agent", py, "-I", HELPER] + self.args
        self.err = tempfile.TemporaryFile()
        try: self.proc = subprocess.Popen(argv, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=self.err, env=dict(os.environ, LC_ALL="C"))
        except OSError: return "failed"
        self.fd = self.proc.stdout.fileno(); os.set_blocking(self.fd, False); return ""

    def _why_not(self):
        """The helper ended before it recorded: what stopped it."""
        if self.traffic.error: return self.traffic.error if self.traffic.error in PROBLEMS else "failed"
        if self.proc is None: return "failed"
        try: code = self.proc.wait(3)
        except subprocess.TimeoutExpired: return "failed"
        self.err.seek(0); said = self.err.read(4000).decode("utf-8", "replace").lower()
        if code == 126: return "dismissed"
        if code == 127: return "refused" if "not authorized" in said and "agent" not in said else "noagent" if "agent" in said else "failed"
        return "failed"

    def stop(self): self.quit = True

    def cancel(self):
        """Before it runs: give up on the password window."""
        self.quit = True
        if self.proc and self.proc.poll() is None:
            try: self.proc.terminate()
            except OSError: pass                                            # already running as administrator: it stops when its input closes

    # -- the file
    def row(self, r):
        if self.out is None or self.full: return
        try:
            line = json.dumps(r) + "\n"; self.out.write(line); self.wrote += len(line)
            if time.monotonic() - self.flushed > 0.5: self.flushed = time.monotonic(); self.out.flush()
        except OSError: self.full = True

    def _open(self):
        """The recording itself, readable at any moment: if the app dies, the part so far is there."""
        name = time.strftime("scanner-recording-%Y%m%d-%H%M%S"); self.base = os.path.join(self.folder, name); self.temp = self.base + ".jsonl"
        self.out = os.fdopen(os.open(self.temp, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "w")
        from app2.version import VERSION
        head = dict(row="header", format="PointYoink USB recording", version=1, about=ABOUT, made_with="PointYoink " + VERSION, kernel=os.uname().release,
                    started=time.strftime("%Y-%m-%d %H:%M:%S UTC", time.gmtime()), scanner={k: self.dev.get(k, "") for k in ("vendor", "product", "maker", "name", "speed")},
                    parts=[dict(product=p["product"], descriptors=p["raw"]) for p in self.parts])
        self.out.write(json.dumps(self.traffic.mask.header(head)) + "\n"); self.out.flush()

    def summary(self):
        t = self.traffic; name = t.mask.text(sc.hide_ids("%s %s" % (self.dev.get("maker", ""), self.dev.get("name", "")))); lost = "%d" % t.dropped + (" (the computer was too busy; some commands may be missing)" if t.dropped else "")
        return "\n".join(["PointYoink USB recording", "=" * 24, "", "Scanner: %s (%s:%s)" % (name, self.dev["vendor"], self.dev["product"]),
                          "Length: %.0f seconds" % self.seconds, "Transfers kept: %d" % t.n, "Commands to the scanner: %d" % t.commands,
                          "Commands of the maker's own kind: %d" % t.own, "Picture data seen (not stored): %.1f MB" % (t.picture_bytes / 1e6),
                          "Cameras that sent pictures: %d of %d" % t.cameras(),
                          "Scan start: %s" % ("likely seen (commands, then pictures from every camera)" if t.scan_started() else "not seen"),
                          "Events lost: " + lost, "Ended: %s" % (t.why or "cut"), "", "The recording is recording.jsonl, one JSON object per line:", ""] + ABOUT + ["", PRIVATE, ""])

    def _finish(self):
        """The zip: the recording with every serial number taken out, a summary, and the scanner test's report."""
        t = self.traffic; t.close(); self.row(dict(row="end", t=t.last, why=t.why or "cut", events_lost=t.dropped, commands=t.commands, transfers=t.n))
        try: self.out.close()
        except OSError: self.full = True
        self.path = self.temp
        try:
            with open(os.open(self.base + ".zip", os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "wb") as f, zipfile.ZipFile(f, "w", zipfile.ZIP_DEFLATED) as z:
                with z.open("recording.jsonl", "w") as o: mask_file(self.temp, lambda line: o.write(line.encode()), t.mask)
                z.writestr("summary.txt", self.summary())
                if self.report: z.writestr("scanner-test-report.txt", t.mask.text(sc.hide_ids(self.report)))
            self.path = self.base + ".zip"; os.remove(self.temp)
        except OSError:                                                     # no room for the zip: the plain recording stays
            self.full = True
            if self.path == self.temp and os.path.exists(self.base + ".zip"): os.remove(self.base + ".zip")
            if self.path == self.temp: self._mask_plain()
        self.size = os.path.getsize(self.path)

    def _mask_plain(self):
        """The last look for serial numbers on a recording that stays without a zip. unmasked: there was no room for that either."""
        part = self.base + ".part"
        try:
            with os.fdopen(os.open(part, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "w") as o: mask_file(self.temp, o.write, self.traffic.mask)
            os.replace(part, self.temp)
        except OSError:
            self.unmasked = True
            if os.path.exists(part): os.remove(part)

    # -- the run
    def run(self):
        try: self._run()
        except Exception as e:
            print("USB recording:", type(e).__name__, e, flush=True); self._fail("write" if isinstance(e, OSError) else "failed")
        finally: self._let_go()

    def _fail(self, why): self.problem = why; self.state = "problem"

    def _let_go(self):
        if self.proc:
            for p in (self.proc.stdin, self.proc.stdout):
                try: p.close()
                except OSError: pass
            try: self.proc.wait(5)
            except subprocess.TimeoutExpired: pass                          # it sees its closed input and ends by itself
        if self.pipe_dir:
            os.close(self.fd); shutil.rmtree(self.pipe_dir, ignore_errors=True); self.pipe_dir = ""

    def _run(self):
        why = self._start()
        if why: self._fail(why); return
        t = self.traffic; closing = None
        while True:
            if self.quit and closing is None:
                if self.out is None or self.terminal:
                    if self.out is not None: t.why = t.why or "stopped"
                    break
                closing = time.monotonic(); self.proc.stdin.close()          # the helper writes its last events, then ends
            if closing is not None and time.monotonic() - closing > 5: break
            if self.terminal and not t.begun: time.sleep(0.05)               # nobody writes yet: the pipe reads as empty, not as ended
            ready, _, _ = select.select([self.fd], [], [], 0.2)
            if not ready: continue
            try: data = os.read(self.fd, 1 << 20)
            except BlockingIOError: continue
            if not data:
                if self.terminal and not t.begun: continue
                break
            if self.out is None and uw.MAGIC in t.buf + data: self._open()
            t.feed(data)
            if t.bad: self._fail("failed"); return
            if t.ready and self.state != "recording": self.state = "recording"; self.t0 = time.monotonic()
            if self.full: t.why = "write"; break
            if self.wrote > MOST: t.why = "size"; break
        if not t.ready:
            if self.out is not None: self.out.close(); os.remove(self.temp)
            if self.quit: self.state = "canceled"
            else: self._fail(self._why_not())
            return
        self.seconds = time.monotonic() - self.t0; self.state = "saving"
        if t.error and not t.why: t.why = "cut"
        self._finish(); self.state = "done"
