"""Test USB ports: plug the scanner into one port after another and see, per port, whether pictures come through and how fast.
Tells apart a port with no room (the PC says "not enough bandwidth"), a scanner that needs its PC mode restarted, and a
camera another app is using. Read-only: it only opens the cameras."""
import os, sys, threading, time
from PySide6.QtCore import Qt, QTimer
from PySide6.QtWidgets import (QApplication, QDialog, QFrame, QGridLayout, QHBoxLayout, QLabel, QLineEdit, QPushButton, QScrollArea,
                               QSpinBox, QVBoxLayout, QWidget)

from app2 import scanner_check as sc
from app2.qt.theme import T

SECONDS = 4.0                                                               # each camera alone, then all together


def find_scanner(want=None):
    """The scanner to test: the same vendor and product as `want` if given, else the first Revopoint device."""
    for d in sc.usb_devices():
        if want and (d["vendor"], d["product"]) == (want.get("vendor"), want.get("product")): return d
        if not want and d["vendor"] == sc.MIRACO["vendor"]: return d
    return None


class PortRun(threading.Thread):
    """One port test, off the window's thread: each camera alone, then all at once. Fills self.result."""
    def __init__(self, dev):
        super().__init__(daemon=True); self.dev = dev; self.step = "Starting..."; self.result = None; self.quit = False

    def cams(self):
        out = []
        for n in sc.video_nodes(self.dev["id"]):
            f = sc.node_formats(n["dev"])
            if f: out.append((n["name"].split(":")[-1].strip() or n["dev"], n["dev"], f[0][0], f[0][1]))
        return out

    def watch(self, previews, label):
        t = time.time(); f0 = [p.frames for p in previews]
        while time.time() - t < SECONDS and not self.quit:
            self.step = "%s... %s" % (label, ", ".join("%d frames" % (p.frames - a) for p, a in zip(previews, f0))); time.sleep(0.2)
        got = [(p.frames - a) / SECONDS for p, a in zip(previews, f0)]
        for p in previews: p.quit = True
        for p in previews:
            p.join(12)                                                      # a camera that sent nothing can take ~10 s to let go
        return got, [p.error for p in previews]

    def run(self):
        try: self._run()
        except Exception as e: self.result = dict(verdict="error", cams=[], alone={}, both={}, errors={}, error=str(e))

    def _run(self):
        from app2.qt.scanner_test import Preview
        t0 = time.time(); time.sleep(1.5)                                   # let a freshly plugged scanner settle
        cams = self.cams(); alone = {}; errors = {}
        if not cams: self.result = dict(verdict="none", cams=[], alone={}, both={}, errors={}); return
        for name, dev, fourcc, size in cams:
            if self.quit: return
            p = Preview(dev, fourcc, size); p.start()
            got, err = self.watch([p], "%s alone" % name); alone[name] = got[0]; errors[name] = err[0]
        ps = [Preview(dev, fourcc, size) for _n, dev, fourcc, size in cams]
        for p in ps: p.start()
        got, err = self.watch(ps, "All cameras at once"); both = {c[0]: g for c, g in zip(cams, got)}
        short = sc.usb_bandwidth_short(self.dev["id"], since=t0 - 1)
        busy = any(e and "in use" in e for e in list(errors.values()) + err)
        if all(v > 0 for v in both.values()): verdict = "ok"
        elif short: verdict = "room"                                          # (a camera stuck for lack of room also looks busy)
        elif busy and not any(alone.values()): verdict = "busy"
        elif any(alone.values()): verdict = "one"
        else: verdict = "stuck"
        self.result = dict(verdict=verdict, cams=[c[0] for c in cams], alone=alone, both=both, errors=errors, short=short)


VERDICT = {"ok": ("Works", "kept"),
           "one": ("Only one camera at a time: not enough room for all of them on this port", "warn"),
           "room": ("No room on this port: the PC said “not enough bandwidth”", "danger"),
           "stuck": ("Opens but sends nothing. Restart PC mode on the scanner (or unplug it, wait 5 seconds, plug it back), then test again", "warn"),
           "busy": ("Busy: another app is using the scanner. Close it, then test again", "warn"),
           "error": ("The test itself failed (see the report)", "lost"),
           "none": ("No cameras found on the scanner yet. Is it in PC mode?", "warn")}


class Tile(QFrame):
    """One port: a square that shows waiting, testing or its result. Click it to test that port (again)."""
    def __init__(self, n, pick):
        super().__init__(); self.n = n; self.pick = pick; self.setObjectName("tile"); self.setMinimumSize(170, 190); self.setMaximumHeight(230); self.setCursor(Qt.PointingHandCursor)
        v = QVBoxLayout(self); v.setContentsMargins(12, 10, 12, 10); v.setSpacing(4)
        self.title = QLabel("Port %d" % n); self.title.setStyleSheet("font-size:16px;font-weight:700;background:transparent")
        self.state = QLabel("Not tested yet"); self.state.setWordWrap(True); self.state.setStyleSheet("font-size:13px;background:transparent")
        self.more = QLabel(); self.more.setWordWrap(True); self.more.setStyleSheet("font-size:11px;color:%s;background:transparent" % T["ink2"])
        self.note = QLineEdit(); self.note.setPlaceholderText("Where? (optional)"); self.note.setStyleSheet("font-size:12px")
        v.addWidget(self.title); v.addWidget(self.note); v.addWidget(self.state); v.addWidget(self.more, 1)
        self.paint("idle")

    def paint(self, kind, current=False):
        edge = T["accent"] if current else {"kept": T["kept"], "lost": T["lost"], "warn": T["warn"]}.get(kind, T["line"])
        bg = {"kept": "#1c2e22", "lost": "#3a1f22", "warn": "#3a321c"}.get(kind, T["raised"])
        self.setStyleSheet("QFrame#tile {background:%s;border:%dpx solid %s;border-radius:12px;}" % (bg, 3 if current else 1, edge))

    def mousePressEvent(self, e): self.pick(self.n)


class PortCheck(QDialog):
    """How many ports to test, then one square per port. Plug the scanner into each in turn: each is tested by itself."""
    def __init__(self, parent=None, want=None):
        super().__init__(parent); self.setWindowTitle("Test USB ports"); self.resize(980, 620); self.want = want
        self.run_ = None; self.cur = 1; self.tiles = []; self.last_id = None; self.gone = True; self.seen_at = 0.0; self.results = {}
        v = QVBoxLayout(self); v.setContentsMargins(20, 18, 20, 16); v.setSpacing(10)
        t = QLabel("Test USB ports"); t.setStyleSheet("font-size:20px;font-weight:600"); v.addWidget(t)
        self.intro = QLabel("Some USB ports can't carry a scanner's pictures, even when they look the same. This finds the ones that work. "
                            "Keep the scanner on (in PC mode for a MIRACO) and pointed at something.")
        self.intro.setWordWrap(True); self.intro.setStyleSheet("color:%s;font-size:13px" % T["ink2"]); v.addWidget(self.intro)
        self.ask = QWidget(); ar = QHBoxLayout(self.ask); ar.setContentsMargins(0, 8, 0, 8)
        q = QLabel("How many USB ports do you want to test?"); q.setStyleSheet("font-size:15px;font-weight:600")
        self.count = QSpinBox(); self.count.setRange(1, 16); self.count.setValue(4); self.count.setMinimumHeight(36); self.count.setMinimumWidth(80)
        go = QPushButton("Start"); go.setMinimumHeight(36); go.setMinimumWidth(110); go.clicked.connect(self.begin)
        go.setStyleSheet("QPushButton {background:%(accent)s;color:%(on_color)s;font-weight:600;}" % T)
        ar.addWidget(q); ar.addWidget(self.count); ar.addWidget(go); ar.addStretch(1); v.addWidget(self.ask)
        self.status = QLabel(); self.status.setWordWrap(True); self.status.setStyleSheet("font-size:16px;font-weight:600"); v.addWidget(self.status)
        self.grid_w = QWidget(); self.grid = QGridLayout(self.grid_w); self.grid.setSpacing(12); self.grid.setContentsMargins(0, 0, 0, 0)
        self.grid.setAlignment(Qt.AlignTop); self.grid_w.setObjectName("tiles"); self.grid_w.setStyleSheet("QWidget#tiles {background:transparent;}")
        self.scroll = sc_ = QScrollArea(); sc_.setWidgetResizable(True); sc_.setWidget(self.grid_w); sc_.setFrameShape(QFrame.NoFrame)
        sc_.setStyleSheet("QScrollArea {background:transparent;} QScrollArea > QWidget > QWidget {background:transparent;}"); sc_.hide(); v.addWidget(sc_, 1)
        self.best = QLabel(); self.best.setWordWrap(True); self.best.setStyleSheet("font-size:14px"); v.addWidget(self.best)
        v.addStretch(1); row = QHBoxLayout(); close = QPushButton("Close"); close.setMinimumHeight(36); close.setMinimumWidth(120); close.clicked.connect(self.accept)
        row.addStretch(1); row.addWidget(close); v.addLayout(row)
        self.t = QTimer(self); self.t.timeout.connect(self.tick); self.t.start(300)

    def begin(self):
        for tl in self.tiles: tl.setParent(None)
        self.tiles = [Tile(n + 1, self.choose) for n in range(self.count.value())]; cols = min(4, len(self.tiles))
        for n, tl in enumerate(self.tiles): self.grid.addWidget(tl, n // cols, n % cols)
        self.ask.hide(); self.scroll.show(); self.results = {}; self.cur = 1; self.gone = find_scanner(self.want) is None; self.last_id = None; self.repaint_tiles()

    def choose(self, n):
        """Test this port next (again, if it was tested)."""
        if self.run_ and self.run_.is_alive(): return
        self.cur = n; self.gone = True; self.repaint_tiles()

    def repaint_tiles(self):
        for tl in self.tiles:
            r = self.results.get(tl.n)
            tl.paint(VERDICT[r["verdict"]][1] if r else "idle", current=tl.n == self.cur and not (r and tl.n != self.cur))

    def tick(self):
        if not self.tiles: self.status.setText(""); return
        tile = self.tiles[self.cur - 1] if self.cur <= len(self.tiles) else None; r = self.run_
        if r and r.is_alive():
            tile.state.setText("Testing...\n" + r.step); self.status.setText("Testing port %d. Don't move the scanner." % self.cur); return
        if r and r.result is not None: self._done(r); self.run_ = None; return
        if tile is None: self.status.setText("All ports tested. Click a square to test that port again."); return
        d = find_scanner(self.want)
        if not d: self.gone = True; self.seen_at = 0.0; self.status.setText("Plug the scanner into port %d." % self.cur); return
        if self.gone or d["id"] != self.last_id:                            # plugged in (again): test it after a moment
            if not self.seen_at: self.seen_at = time.time()
            if time.time() - self.seen_at < 1.0: self.status.setText("Found it. Starting..."); return
            self.seen_at = 0.0; self.gone = False; self.last_id = d["id"]; self.info = sc.port_info(d["id"])
            self.run_ = PortRun(d); self.run_.start(); return
        self.status.setText("Now unplug the scanner and plug it into port %d." % self.cur)

    def _done(self, r):
        res = r.result; tl = self.tiles[self.cur - 1]; info = self.info; text, color = VERDICT[res["verdict"]]
        fps = ", ".join("%s %.0f" % (c.replace("Cam", ""), res["both"].get(c, 0)) for c in res["cams"])
        tl.state.setText(("✔ " if res["verdict"] == "ok" else "") + text.split(":")[0].split(". ")[0])
        tl.more.setText(("Pictures per second: %s\n" % fps if fps else "") + ("Shares it with: %s\n" % ", ".join(info["shares"]) if info["shares"] else "") +
                        "USB %s Mb/s, port %s" % (info["speed"] or "?", info["port"]))
        tl.setToolTip(text); self.results[self.cur] = dict(res, port=info, note=tl.note.text().strip())
        nxt = next((n for n in range(self.cur + 1, len(self.tiles) + 1) if n not in self.results), None)
        self.cur = nxt or len(self.tiles) + 1; self.repaint_tiles(); self._best()

    def _best(self):
        good = [(sum(r["both"].values()), n) for n, r in self.results.items() if r["verdict"] == "ok"]
        if good:
            score, n = max(good); self.best.setText("<b>Best so far: port %d</b> (%s). Use that one for scanning." % (n, self.results[n]["note"] or "port " + self.results[n]["port"]["port"]))
        elif self.results: self.best.setText("No port has worked yet.")

    def done(self, code):
        if self.run_: self.run_.quit = True
        self.t.stop(); super().done(code)


def main():
    app = QApplication.instance() or QApplication(sys.argv)
    w = PortCheck(); w.show(); return app.exec()


if __name__ == "__main__":
    sys.exit(main())
