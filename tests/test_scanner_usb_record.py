# SPDX-License-Identifier: AGPL-3.0-or-later
"""Record Revo Scan: the listening helper, the filter and the window, with made-up USB events. No USB, no password window."""
import json, os, struct, subprocess, sys, time, zipfile
os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
import pytest
from app2 import scanner_check as sc, usb_record as ur, usb_watch as uw

SERIAL = "AB12CD34EF"
DEV = dict(id='3-2', ids=['3-2'], vendor='2207', product='110c', name='Fake cam', maker='Acme', serial=SERIAL, classes=['0e', '03'], speed='480')
RAW = (bytes([18, 1, 0, 2, 0xEF, 2, 1, 64, 7, 0x22, 0x0C, 0x11, 0, 1, 1, 2, 3, 1]) + bytes([9, 4, 0, 0, 0, 0x0E, 1, 0, 0]) +
       bytes([26, 0x24, 6, 4]) + bytes(16) + bytes([8, 1, 1, 1, 0xFF, 0]) + bytes([9, 4, 1, 1, 1, 0x0E, 2, 0, 0]) + bytes([7, 5, 0x82, 5, 0, 12, 1]) +
       bytes([9, 4, 4, 0, 2, 3, 0, 0, 0]) + bytes([7, 5, 0x85, 3, 64, 0, 1, 7, 5, 0x05, 3, 64, 0, 1]))
XU_SET, XU_GET = bytes.fromhex("2101000200043c00"), bytes.fromhex("a181000200043c00")      # unit 4, selector 2, 60 bytes
T0 = 1_700_000_000


def ev(typ, kind, ep, data=b"", t=0.0, urb=1, setup=None, status=0, length=None, dev=7, desc=0):
    length = len(data) if length is None else length
    return ur.EVENT.pack(urb, ord(typ), kind, ep, dev, 3, 0 if setup else ord("-"), 0, T0 + int(t), int(round(t % 1 * 1e6)), status, length, len(data),
                         setup or struct.pack("=ii", 0, desc), 0, 0, 0, desc) + data


def control(setup, data=b"", t=0.0, urb=1, status=0, **k):
    out = not setup[0] & 0x80
    return [ev("S", uw.CONTROL, setup[0] & 0x80, data if out else b"", t, urb, setup, length=setup[6] | setup[7] << 8, **k),
            ev("C", uw.CONTROL, setup[0] & 0x80, b"" if out else data, t + 0.001, urb, None, status, length=len(data), **k)]


def pictures(t, n=60, size=24000, desc=8, ep=0x82): return [ev("C", uw.ISO, ep, b"", t + i / 100, 90, length=size, desc=desc) for i in range(n)]
def wire(events): return b"".join(uw.frame(b"E", uw.trim(e[:64], e[64:])) for e in events)
def ready(devs=((7, "110c"),)): return uw.MAGIC + uw.note(s="ready", devices=[list(d) for d in devs])


def start_sequence():
    line = b"echo s 0x100 1 >/dev/fake".ljust(60, b"\0")
    return control(XU_SET, line) + control(XU_GET, ("sn=" + SERIAL.lower()).encode().ljust(60, b"\0"), 0.1) + pictures(0.2)


def part(): return dict(product='110c', serial=SERIAL, raw=RAW.hex(), codes=[], classes={0x82: '0e', 0x85: '03', 0x05: '03'}, cameras=[0x82], units=[4])
def two_cameras(): return dict(part(), classes={0x82: '0e', 0x84: '0e'}, cameras=[0x82, 0x84])
def traffic(events, piece=None, parts=None):
    rows = []; t = ur.Traffic(parts or [part()], rows.append); b = ready() + wire(events)
    for i in range(0, len(b), piece or len(b)): t.feed(b[i:i + (piece or len(b))])
    t.close(); return t, rows


# -- the kernel interface
def test_the_event_layout_and_request_numbers_are_the_kernels():
    assert ur.EVENT.size == uw.HEADER == 64
    assert [uw.MON_IOCG_STATS, uw.MON_IOCT_RING_SIZE] == [0x80089203, 0x9204]
    if uw.GET.size == 24: assert uw.MON_IOCX_GETX == 0x4018920A
    e = bytearray(64); e[8] = ord("C"); e[9] = 2; e[10] = 0x80; e[11] = 7; e[12:14] = struct.pack("=H", 3); e[28:32] = struct.pack("=i", -32); e[32:36] = struct.pack("=I", 5); e[60:64] = struct.pack("=I", 9)
    got = ur.EVENT.unpack(bytes(e)); assert got[1:6] == (67, 2, 0x80, 7, 3) and got[10] == -32 and got[11] == 5 and got[17] == 9


@pytest.mark.parametrize("limit,kept", [(1200, 1200), (65536, 65536), (100, None)])
def test_it_takes_the_biggest_buffer_linux_allows(monkeypatch, limit, kept):
    got = []
    def ioctl(fd, req, arg):
        if arg > limit << 10: raise OSError(22, "too big")
        got.append((req, arg >> 10))
    monkeypatch.setattr(uw.fcntl, "ioctl", ioctl); uw.Monitor(-1); assert got == ([(uw.MON_IOCT_RING_SIZE, kept)] if kept else [])


# -- the helper that runs as administrator
@pytest.mark.parametrize("argv", [[], ["3"], ["3", "7", "1"], ["0", "7"], ["3", "128"], ["3", "-7"], ["3", "7;id"], ["../3", "7"], ["3", "7\n"], [" 3", "7"], ["٣", "7"], ["3", "1e1"]])
def test_only_two_plain_numbers_get_in(argv):
    with pytest.raises(uw.Stop) as e: uw.numbers(argv)
    assert str(e.value) == "args"


def test_two_plain_numbers_pass(): assert uw.numbers(["3", "127"]) == (3, 127)


def test_bad_arguments_from_the_command_line_say_so():
    p = subprocess.run([sys.executable, "-I", ur.HELPER, "3", "x"], stdin=subprocess.DEVNULL, capture_output=True, timeout=20)
    assert p.returncode == 3 and p.stdout.startswith(uw.MAGIC) and b'"args"' in p.stdout


def test_no_usbmon_device_or_module_is_told_apart(tmp_path):
    asked = []; go = lambda loaded: uw.open_bus(3, str(tmp_path), lambda: asked.append(1), lambda: loaded, wait=0.01)
    with pytest.raises(uw.Stop, match="module"): go(False)
    with pytest.raises(uw.Stop, match="nodev"): go(True)
    assert asked == [1, 1]
    (tmp_path / "usbmon3").write_text("")                                   # a plain file is not a device
    with pytest.raises(uw.Stop, match="nodev"): go(True)
    os.remove(tmp_path / "usbmon3"); os.symlink("/dev/null", tmp_path / "usbmon3")
    with pytest.raises(uw.Stop, match="nodev"): go(True)


def test_picture_data_never_leaves_the_helper():
    big = b"p" * 5000
    for e, kept in ((ev("C", uw.ISO, 0x82, b"p" * 100), 0), (ev("C", uw.BULK, 0x81, big), 0), (ev("S", uw.BULK, 0x01, b"cmd"), 3), (ev("S", uw.CONTROL, 0, b"c" * 4096, setup=XU_SET), 4096), (ev("C", uw.INTERRUPT, 0x85, b"h" * 64), 64)):
        assert len(uw.trim(e[:64], e[64:])) == 64 + kept


class FakeMon:
    """A usbmon device that hands out made-up events; steps run between them."""
    def __init__(self, items): self.items = list(items); self.r, self.w = os.pipe(); os.write(self.w, b"x")
    def fileno(self): return self.r
    def dropped(self): return 4
    def get(self):
        if not self.items: return None
        x = self.items.pop(0)
        if callable(x): x(); return None
        return x[:64], x[64:]


def listen(items, find, **k):
    out = []; r, w = os.pipe(); mon = FakeMon(items)
    if k.pop("stop", False): os.close(w); w = None
    why = uw.watch(mon, 3, 7, out.append, r, find=find, every=0, **k)
    for fd in (r, w, mon.r, mon.w):
        if fd is not None: os.close(fd)
    got = []; b = b"".join(out)
    while b: n = struct.unpack_from("<I", b, 1)[0]; got.append((b[:1], b[5:5 + n])); b = b[5 + n:]
    return why, [ur.EVENT.unpack_from(x) for k_, x in got if k_ == b"E"], [json.loads(x) for k_, x in got if k_ == b"J"]


def usb(*devs): return [dict(bus=3, dev=1, vendor="1d6b", product="0002", serial="hub")] + [dict(bus=b, dev=d, vendor=v, product=p, serial=s) for b, d, v, p, s in devs]
ME, OTHER = (3, 7, "2207", "110c", SERIAL), (3, 8, "1234", "5678", "zz")


def test_only_the_one_scanner_is_passed_on_and_closing_the_input_stops_it():
    why, events, notes = listen([ev("S", uw.CONTROL, 0, setup=XU_SET), ev("S", uw.CONTROL, 0, dev=8, setup=XU_SET)], lambda: usb(ME, OTHER), stop=True)
    assert why == "stopped" and [e[4] for e in events] == [7] and notes[0] == dict(s="ready", devices=[[7, "110c"]]) and notes[-1] == dict(s="end", why="stopped", dropped=4)


def test_a_replugged_scanner_is_followed_under_its_new_number():
    now = [usb(ME, OTHER)]; swap = lambda *d: lambda: now.__setitem__(0, usb(*d))
    new = (3, 9, "2207", "110c", SERIAL)
    why, events, notes = listen([swap(OTHER), ev("C", 1, 0x85, dev=9), swap(new, OTHER), lambda: None, ev("C", 1, 0x85, dev=9), ev("C", 1, 0x85, dev=8)], lambda: now[0], seconds=0.3)
    assert why == "time" and [e[4] for e in events] == [9]
    assert [n["devices"] for n in notes if n["s"] == "devices"] == [[], [[9, "110c"]]]


def test_another_bus_a_lost_bus_and_the_size_limit_end_it():
    now = [usb(ME)]; swap = lambda d: lambda: now.__setitem__(0, d)
    assert listen([swap(usb((4, 2, "2207", "110c", SERIAL)))], lambda: now[0])[0] == "moved"
    now[0] = usb(ME); assert listen([swap([])], lambda: now[0])[0] == "busgone"
    assert listen([ev("C", 1, 0x85, b"x" * 64)], lambda: usb(ME), most=50)[0] == "size"
    with pytest.raises(uw.Stop, match="gone"): listen([], lambda: usb(OTHER))


def test_a_second_scanner_of_the_same_kind_is_not_mixed_in():
    a, b = usb(ME)[1], dict(usb(ME)[1], dev=9, serial="OTHER999")
    assert not uw.same(a, b) and uw.same(a, dict(a, product="9999")) and uw.same(dict(a, serial=""), dict(b, serial=""))


# -- the filter
def test_a_start_sequence_comes_out_whole_in_any_pieces():
    for piece in (None, 1, 77):
        t, rows = traffic(start_sequence(), piece); tr = [r for r in rows if r["row"] == "transfer"]
        assert bytes.fromhex(tr[0]["data"]).startswith(b"echo s 0x100 1") and tr[0]["setup"] == XU_SET.hex() and tr[0]["dir"] == "out" and tr[0]["took"] == 0.001
        assert bytes.fromhex(tr[1]["data"]).rstrip(b"\0") == b"sn=" + b"X" * len(SERIAL) and tr[1]["dir"] == "in"
        v = next(r for r in rows if r["row"] == "video"); assert v["transfers"] == 60 and v["bytes"] == 60 * 24000 and v["packets"] == 480 and "data" not in v
        assert t.commands == t.own == 1 and t.scan_started()


def test_a_4096_byte_transfer_is_whole_and_cut_data_is_said():
    setup = bytes.fromhex("c001000000000010"); big = bytes(range(256)) * 16
    _t, rows = traffic(control(setup, big)); assert bytes.fromhex(rows[0]["data"]) == big and "missing" not in rows[0]
    a, b = control(setup, big); c = ev("C", uw.CONTROL, 0x80, big[:100], 0.001, length=4096)
    assert traffic([a, c])[1][0]["missing"] == 3996


def test_hid_and_small_bulk_are_kept_and_camera_bulk_is_only_counted():
    p = part(); p["classes"].update({0x01: 'ff', 0x81: 'ff', 0x83: '0e'})
    hid = [ev("S", 1, 0x05, b"go", urb=2), ev("C", 1, 0x05, b"", 0.1, urb=2, length=2), ev("C", 1, 0x85, b"imu", 0.2, urb=3)]
    bulk = [ev("S", 3, 0x01, b"cmd", 0.3, urb=4), ev("C", 3, 0x01, b"", 0.31, urb=4, length=3), ev("S", 3, 0x81, b"", 0.32, urb=5, length=65536), ev("C", 3, 0x81, b"ok", 0.33, urb=5),
            ev("S", 3, 0x83, b"", 0.4, urb=6, length=65536), ev("C", 3, 0x83, b"tail", 0.41, urb=6)]
    t, rows = traffic(hid + bulk, parts=[p]); data = [bytes.fromhex(r["data"]) for r in rows if r["row"] == "transfer"]
    assert data == [b"go", b"imu", b"cmd", b"ok"] and t.commands == 2 and [r["ep"] for r in rows if r["row"] == "video"] == ["0x83"] and b"tail".hex() not in json.dumps(rows)
    more = [ev("C", 3, 0x81, b"", 0.5, urb=7, length=60000), ev("C", 3, 0x81, b"rest", 0.6, urb=8)]       # it turned out to carry pictures: its short ends are picture data too
    assert b"rest".hex() not in json.dumps(traffic(more, parts=[p])[1])


def test_an_idle_camera_and_plain_usb_housekeeping_are_not_a_scan_start():
    t, _ = traffic(control(XU_SET, b"x") + pictures(0.1, 2000, size=96, desc=8)); assert t.own == 1 and not t.scan_started()
    t, _ = traffic(control(bytes.fromhex("0009010000000000")) + pictures(0.1)); assert t.commands == 0 and not t.scan_started()


def test_one_silent_camera_is_not_a_complete_scan_start():
    color, depth = pictures(0.1), pictures(1, ep=0x84); start = control(XU_SET, b"x")
    t, _ = traffic(start + color, parts=[two_cameras()]); assert not t.scan_started() and t.cameras() == (1, 2) and t.seconds() == 0
    t, _ = traffic(start + color + depth, parts=[two_cameras()]); assert t.scan_started() and t.cameras() == (2, 2)
    t, _ = traffic(depth + control(XU_SET, b"x", 2) + pictures(2.1), parts=[two_cameras()]); assert not t.scan_started()      # its pictures came before the commands


def test_a_refused_command_is_not_a_start():
    t, rows = traffic(control(XU_SET, b"x", status=-32) + pictures(0.1)); assert (t.commands, t.own) == (1, 0) and not t.scan_started() and rows[0]["status"] == -32


def test_a_hid_report_sent_as_a_control_transfer_is_the_makers_own():
    t, _ = traffic(control(bytes.fromhex("2109000204004000"), b"r" * 64) + pictures(0.1)); assert t.own == 1 and t.scan_started()
    t, _ = traffic(control(bytes.fromhex("2101000101002200"), b"p" * 34) + pictures(0.1)); assert (t.commands, t.own, t.cameras()) == (1, 0, (1, 1)) and not t.scan_started()


def test_seconds_of_pictures_leave_out_the_pauses():
    t, _ = traffic(control(XU_SET, b"x") + pictures(0.1, 201) + pictures(60, 201)); assert 4 <= t.seconds() <= 5.1


def test_a_transfer_that_never_ended_or_began_earlier_is_still_written():
    _t, rows = traffic(control(XU_SET, b"abc")[:1] + [ev("C", 1, 0x85, b"imu", urb=5)]); by = {r["type"]: r for r in rows}
    assert by["control"]["unfinished"] and by["control"]["data"] == b"abc".hex() and by["interrupt"]["took"] is None


@pytest.mark.parametrize("enc", ["ascii", "utf-16-le", "utf-16-be"])
@pytest.mark.parametrize("case", [str.upper, str.lower])
def test_the_serial_number_is_blanked_at_the_same_length(enc, case):
    b = b"\1" + case(SERIAL).encode(enc) + b"\2" + case(SERIAL).encode(enc); got = ur.Mask(SERIAL).data(b)
    assert got == b"\1" + ("X" * 10).encode(enc) + b"\2" + ("X" * 10).encode(enc)


def test_the_serial_text_is_blanked_even_when_linux_did_not_know_it():
    text = "ZZ98YY76".encode("utf-16-le"); reply = bytes([2 + len(text), 3]) + text
    t, rows = traffic(control(bytes.fromhex("8006030309040001"), reply), parts=[dict(part(), serial="")])
    got = bytes.fromhex(rows[0]["data"]); assert got == reply[:2] + ("X" * 8).encode("utf-16-le") and "zz98yy76" in t.mask.codes


def test_a_short_serial_does_not_spoil_the_header():
    head = dict(row="header", started="2026-00-01 0001", scanner=dict(vendor="2207", product="0001", maker="Acme", name="Cam 0001"), parts=[dict(product="0001", descriptors="1201000100010203" + b"0001".hex())])
    got = ur.Mask("0001").header(head); assert got["parts"][0]["descriptors"] == "1201000100010203" + b"XXXX".hex() and got["scanner"]["name"] == "Cam XXXX"
    assert got["started"] == head["started"] and got["scanner"]["product"] == "0001"


def test_a_serial_split_over_two_replies_or_learned_late_is_found_at_the_end(tmp_path):
    ask = bytes.fromhex("a181000200040500"); s = SERIAL.encode(); rows = []
    t = ur.Traffic([dict(part(), serial="")], rows.append); t.feed(ready() + wire(control(ask, s[:5]) + control(ask, s[5:], 0.1))); t.mask.add(SERIAL)
    src = tmp_path / "a.jsonl"; src.write_text("".join(json.dumps(r) + "\n" for r in rows) + '{"row": "tran')      # and a last line cut short
    out = []; ur.mask_file(str(src), out.append, t.mask); assert [json.loads(x)["data"] for x in out] == [b"XXXXX".hex()] * 2


# -- the app's side, with a stand-in for the helper
FAKE = r"""
import json, struct, sys, time
b = open(sys.argv[1], "rb").read(); sys.stdout.buffer.write(b); sys.stdout.flush()
if len(sys.argv) > 2: sys.stderr.write(sys.argv[3]); sys.exit(int(sys.argv[2]))
sys.stdin.buffer.read(); j = b'{"s": "end", "why": "stopped", "dropped": 0}'; sys.stdout.buffer.write(b"J" + struct.pack("<I", len(j)) + j)
"""


def recorder(tmp_path, content, *exit_, **k):
    f = tmp_path / "wire.bin"; f.write_bytes(content); folder = tmp_path / "out"; folder.mkdir(exist_ok=True)
    k = dict(dict(parts=[part()], args=["3", "7"], argv=[sys.executable, "-c", FAKE, str(f), *exit_]), **k)
    return ur.Recorder(DEV, str(folder), **k), folder


def until(ok, secs=10):
    end = time.monotonic() + secs
    while not ok() and time.monotonic() < end: time.sleep(0.02)
    assert ok()


def test_one_zip_with_the_recording_a_summary_and_the_report(tmp_path):
    r, folder = recorder(tmp_path, ready() + wire(start_sequence()), report="serial ******34EF in %s/x" % os.path.expanduser("~"))
    r.start(); until(lambda: r.state == "recording" and r.traffic.scan_started())
    assert list(folder.glob("*.jsonl")); r.stop(); r.join(10)
    assert r.state == "done" and [p.suffix for p in folder.iterdir()] == [".zip"] and r.size == os.path.getsize(r.path) and os.stat(r.path).st_mode & 0o77 == 0
    with zipfile.ZipFile(r.path) as z: files = {n: z.read(n).decode() for n in z.namelist()}
    assert set(files) == {"recording.jsonl", "summary.txt", "scanner-test-report.txt"}
    rows = [json.loads(x) for x in files["recording.jsonl"].splitlines()]
    assert rows[0]["row"] == "header" and rows[0]["about"] and rows[-1] == dict(row="end", t=rows[-1]["t"], why="stopped", events_lost=0, commands=1, transfers=2)
    everything = "\n".join(files.values()); low = everything.lower()
    for secret in (SERIAL.lower(), SERIAL.encode().hex(), SERIAL.lower().encode().hex(), "34ef in", os.path.expanduser("~").lower(), os.uname().nodename.lower()): assert secret not in low
    assert "likely seen" in files["summary.txt"] and "Commands to the scanner: 1" in files["summary.txt"]


def test_a_helper_that_dies_halfway_still_leaves_the_zip(tmp_path):
    r, _f = recorder(tmp_path, ready() + wire(start_sequence()) + b"E\xff", "9", "killed"); r.start(); r.join(10)
    assert r.state == "done" and r.traffic.why == "" and r.path.endswith(".zip")
    with zipfile.ZipFile(r.path) as z: assert '"why": "cut"' in z.read("recording.jsonl").decode()


@pytest.mark.parametrize("content,code,said,problem", [
    (b"", "126", "Error executing command as another user: Request dismissed", "dismissed"),
    (b"", "127", "Error executing command as another user: No authentication agent found.", "noagent"),
    (b"", "127", "Error executing command as another user: Not authorized", "refused"),
    (b"", "1", "", "failed"),
    (b"something else entirely", "0", "", "failed")] + [(uw.MAGIC + uw.note(s="error", why=w), "3", "", w) for w in ("module", "nodev", "denied", "gone")] + [(uw.MAGIC + uw.note(s="error", why="lost"), "3", "", "failed")])
def test_every_way_it_can_fail_to_start(tmp_path, content, code, said, problem):
    r, folder = recorder(tmp_path, content, code, said); r.start(); r.join(10)
    assert (r.state, r.problem) == ("problem", problem) and problem in ur.PROBLEMS and not list(folder.iterdir())


def test_no_password_program_no_python_no_scanner_no_folder(tmp_path, monkeypatch):
    monkeypatch.delenv("POINTYOINK_NO_DEVICE", raising=False); monkeypatch.setattr(ur.subprocess, "Popen", lambda *a, **k: pytest.fail("started something"))
    monkeypatch.setattr(ur.shutil, "which", lambda n: None)
    assert recorder(tmp_path, b"", argv=None)[0]._start() == "nopkexec"
    monkeypatch.setattr(ur, "system_python", lambda: None); assert recorder(tmp_path, b"", argv=None)[0]._start() == "nopython"
    monkeypatch.setattr(ur, "helper_args", lambda i: None); assert recorder(tmp_path, b"", args=None)[0]._start() == "gone"
    r = recorder(tmp_path, b"")[0]; r.folder = str(tmp_path / "missing"); assert r._start() == "write"


def test_the_command_that_would_run_and_never_without_devices_allowed(tmp_path, monkeypatch):
    started = []
    class P:
        def __init__(self, argv, **k): started.append(argv); raise OSError
    monkeypatch.setattr(ur.subprocess, "Popen", P); monkeypatch.setattr(ur.shutil, "which", lambda n: "/usr/bin/" + n); monkeypatch.setattr(ur, "system_python", lambda: "/usr/bin/python3")
    monkeypatch.setenv("POINTYOINK_NO_DEVICE", "1"); assert recorder(tmp_path, b"", argv=None)[0]._start() == "failed" and not started
    monkeypatch.delenv("POINTYOINK_NO_DEVICE"); recorder(tmp_path, b"", argv=None)[0]._start()
    assert started == [["/usr/bin/pkexec", "--disable-internal-agent", "/usr/bin/python3", "-I", ur.HELPER, "3", "7"]]


def test_the_terminal_way_goes_through_a_private_pipe(tmp_path):
    r, folder = recorder(tmp_path, b"", terminal=True, argv=None); r.start(); pipe = r.command.split(" > ")[1]
    assert r.command.startswith("sudo ") and ur.HELPER in r.command and " 3 7 > " in r.command and os.stat(pipe).st_mode & 0o777 == 0o600
    with open(pipe, "wb"): pass                                             # a wrong password first: nothing comes, the same command works again
    time.sleep(0.3); assert r.state == "terminal"
    with open(pipe, "wb", buffering=0) as w:
        w.write(ready() + wire(start_sequence())); until(lambda: r.state == "recording" and r.traffic.commands); r.stop(); r.join(10)
        with pytest.raises(BrokenPipeError): w.write(b"x")                    # this is what stops the helper
    assert r.state == "done" and r.traffic.why == "stopped" and not os.path.exists(pipe)


def test_unplugged_and_back_is_in_the_file(tmp_path):
    b = ready() + wire(control(XU_SET, b"a")) + uw.note(s="devices", devices=[]) + uw.note(s="devices", devices=[[9, "110c"]]) + wire(control(XU_SET, b"b", 1, dev=9)) + uw.note(s="end", why="moved", dropped=2)
    r, _ = recorder(tmp_path, b, "0", ""); r.start(); r.join(10); assert r.traffic.why == "moved" and r.traffic.dropped == 2 and not r.traffic.gone
    with zipfile.ZipFile(r.path) as z: rows = [json.loads(x) for x in z.read("recording.jsonl").splitlines()]
    assert [x.get("dev") for x in rows if x["row"] == "transfer"] == [7, 9] and "no longer on USB" in next(x["text"] for x in rows if x["row"] == "note")


def test_a_full_disk_keeps_the_plain_recording(tmp_path, monkeypatch):
    r, folder = recorder(tmp_path, ready() + wire(start_sequence()), "0", "")
    monkeypatch.setattr(ur.zipfile, "ZipFile", lambda *a, **k: (_ for _ in ()).throw(OSError(28, "full"))); r.start(); r.join(10)
    assert r.state == "done" and r.full and [p.suffix for p in folder.iterdir()] == [".jsonl"] and "echo s" .encode().hex() in open(r.path).read()
    assert not r.unmasked


def test_a_full_disk_still_masks_or_says_that_it_could_not(tmp_path, monkeypatch):
    def run(name):
        d = tmp_path / name; d.mkdir(); r, folder = recorder(d, ready() + wire(start_sequence()), "0", "")
        monkeypatch.setattr(ur.zipfile, "ZipFile", lambda *a, **k: (_ for _ in ()).throw(OSError(28, "full"))); r.start(); r.join(10); return r, folder
    seen = []; real = ur.mask_file
    monkeypatch.setattr(ur, "mask_file", lambda src, write, mask: (seen.append(src), real(src, write, mask)))
    r, folder = run("a"); assert seen == [r.path] and not r.unmasked and os.stat(r.path).st_mode & 0o77 == 0
    monkeypatch.setattr(ur, "mask_file", lambda *a: (_ for _ in ()).throw(OSError(28, "full")))
    r, folder = run("b"); assert r.unmasked and r.state == "done" and [p.suffix for p in folder.iterdir()] == [".jsonl"]


def test_an_open_camera_is_noticed(tmp_path):
    f = tmp_path / "video0"; f.write_text("")
    assert not ur.still_open([str(f)])
    with open(f): assert ur.still_open([str(f)])
    assert not ur.still_open([str(f)])


def test_offered_only_for_scanners_without_support():
    assert ur.can_record(DEV, dict(sizes=["Y16 1600x3600"])) and ur.can_record(DEV, dict(sizes=["Y16 640x1024"])) and ur.can_record(dict(DEV, vendor="1234"), {})
    assert not ur.can_record(DEV, dict(sizes=["Y16 640x800"])) and not ur.can_record(dict(DEV, product="0005"), {}) and not ur.can_record(None, {})
    assert ur.app_name(DEV) == "Revo Scan" and ur.app_name(dict(DEV, vendor="1234")) == "the scanner's app"


def test_usb_part_reads_what_linux_knows(tmp_path):
    d = tmp_path / "3-2"; d.mkdir(); (d / "descriptors").write_bytes(RAW); (d / "serial").write_text(SERIAL + "\n"); (d / "idProduct").write_text("110c\n")
    p = ur.usb_part("3-2", str(tmp_path)); assert p["classes"] == part()["classes"] and p["cameras"] == [0x82] and p["units"] == [4] and p["serial"] == SERIAL
    assert ur.Traffic([p], None).serial_at == {"110c": 3}


# -- the window
@pytest.fixture
def app():
    from PySide6.QtWidgets import QApplication
    a = QApplication.instance() or QApplication([])
    from app2.qt import theme
    want = theme.qss() + theme.INPUT_QSS
    if a.styleSheet() != want: a.setStyleSheet(want)
    return a


def dialog(app, tmp_path, content, *exit_, parts=None, **k):
    from app2.qt.usb_record import RecordDialog
    d = RecordDialog(None, DEV, str(tmp_path), make=lambda dev, folder, report="", terminal=False: recorder(tmp_path, content, *exit_, report=report, terminal=terminal, parts=parts or [part()])[0], **k); d.show(); return d


def spin(app, d, ok):
    until(lambda: (app.processEvents(), d.tick(), ok())[-1])
    from app2.qt.ui_lint import problems
    app.processEvents(); assert problems(d) == []


def test_the_steps_one_after_another(app, tmp_path):
    d = dialog(app, tmp_path, ready() + wire(start_sequence())); page = d.pages.currentWidget
    spin(app, d, lambda: page() is d.p_intro); d.b_go.click()
    spin(app, d, lambda: page() is d.p_run and "1 command to" in d.l_cmd.text() and d.steps[0][1].text() == "✔"); assert d.steps[1][1].text() == "2"        # not 10 seconds yet
    d.reject(); assert d.isVisible()                                        # Esc saves instead of throwing it away
    spin(app, d, lambda: page() is d.p_done); assert "likely seen" in d.d_facts.text() and d.d_file.text().endswith(".zip") and not d.d_send.isHidden()
    seen = []; d.open_folder = seen.append; [b for b in d.p_done.findChildren(type(d.b_go)) if b.text() == "Show in folder"][0].click(); assert seen == [str(tmp_path / "out")]
    d.b_other.click(); app.processEvents(); d.tick(); assert page() is d.p_intro; d.b_close.click(); assert not d.isVisible()


def test_ten_seconds_of_pictures_tick_the_scan_off(app, tmp_path):
    d = dialog(app, tmp_path, ready() + wire(control(XU_SET, b"x") + pictures(0.1, 1100))); d.b_go.click()
    spin(app, d, lambda: d.pages.currentWidget() is d.p_run and d.steps[1][1].text() == "✔" and "seconds so far" in d.l_more.text())
    d.b_go.click(); spin(app, d, lambda: d.pages.currentWidget() is d.p_done); assert "looks complete" in d.d_text.text(); d.b_go.click()


def test_one_silent_camera_is_said(app, tmp_path):
    d = dialog(app, tmp_path, ready() + wire(control(XU_SET, b"x") + pictures(0.1, 1100)), parts=[two_cameras()]); d.b_go.click()
    spin(app, d, lambda: d.pages.currentWidget() is d.p_run and "1 of the scanner's 2 cameras" in d.l_more.text()); assert d.steps[1][1].text() == "2" and "you can stop" in d.l_more.text()
    d.b_go.click(); spin(app, d, lambda: d.pages.currentWidget() is d.p_done); assert "Only 1 of the scanner's 2" in d.d_text.text() and "looks complete" not in d.d_text.text() and "not seen" in d.d_facts.text(); d.b_go.click()


def test_plain_camera_commands_with_pictures_are_not_called_no_pictures(app, tmp_path):
    d = dialog(app, tmp_path, ready() + wire(control(bytes.fromhex("2101000101002200"), b"p" * 34) + pictures(0.1, 1100))); d.b_go.click()
    spin(app, d, lambda: d.pages.currentWidget() is d.p_run and "coming in" in d.l_more.text() and d.steps[0][1].text() == "✔")
    d.b_go.click(); spin(app, d, lambda: d.pages.currentWidget() is d.p_done); assert "ordinary camera commands" in d.d_text.text(); d.b_go.click()


def test_nothing_seen_is_said_plainly(app, tmp_path):
    d = dialog(app, tmp_path, ready()); d.b_go.click(); spin(app, d, lambda: d.pages.currentWidget() is d.p_run and "No commands" in d.l_cmd.text())
    d.b_go.click(); spin(app, d, lambda: d.pages.currentWidget() is d.p_done); assert "Nothing from Revo Scan" in d.head.text() and d.d_send.isHidden(); d.b_go.click()


@pytest.mark.parametrize("why", sorted(ur.PROBLEMS))
def test_every_problem_has_a_page_and_most_a_way_around(app, tmp_path, why):
    d = dialog(app, tmp_path, b""); d.show_problem(why); spin(app, d, lambda: d.pages.currentWidget() is d.p_bad)
    assert (not d.b_other.isHidden()) == (why in ur.TERMINAL)
    if why == "noagent":
        d.b_other.click(); spin(app, d, lambda: d.w_box.isVisible()); assert d.w_cmd.text().startswith("sudo ")
    d.b_close.click(); assert not d.isVisible()


def test_it_waits_until_the_camera_is_closed(app, tmp_path):
    f = tmp_path / "video0"; f.write_text(""); h = open(f)
    d = dialog(app, tmp_path, ready(), nodes=[str(f)]); d.b_go.click(); d.tick(); assert d.rec is None and "Letting go" in d.head.text()
    d.wait_until = 1; d.tick(); assert "still using" in d.head.text(); h.close()
    d.b_go.click(); spin(app, d, lambda: d.pages.currentWidget() is d.p_run); d.stop(); spin(app, d, lambda: d.pages.currentWidget() is d.p_done); d.accept()


def test_the_scanner_test_lets_go_and_looks_again_after(app, tmp_path, monkeypatch):
    from app2.qt import scanner_test as st, usb_record as q
    dev = {k: v for k, v in DEV.items() if k != "ids"}; opened = []
    monkeypatch.setattr(sc, "usb_devices", lambda root=None: [dev]); monkeypatch.setattr(sc, "video_nodes", lambda i, root=None: []); monkeypatch.setattr(sc, "device_inputs", lambda *a: [])
    monkeypatch.setattr(sc, "usb_details", lambda i: opened.append(i) or dict(sizes=["Y16 1600x3600"]))
    w = st.ScannerTest(); w.guided._tick(); assert not w.guided.record_b.isHidden() and w.guided.record_b.text() == "Record Revo Scan" and not w.record_b.isHidden()
    seen = []; n = len(opened)
    monkeypatch.setattr(q.RecordDialog, "exec", lambda d: seen.append((w.timer.isActive(), w.guided.t.isActive(), w.watch.fds, len(opened) - n, d.folder, d.report)))
    w.guided.record_b.click(); assert seen == [(False, False, {}, 0, os.path.expanduser("~"), "")]
    assert w.timer.isActive() and w.guided.t.isActive() and len(opened) > n
    monkeypatch.setattr(sc, "report", lambda *a, **k: "report\n"); w._write(str(tmp_path / "r.txt")); w.record(); assert seen[-1][4] == str(tmp_path) and "report" in seen[-1][5]
    g = w.guided; g.go(len(g.pages()) - 1); assert not g.todo[3][0].isHidden() and g.record2.text() == "Record Revo Scan"
    w.det = dict(sizes=["Y16 640x800"]); w._verdict(); g._tick(); g.go(len(g.pages()) - 1); assert g.todo[3][0].isHidden() and w.record_b.isHidden(); w.close()
