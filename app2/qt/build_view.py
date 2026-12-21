# SPDX-License-Identifier: AGPL-3.0-or-later
"""The Build step's centre column: the 3D view (EditView, or a picture when there is no OpenGL) with its chips ("Fused:
Standard 0.4 mm", "Red: would go"), the Compare and Home view buttons, the count note, the progress card
("Fusing the scan" / "Working" / "YOLO Yoink", not modal: the model can still be turned), Compare's
Before / After split, and under the view the Rebuild bar, the notice line and the Rectangle / Lasso buttons with
Through and the selection bar ("5120 polygons selected  Delete  Invert  Clear")."""
import numpy as np
from PySide6.QtCore import Qt, Signal, QRectF, QTimer, QEvent
from PySide6.QtGui import QPainter, QFont, QFontMetrics, QColor, QAction
from PySide6.QtWidgets import (QWidget, QFrame, QLabel, QHBoxLayout, QVBoxLayout, QProgressBar, QTextBrowser, QSizePolicy, QMenu, QStackedLayout)
from app2.qt.theme import T, qc, ui_font
from app2.qt.widgets import ImageTile, button, chip, ElidedLabel, to_qimage, fit_parts, fit_width, keep_room, StableLabel
from app2.qt import build_words as W


class ChipLayer(QWidget):
    """Chips over the GL view (top left) and the count note (bottom right); transparent to the mouse."""
    def __init__(self, parent):
        super().__init__(parent); self.parts = []; self.note = None; self.center = None; self.max_w = None; self.note_lift = 0
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents); self.setAttribute(Qt.WidgetAttribute.WA_NoSystemBackground)

    def paintEvent(self, e):
        p = QPainter(self); p.setRenderHint(QPainter.RenderHint.Antialiasing); r = QRectF(self.rect())
        if self.parts: chip(p, 10, 10, fit_parts(self.parts, self.max_w or self.width() - 20, 12), 12)
        if self.note:
            f = ui_font(11); fm = QFontMetrics(f); w = fm.horizontalAdvance(self.note) + 16
            chip(p, r.right() - 10 - w, r.bottom() - 10 - fm.height() - 8 - self.note_lift, [(self.note, None)], 11)
        if self.center:
            f = ui_font(14); p.setFont(f); p.setPen(qc("ink3"))
            p.drawText(r.adjusted(24, 40, -24, -40), int(Qt.AlignmentFlag.AlignCenter | Qt.TextFlag.TextWordWrap), self.center)


class ViewPane(QWidget):
    """One view: EditView (gl) or an ImageTile, with its chips."""
    def __init__(self, gl, parent=None):
        super().__init__(parent); self.gl = gl
        lay = QStackedLayout(self); lay.setStackingMode(QStackedLayout.StackingMode.StackAll)
        if gl:
            from app2.qt.edit_view import EditView
            self.view = EditView(); lay.addWidget(self.view)
            self.chips = ChipLayer(self); lay.addWidget(self.chips); self.chips.raise_()
        else:
            self.view = None; self.tile = ImageTile([], radius=12); lay.addWidget(self.tile); self.chips = None
        self.setMinimumSize(120, 90); self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)

    def set_note_lift(self, h):
        """The count note moves up by h (the float buttons sit along the bottom of a narrow view)."""
        t = self.chips if self.gl else self.tile
        if t.note_lift != h: t.note_lift = h; t.update()

    def set_label_room(self, w):
        """The label's room (it gives way to the float buttons over the view)."""
        if self.gl:
            if self.chips.max_w != w: self.chips.max_w = w; self.chips.update()
        elif self.tile.max_w != w: self.tile.max_w = w; self.tile.update()

    def set_chips(self, parts, note=None, center=None):
        if self.gl: self.chips.parts = parts; self.chips.note = note; self.chips.center = center; self.chips.update()
        else:
            self.tile.parts = list(parts); self.tile.set_note(note); self.tile.set_center(center); self.tile.update()

    def set_image(self, img):
        if not self.gl: self.tile.set_image(img)


CARD_W, CARD_GLOBE = 640, 260                      # one size for the progress card everywhere (Scan step, Build, YOLO Yoink); the globe shrinks to fit a short view


def globe_side(view_h):
    return int(min(CARD_GLOBE, max(100, view_h - 52 - 20 - 400)))                  # 400 = the card's text, log, bar and button


def merge_rows(events):
    """Rows in a row with the same step and outcome ("Delete done, needs a look" four times) become one row, "Delete (4)",
    with each one's detail lines under it once. Running rows are not merged."""
    out = []
    for stamp, kind, title, note in events:
        head, _, rest = str(note or "").partition("\n")
        if out and kind != "start" and out[-1][1] == kind and out[-1][4] == title and out[-1][5] == head:
            last = out[-1]; lines = last[6] + [x for x in rest.split("\n") if x and x not in last[6]]
            out[-1] = (stamp, kind, last[2], last[3] + 1, title, head, lines)
        else: out.append((stamp, kind, title, 1, title, head, [x for x in rest.split("\n") if x]))
    return [(stamp, kind, title if n == 1 else "%s (%d)" % (title, n), "\n".join([head] + lines)) for stamp, kind, title, n, _t, head, lines in out]


def failure_details(plain, raw, log_text="", scanner="", context=None):
    """The text Copy details puts on the clipboard: what went wrong in plain words, the stage and the engine's own error,
    the app version, scanner, system and graphics card, then the build log. All of it goes through diagnostics/scrub.py:
    no home folder, no project or side names, no serial numbers."""
    import platform
    from app2.version import VERSION
    from app2.diagnostics import log as L, report as R
    from app2.diagnostics.scrub import Scrubber
    node, error = W.failure_parts(raw)
    try:
        from app2.qt.usage_meter import sampler
        gpu = sampler().gpu_name or ""
    except Exception: gpu = ""
    lines = ["PointYoink build failure", "", "What went wrong: " + (plain or W.failure_words(raw)), "Stage: " + (node or "not known"),
             "Error: " + (error or str(raw or "")), "", "App version: PointYoink " + VERSION, "Scanner: " + (scanner or "not known"),
             "OS: " + platform.platform(), "GPU: " + (gpu or "not known")]
    lines += ["  " + l for l in R.system_lines(L.tail(20000))]         # the log's own start lines: Python, Qt platform, the OpenGL renderer
    if log_text and log_text.strip(): lines += ["", "Build log:", log_text.strip()]
    return Scrubber(context).scrub("\n".join(lines) + "\n")


class ProgressCard(QFrame):
    stop = Signal()
    status = Signal(str, float)            # a one-line summary and the fraction (-1 = unknown) for the top bar's compact strip
    pause = Signal(bool)                   # Pause (True) / Resume (False) the build
    docked_changed = Signal(bool)          # True: the card went up to the top bar, False: it is back or the build ended

    def __init__(self, parent=None):
        super().__init__(parent); self.setObjectName("ProgressCard"); self.docked = False
        v = QVBoxLayout(self); v.setContentsMargins(18, 12, 18, 12); v.setSpacing(6)
        self.title = QLabel(""); self.title.setFont(ui_font(17, QFont.Weight.DemiBold)); self.title.setAlignment(Qt.AlignmentFlag.AlignCenter); self.title.setMinimumHeight(30)
        self.bar = QProgressBar(); self.bar.setTextVisible(False); self.bar.setFixedHeight(8); self.bar.setRange(0, 1000)
        self.bar.setStyleSheet("QProgressBar {background: #2a3038; border: none; border-radius: 4px;} "
                               "QProgressBar::chunk {background: %s; border-radius: 4px;}" % T["accent"])
        self.l1 = QLabel(""); self.l1.setWordWrap(True); self.l1.setFont(ui_font(15, QFont.Weight.DemiBold)); self.l1.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.l2 = ElidedLabel(""); self.l2.setFont(ui_font(12)); self.l2.setProperty("role", "hint"); self.l2.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.words = None    # words(node id) -> the step in plain words (the page's)
        self.cached = ElidedLabel(""); self.cached.setProperty("role", "hint")
        self.overall = QLabel(""); self.overall.setProperty("role", "hint"); self.overall.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.doing = ElidedLabel(""); self.doing.setProperty("role", "hint")
        h = QHBoxLayout(); self.elapsed = QLabel(""); self.elapsed.setProperty("role", "stat"); self.pct = QLabel(""); self.pct.setProperty("role", "value"); self.pct.setFixedWidth(110)
        self.stop_b = button(W.PROGRESS["stop"], "stop", "Stop: nothing half-built is kept"); self.holding = False; self._hold_why = None
        self.stop_b.clicked.connect(lambda: self.close_failed() if self.holding else self.stop.emit())
        fit_width(self.stop_b, [W.PROGRESS["stop"], W.PROGRESS["stopping"]])
        # a failed build: what went wrong in one plain sentence, the engine's lines behind Details, and the two ways to report it
        self.fail_text = QLabel(""); self.fail_text.setWordWrap(True); self.fail_text.setFont(ui_font(14)); self.fail_text.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.fail_text.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse); self.fail_text.setObjectName("FailText"); self.fail_text.hide()
        self.details_b = button(W.FAIL["details"], None, "The build's own lines, as the engine wrote them"); fit_width(self.details_b, [W.FAIL["details"], W.FAIL["hide_details"]])
        self.copy_b = button(W.FAIL["copy"], None, W.FAIL["copy_tip"]); fit_width(self.copy_b, [W.FAIL["copy"], W.FAIL["copied"]])
        self.send_b = button(W.FAIL["send"], None, W.FAIL["send_tip"])
        self.fail_row = QWidget(); fr = QHBoxLayout(self.fail_row); fr.setContentsMargins(0, 0, 0, 0); fr.setSpacing(8)
        fr.addWidget(self.details_b); fr.addStretch(1); fr.addWidget(self.copy_b); fr.addWidget(self.send_b); self.fail_row.hide()
        self.details_b.clicked.connect(lambda: self.set_details(self.log.isHidden())); self.copy_b.clicked.connect(self.copy_details); self.send_b.clicked.connect(self.send_report)
        self.details = None                                # the page's: () -> the full text for Copy details (else made here from the card)
        self.open_url = lambda url: __import__("PySide6.QtGui", fromlist=["QDesktopServices"]).QDesktopServices.openUrl(__import__("PySide6.QtCore", fromlist=["QUrl"]).QUrl(url))
        self.pause_b = button("Pause", "quiet", "Freeze the build here and go on later (it keeps its memory while paused)"); self.paused = False
        fit_width(self.pause_b, ["Pause", "Resume"]); self.pause_b.clicked.connect(self._toggle_pause)
        h.addWidget(self.elapsed); h.addStretch(1); h.addWidget(self.pause_b); h.addWidget(self.stop_b)
        self.pct.setMinimumWidth(0); self.pct.setMaximumWidth(16777215); self.pct.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        from app2.qt.build_animation import GlobeBuild
        self.anim = GlobeBuild(132)                       # the point globe that builds the logo; runs only while the card is shown
        self._onetap = False
        self.size_b = button("\u2013", "quiet", "Minimize to the top bar"); self.size_b.setFixedSize(36, 28); self.collapsed = False       # 30 cut the dash's padding (ui_lint, 2026-12-02)
        self.size_b.clicked.connect(self._toggle_size)
        trow = QHBoxLayout(); trow.setContentsMargins(0, 0, 0, 0); trow.addSpacing(36); trow.addWidget(self.title, 1); trow.addWidget(self.size_b)
        v.addLayout(trow); v.addWidget(self.anim, 0, Qt.AlignmentFlag.AlignHCenter)
        for w in (self.overall, self.cached): w.setFixedHeight(24)
        self.l1.setFixedHeight(28); self.l2.setFixedHeight(20)   # the headline (the step, plain) and under it what it is doing now ("frame 635 of 635")
        self.doing.hide()                                  # "Running: Side and Line-up": stage names a first-timer can't use
        self.log = QTextBrowser(); self.log.setFixedHeight(150); self.log.setFont(ui_font(12)); self.log.setFrameShape(QFrame.Shape.NoFrame)
        self.log.setOpenLinks(False); self.log.setToolTip("What the build has done so far"); self.log.document().setDocumentMargin(2)
        self.log.setStyleSheet("QTextBrowser {background: #1a1f25; border: 1px solid #2c333c; border-radius: 6px; padding: 4px 6px; color: %s;}" % T["ink2"])
        self._events = []; self._live = ""; self._seen = {}; self._rows = {}; self._shown = None
        v.addSpacing(4); v.addWidget(self.l1); v.addWidget(self.l2); v.addWidget(self.fail_text)
        v.addWidget(self.bar)                                    # the bar runs the full width; the % sits under it, centered
        line = QHBoxLayout(); line.setSpacing(8); line.addStretch(1); line.addWidget(self.pct); line.addWidget(self.overall); line.addStretch(1)
        v.addLayout(line)
        v.addWidget(self.fail_row)
        for w in (self.log, self.cached): v.addWidget(w)
        v.addLayout(h); self.hide()

    def _toggle_size(self):
        """Minimize: the card leaves the view and a compact strip in the top bar carries the progress (click it to bring the card back)."""
        self.docked = True; QWidget.hide(self); self.docked_changed.emit(True)

    def _toggle_pause(self):
        self.paused = not self.paused; self.pause_b.setText("Resume" if self.paused else "Pause"); self.pause.emit(self.paused)
        if self.paused: self.pct.setText("Paused"); self.status.emit("Paused  \u00b7  " + self.title.text(), -2.0)

    def set_docked(self, on):
        """Follow another card's minimize or restore (one build shows on the Scan step and the Build page: one state for both)."""
        if on == self.docked: return
        self.docked = on
        if on: QWidget.hide(self)
        elif self.isVisible() or self.title.text(): self.show(); self.raise_()

    def undock(self):
        self.docked = False; self.docked_changed.emit(False); self.show(); self.raise_()
        p = self.parentWidget()
        while p is not None and not hasattr(p, "_place"): p = p.parentWidget()
        if p is not None: p._place()

    def show_failed(self, why, elapsed, plain=None):
        """A build that failed keeps its card up, with the reason in red at the end of the log and a Close button, so the log can be read
        (it used to vanish with the build, leaving one short notice)."""
        if getattr(self, "holding", False) and self._hold_why == why: return
        self.holding = True; self._hold_why = why
        self.add_failure(why, elapsed); self.pct.setText("Failed"); self.pause_b.setVisible(False)
        self.stop_b.setText(W.FAIL["close"]); self.stop_b.setEnabled(True); self.status.emit("Failed  \u00b7  " + self.title.text(), -2.0)
        # plain words first (user, 2026-12-02: the card showed raw STAGE lines and JSON): one sentence, the lines behind Details
        self.title.setText(W.FAIL["title"]); self.fail_text.setText(plain or W.failure_words(why, self.words))
        for w in (self.l1, self.l2, self.anim, self.bar, self.pct, self.overall): w.hide()      # "Step 1 of 12, about 2 min left" is over
        self.fail_text.show(); self.fail_row.show()
        if not self.docked: self.show(); self.raise_()
        self.set_details(False)                              # also places the shown card (clear of the notice on a small window)

    def _failed_look_off(self):
        """Back to the running card's parts (a new build over the failed card, or its Close)."""
        self.fail_text.hide(); self.fail_row.hide(); self.fail_text.setText(""); self.copy_b.setText(W.FAIL["copy"])
        for w in (self.l1, self.l2, self.anim, self.bar, self.log, self.pct, self.overall): w.show()

    def set_details(self, on):
        """Details: the build's own lines (the step rows and the engine's error), hidden until asked for on a failed card."""
        self.log.setVisible(bool(on)); self.details_b.setText(W.FAIL["hide_details"] if on else W.FAIL["details"]); self._replace()

    def _replace(self):
        p = self.parentWidget()
        while p is not None and not hasattr(p, "_place"): p = p.parentWidget()
        if p is not None: p._place()
        else: self.fit_failure(self.width()); self.adjustSize()

    def fit_failure(self, width):
        """The plain sentence gets the lines it needs at the card's width (a wrapped label in a floating card is not sized by itself)."""
        if self.fail_text.isHidden(): return
        m = self.layout().contentsMargins(); inner = max(60, width - m.left() - m.right())
        self.fail_text.setFixedHeight(self.fail_text.heightForWidth(inner) + 6)

    def failure_text(self):
        """The full, scrubbed text of this failure for the clipboard."""
        if callable(self.details): return self.details()
        return failure_details(self.fail_text.text(), self._hold_why, self.log.toPlainText())

    def copy_details(self):
        from PySide6.QtWidgets import QApplication
        QApplication.clipboard().setText(self.failure_text()); self.copy_b.setText(W.FAIL["copied"])
        QTimer.singleShot(1800, lambda: self.copy_b.setText(W.FAIL["copy"]))

    def send_report(self): self.open_url(W.SEND_URL)

    def close_failed(self):
        self.holding = False; self._hold_why = None; self.pause_b.setVisible(True); self.stop_b.setText(W.PROGRESS["stop"]); self._failed_look_off(); self.hide(); self._replace()

    def hide(self):
        """The build is over (or idle): a docked card's strip goes too, and the log starts over for the next run. A failed build's card
        stays up until its Close (holding)."""
        if getattr(self, "holding", False): return
        self._events = []; self._live = ""; self._seen = {}; self._rows = {}; self._shown = None; self.log.clear()
        if self.docked: self.docked = False; self.docked_changed.emit(False); self.status.emit("", -1.0)
        if getattr(self, "paused", False): self.paused = False; self.pause_b.setText("Pause")          # a build that ended is not paused any more
        super().hide()

    def _stamp(self, elapsed):
        m, sec = divmod(int(elapsed), 60); return "%d:%02d" % (m, sec)

    LOG_MARK = {"start": ("\u2026", "ink3"), "done": ("\u2713", "kept"), "warn": ("!", "warn"), "check": ("!", "warn"), "failed": ("\u2717", "lost"), "note": ("i", "ink3")}

    def _log_nodes(self, nodes, elapsed):
        """One log row per step (steps already built are not listed): (time, mark, title, note). A running step's row keeps
        its detail and percent up to date, so sides building side by side each show where they are."""
        if not nodes: return
        from app2.builder.stagehost import step_words
        for key, n in nodes.items():
            nid = n.get("id", key); st = n.get("state"); prev = self._seen.get(nid)
            if st == prev and st not in ("start", "warn", "check"): continue
            self._seen[nid] = st
            if prev is None and st in ("stale", "waiting", "cached", "off", "done", "warn", "check"): continue     # the plan's starting state: steps already built are not this run's
            if st not in self.LOG_MARK: continue
            title = (self.words(nid) if self.words else "") or W.plain_step(n) or step_words(n) or nid; note = ""
            if st == "done": note = "done in %d s" % round(n["secs"]) if n.get("secs") else "done"
            elif st == "start":
                note = n.get("text") or "started"
                lead = "side %s " % n.get("n")                  # "Side 4: Fusion  frame 210 of 635", not "... side 4 frame ..."
                if n.get("n") and note.lower().startswith(lead): note = note[len(lead):]
                if n.get("frac") is not None: note += " (%d%%)" % round(100 * float(n["frac"]))
            elif st in ("warn", "check"):
                note = "done, with a warning" if st == "warn" else "done, needs a look"
                for x in (n.get("warn") or []): note += "\n\u2022 " + W.plain_warning(x)[:300]          # one bullet per warning, plainly
            elif st == "failed": note = "FAILED\n" + str(n.get("error") or "no reason given")[:600]
            if st == "warn":
                from app2.builder.backend_notes import expected_cpu_warning
                warnings = n.get("warn") or []
                if warnings and all(expected_cpu_warning(x) for x in warnings):
                    st = "note"; note = "done on the CPU (CUDA is unavailable)"
            row = (self._stamp(elapsed), st, title, note)
            if nid in self._rows: self._events[self._rows[nid]] = row
            else: self._rows[nid] = len(self._events); self._events.append(row)

    def add_failure(self, why, elapsed):
        """The run ended on an error that no step reported (the engine's own message): one red row at the end."""
        row = (self._stamp(elapsed), "failed", "Build", "FAILED\n" + str(why)[:600])
        if not self._events or self._events[-1] != row: self._events.append(row)
        self._render_log()

    def _log_line(self, what, elapsed, nodes=None):
        """The last row is the live one: what runs now plus the engine's own detail ("lining up side 19 with side 3") and the step's percent.
        Steps that report their own rows already show that, so there is no extra live row."""
        if nodes: self._live = ""; return
        detail = next((n.get("text") for n in reversed(list((nodes or {}).values())) if n.get("state") == "start" and n.get("text")), "")
        if detail and (detail in what or what in detail): detail = detail if len(detail) > len(what) else ""     # the same words twice: say them once
        if detail and detail in what: detail = ""
        part = next((n.get("frac") for n in reversed(list((nodes or {}).values())) if n.get("state") == "start" and n.get("frac") is not None), None)
        self._live = ("%s%s%s" % (what, (": " + detail) if detail else "", (" (%d%%)" % round(100 * float(part))) if part is not None else "")) if what else ""

    def _render_log(self):
        from html import escape
        def row(stamp, mark, color, title, note, strong=False):
            lines = str(note).split("\n") if note else [""]
            head = "<tr><td width=34 style='color:%s'>%s</td><td width=14 style='color:%s'><b>%s</b></td><td><b>%s</b> %s</td></tr>" % (
                T["ink3"], escape(stamp), color, escape(mark), escape(title), escape(lines[0]))
            more = "".join("<tr><td></td><td></td><td style='color:%s'>%s</td></tr>" % (color if mark in ("!", "\u2717") else T["ink3"], escape(x)) for x in lines[1:] if x)
            return head + more
        rows = [row(st, *self.LOG_MARK[kind][:1], T[self.LOG_MARK[kind][1]], title, note) for st, kind, title, note in merge_rows(self._events[-150:])]
        if self._live: rows.append("<tr><td width=34></td><td width=14 style='color:%s'><b>&#9654;</b></td><td style='color:%s'>%s</td></tr>" % (T["accent_hi"], T["ink"], escape(self._live)))
        html = "<table cellspacing=0 cellpadding=1 width='100%%'>%s</table>" % "".join(rows)
        if html == self._shown: return
        self._shown = html; bar = self.log.verticalScrollBar(); was = bar.value(); follow = was >= bar.maximum() - 4
        self.log.setHtml(html)                                     # resets the scroll: put it back where it was, or follow the newest row
        bar.setValue(bar.maximum() if follow else min(was, bar.maximum()))

    def show_state(self, title, what, params, frac, elapsed, cached_n, stopping=False, percent_label="Build", overall="", doing="", nodes=None):
        if self.holding:                                   # a new build starts over the failed one's card
            self.holding = False; self._hold_why = None; self.pause_b.setVisible(True); self.stop_b.setText(W.PROGRESS["stop"]); self._failed_look_off()
            self._events = []; self._live = ""; self._seen = {}; self._rows = {}; self._shown = None; self.log.clear()
        if sum(n.get("state") == "start" for n in (nodes or {}).values()) > 1:          # several steps at once: one grouped headline
            from app2.builder.progress_words import headline
            what = headline(nodes, self.words)
        self._onetap = title == W.PROGRESS["onetap"]; self.big = False                # the same size for every build
        self.size_b.setVisible(True); self.title.setFont(ui_font(17, QFont.Weight.DemiBold))
        from app2.builder.progress_words import headline
        current_step = headline(nodes, self.words) or (what if what and not what.lower().startswith("starting") else "")
        self.title.setText(current_step or title)
        if current_step and (not what or what.lower().startswith("starting")): what = current_step
        # never Qt's busy mode: its sliding chunk wraps around and, with the app busy building, repaints in jumps that
        # leave a trail (user, 2026-11-28). A step with no percent shows how many steps are done instead.
        import re as _re
        m = _re.search(r"(\d+)\D+(\d+)", overall or "")
        bar_frac = frac if frac is not None else ((int(m.group(1)) - 1) / max(1, int(m.group(2))) if m else None)
        self.bar.setRange(0, 1000)
        if bar_frac is not None: self.bar.setValue(int(1000 * max(0.0, min(1.0, bar_frac))))
        self._log_nodes(nodes, elapsed); self._log_line(what, elapsed, nodes); self._render_log()
        self.l1.setText("" if what and what == (current_step or title) else (what or W.PROGRESS["starting"] + "..."))   # not the title twice
        self.l2.setText(params if params and params.lower() not in (what or "").lower() else "")   # not the headline twice
        self.cached.setText(W.PROGRESS["cached"].format(n=cached_n, s="" if cached_n == 1 else "s") if cached_n else "")
        self.overall.setText(overall)
        m, s = divmod(int(elapsed), 60); self.elapsed.setText(W.PROGRESS["elapsed"].format(m=m, s=s))
        self.pct.setText("Working..." if frac is None else "%d%%" % int(100 * frac))
        line = "%s%s" % (title, "  \u00b7  " + overall if overall else (("  \u00b7  " + what) if what else ""))
        if self.paused: self.pct.setText("Paused"); line = "Paused  \u00b7  " + line
        self.status.emit(line, -1.0 if frac is None else float(frac))
        self.stop_b.setText(W.PROGRESS["stopping"] if stopping else W.PROGRESS["stop"]); self.stop_b.setEnabled(not stopping)
        if not self.docked: self.show(); self.raise_()


class MovingBar(QWidget):
    """A short piece that slides left and right while something of unknown length loads. Drawn here, not Qt's busy bar: that
    one wraps around and left a trail (see ProgressCard.show_state). Runs only while shown."""

    def __init__(self, parent=None):
        super().__init__(parent); self.setFixedHeight(8); self.pos = 0.0; self.step = 0.02
        self.timer = QTimer(self); self.timer.setInterval(30); self.timer.timeout.connect(self._tick)

    def _tick(self):
        self.pos += self.step
        if self.pos >= 1.0 or self.pos <= 0.0: self.pos = max(0.0, min(1.0, self.pos)); self.step = -self.step
        self.update()

    def showEvent(self, e): super().showEvent(e); self.timer.start()
    def hideEvent(self, e): super().hideEvent(e); self.timer.stop()

    def paintEvent(self, e):
        p = QPainter(self); p.setRenderHint(QPainter.RenderHint.Antialiasing); p.setPen(Qt.PenStyle.NoPen)
        r = QRectF(self.rect()); p.setBrush(QColor("#2a3038")); p.drawRoundedRect(r, 4, 4)
        w = r.width() * 0.28; x = (r.width() - w) * self.pos
        p.setBrush(qc("accent")); p.drawRoundedRect(QRectF(x, 0, w, r.height()), 4, 4); p.end()


class LoadingVeil(QWidget):
    """The one loading state of the Build view (user, 2026-12-02: a new project's name stood over the last project's model,
    with a small gray line that was easy to miss). It covers the whole view, so nothing under it can be clicked, and
    carries a centered card: the project's name, what is loading, and a moving bar."""

    def __init__(self, parent=None):
        super().__init__(parent); self.setObjectName("LoadingVeil"); self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        self.setStyleSheet("#LoadingVeil {background: rgba(12, 15, 19, 215);}")
        self.card = QFrame(self); self.card.setObjectName("LoadingCard")
        self.card.setStyleSheet("#LoadingCard {background: #1c2128; border: 1px solid #38434f; border-radius: 12px;}")
        v = QVBoxLayout(self.card); v.setContentsMargins(26, 20, 26, 22); v.setSpacing(8)
        self.title = QLabel(""); self.title.setFont(ui_font(17, QFont.Weight.DemiBold)); self.title.setWordWrap(True); self.title.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.what = QLabel(""); self.what.setFont(ui_font(13)); self.what.setWordWrap(True); self.what.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.what.setStyleSheet("color: %s;" % T["ink2"]); self.bar = MovingBar()
        v.addWidget(self.title); v.addWidget(self.what); v.addSpacing(6); v.addWidget(self.bar); self.hide()

    def set_text(self, title, what):
        self.title.setText(title or ""); self.what.setText(what or ""); self.place()

    def place(self):
        w = min(440, max(220, self.width() - 40)); self.card.setFixedWidth(w)
        inner = w - 52                                      # the labels wrap inside the card: a long project name gets its lines
        for lab in (self.title, self.what): lab.setFixedHeight(max(lab.fontMetrics().height(), lab.heightForWidth(inner)) + 4)
        self.card.adjustSize(); self.card.move((self.width() - w) // 2, max(10, (self.height() - self.card.height()) // 2))

    def resizeEvent(self, e): super().resizeEvent(e); self.place()

    def mousePressEvent(self, e): e.accept()               # the view under it is not turned or clicked while it loads
    def wheelEvent(self, e): e.accept()


class FirstBuildSheet(QFrame):
    """Asked before the first build of a scan with several sides: build all of them, or only the side shown, each with its
    time estimate. A sheet inside the window (the page dims behind it), like the edit confirmation."""
    all_picked = Signal()
    side_picked = Signal()
    cancelled = Signal()

    def __init__(self, parent=None):
        super().__init__(parent); self.setObjectName("KeysSheet"); self.setFixedWidth(460)
        v = QVBoxLayout(self); v.setContentsMargins(22, 18, 22, 18); v.setSpacing(10)
        self.title = QLabel(W.FIRST_BUILD["title"]); self.title.setFont(ui_font(17, QFont.Weight.DemiBold))
        self.text = QLabel(""); self.text.setWordWrap(True); self.text.setFont(ui_font(13)); self.text.setStyleSheet("color: %s;" % T["ink2"])
        self.all_b = button("", "build"); self.side_b = button("", None); self.cancel_b = button(W.FIRST_BUILD["cancel"], "quiet")
        for b in (self.all_b, self.side_b, self.cancel_b): b.setFixedHeight(40)
        v.addWidget(self.title); v.addWidget(self.text); v.addSpacing(4); v.addWidget(self.all_b); v.addWidget(self.side_b); v.addWidget(self.cancel_b)
        self.all_b.clicked.connect(self.all_picked.emit); self.side_b.clicked.connect(self.side_picked.emit); self.cancel_b.clicked.connect(self.cancelled.emit)
        self.hide()

    def describe(self, sides, eta, side_k, side_eta=None):
        """sides: how many are in the build; eta / side_eta: "50 min" (side_eta None until it has been worked out)."""
        self.text.setText(W.FIRST_BUILD["text"].format(n=sides, eta=eta, k=side_k)); self.all_b.setText(W.FIRST_BUILD["all"].format(n=sides, eta=eta))
        self.side_b.setText(W.FIRST_BUILD["side"].format(k=side_k, eta=side_eta) if side_eta else W.FIRST_BUILD["side_wait"].format(k=side_k))
        self.text.setFixedHeight(self.text.heightForWidth(self.width() - 44) + 4); self.adjustSize()


class Bar(QFrame):
    """The Rebuild bar (info blue, with its button) and the notice line (amber). Both float over the bottom of the view
    (the view never resizes when one comes or goes; it did, and the model jumped)."""
    clicked = Signal()
    changed = Signal()
    copy_clicked = Signal()
    send_clicked = Signal()

    def __init__(self, name, button_text=None, tip=None, parent=None):
        super().__init__(parent); self.setObjectName(name)
        outer = QVBoxLayout(self); outer.setContentsMargins(0, 0, 0, 0); outer.setSpacing(0)
        h = QHBoxLayout(); h.setContentsMargins(12, 5, 6, 5); h.setSpacing(10); outer.addLayout(h)
        self.text = QLabel(""); self.text.setWordWrap(True); self.text.setFont(ui_font(13, QFont.Weight.DemiBold))
        self.text.setStyleSheet("color: %s;" % (T["accent_hi"] if name == "RebuildBar" else T["warn"]))
        self.text.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        if name != "RebuildBar": self.text.setAlignment(Qt.AlignmentFlag.AlignCenter)        # a notice reads centered in its pill
        h.addWidget(self.text, 1)
        self.btn = None
        if button_text:
            self.btn = button(button_text, "build", tip); self.btn.clicked.connect(self.clicked.emit); h.addWidget(self.btn)
        self.report_row = None
        if name != "RebuildBar":                             # a failure notice: its text can be selected, and it carries Copy details and Send report
            self.text.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
            self.report_row = QWidget(); r = QHBoxLayout(self.report_row); r.setContentsMargins(12, 0, 8, 7); r.setSpacing(8)
            self.copy_b = button(W.FAIL["copy"], None, W.FAIL["copy_tip"]); fit_width(self.copy_b, [W.FAIL["copy"], W.FAIL["copied"]])
            self.send_b = button(W.FAIL["send"], None, W.FAIL["send_tip"])
            r.addStretch(1); r.addWidget(self.copy_b); r.addWidget(self.send_b); r.addStretch(1)
            self.copy_b.clicked.connect(self.copy_clicked.emit); self.send_b.clicked.connect(self.send_clicked.emit)
            outer.addWidget(self.report_row); self.report_row.hide()
        self.hide()

    def show_report(self, on):
        """Copy details and Send report under the notice's text: on for a build that failed."""
        if self.report_row is None or self.report_row.isHidden() != bool(on): return
        self.report_row.setVisible(bool(on)); self.copy_b.setText(W.FAIL["copy"]); self.changed.emit()

    def show_text(self, text):
        was = (self.isVisible(), self.text.text())
        if not text: self.hide()
        else: self.text.setText(text); self.show(); self.raise_()
        if was != (self.isVisible(), self.text.text()): self.changed.emit()

    def height_for(self, w):
        lay = self.layout()
        return lay.totalHeightForWidth(w) if lay.hasHeightForWidth() else self.sizeHint().height()


class RoundTool(QWidget):
    """A readable selection button in the existing tool strip's reserved slot."""
    def __init__(self, glyph, name, tip, parent=None):
        super().__init__(parent)
        # Keep the old circle plus caption height so the scene does not move.
        self.setFixedHeight(44 + 1 + QFontMetrics(ui_font(11)).height())
        v = QVBoxLayout(self); v.setContentsMargins(0, 0, 0, 0); v.setSpacing(0)
        self.b = button(name, "selectionTool", tip); self.b.setFont(ui_font(13)); self.b.setCheckable(True)
        font = QFont(self.b.font()); font.setBold(True)
        self.b.setFixedSize(max(78, QFontMetrics(font).horizontalAdvance(name) + 24), 36)
        self.b.setAccessibleName(name); self.b.setAccessibleDescription(tip)
        self.b.setStyleSheet("QPushButton {padding: 4px 10px; border: 1px solid #424b57; border-radius: 6px; background: #22272e; color: #d8e0ea;} "
                             "QPushButton:hover {background: #303a48;} "
                             "QPushButton:checked {background: #274a78; border-color: #639feb; color: white; font-weight: 700;} "
                             "QPushButton:disabled {color: #737e8b; border-color: #303741; background: #1b2026;}")
        v.addStretch(1); v.addWidget(self.b, 0, Qt.AlignmentFlag.AlignHCenter); v.addStretch(1)


class BuildViewPanel(QWidget):
    compare_clicked = Signal()
    home_clicked = Signal()
    home_set_clicked = Signal()          # menu: use the view as it is now as the Home view
    home_reset_clicked = Signal()
    stop_clicked = Signal()
    rebuild_clicked = Signal()
    pause_clicked = Signal(bool)
    tool_picked = Signal(str)          # "orbit", "rect", "lasso"
    through_toggled = Signal(bool)
    delete_clicked = Signal()
    invert_clicked = Signal()
    clear_clicked = Signal()
    before_picked = Signal(str)        # "tool", "stage", "version"
    before_version_picked = Signal(str)   # key16 of a version listed in the Before menu
    marked_only_changed = Signal(bool)
    projection_changed = Signal(str)
    colour_picked = Signal(str)        # "shaded", "sides", "flat"

    def __init__(self, gl, parent=None):
        super().__init__(parent); self.gl = gl; self.comparing = False
        v = QVBoxLayout(self); v.setContentsMargins(0, 0, 0, 0); v.setSpacing(8)
        self.area = QWidget(); self.area.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        self.area.installEventFilter(self)                   # the view area also resizes when the rows under it change
        av = QVBoxLayout(self.area); av.setContentsMargins(0, 0, 0, 0); av.setSpacing(6)
        self.top_row = QWidget(); th = QHBoxLayout(self.top_row); th.setContentsMargins(0, 0, 0, 0); th.setSpacing(6)      # Line-up Points: the base and the moving side
        self.pa = ViewPane(gl); self.pb = ViewPane(gl); th.addWidget(self.pa, 1); th.addWidget(self.pb, 1); self.top_row.hide()
        self.bottom_row = QWidget(); ah = QHBoxLayout(self.bottom_row); ah.setContentsMargins(0, 0, 0, 0); ah.setSpacing(6)
        self.before = ViewPane(gl); self.before.hide(); self.main = ViewPane(gl)
        ah.addWidget(self.before, 1); ah.addWidget(self.main, 1)
        av.addWidget(self.top_row, 1); av.addWidget(self.bottom_row, 1)
        v.addWidget(self.area, 1)
        self.compare = button(W.VIEW["compare"], "float", "Before and after, side by side (C). Hold B to see before.")
        self.home = button(W.VIEW["home"], "float", "Look at the whole result (H)")
        self.before_btn = button(W.VIEW["before"] + "  ▾", "float", "What to compare with")
        from app2.qt.view_modes import ViewModes
        self.colour_btn = ViewModes(self); self.colour_menu = QMenu(self)
        if gl: self.main.view.marked_only_changed.connect(self._marked_only_changed)
        for b in (self.compare, self.home, self.before_btn, self.colour_btn): b.setParent(self.area)
        self.before_btn.hide()
        self.guide_controls = QWidget(self.area)
        row = QHBoxLayout(self.guide_controls); row.setContentsMargins(0, 0, 0, 0); row.setSpacing(6)
        self.frame_part = button("Frame part", "float", "Zoom to fit just the model in the view")
        self.frame_everything = button("Frame all", "float", "Zoom out to fit the model and every suggested scanner spot (the ghost scanners). Needs suggested spots.")
        self.guide_ghosts = button("Scanner spots", "float", "Show or hide the suggested scanner spots (ghost scanners) and what each one would see (cones)")
        self.guide_ghosts.setCheckable(True); self.guide_ghosts.setChecked(True)
        self.ghost_tip = "Show or hide the suggested scanner spots: a ghost scanner for each place to hold the scanner next, with lines for what it would see. The numbered list at the top left matches them."
        for control in (self.frame_part, self.frame_everything, self.guide_ghosts): row.addWidget(control)
        self.guide_controls.hide()
        from app2.qt.scan_guide import frame_view
        self.frame_part.clicked.connect(lambda: gl and frame_view(self.view))
        self.frame_everything.clicked.connect(lambda: gl and frame_view(self.view, True))
        self.guide_ghosts.toggled.connect(self._show_guide_ghosts)
        self.card = ProgressCard(self.area); self.card.stop.connect(self.stop_clicked.emit); self.card.pause.connect(self.pause_clicked.emit)
        self.empty = QLabel("", self.area); self.empty.setWordWrap(True); self.empty.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.empty.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents); self.empty.setFont(ui_font(15))
        # on its own dark plate: the line also shows over a model (a project opening while the last one is still on screen),
        # where plain gray text was lost in the picture (user, 2026-12-02)
        self.empty.setStyleSheet("color: #e8eaed; background: rgba(20, 24, 29, 235); border: 1px solid #38434f; border-radius: 10px; padding: 14px 22px;"); self.empty.hide()
        self.veil = LoadingVeil(self.area)
        self.compare.clicked.connect(self.compare_clicked.emit); self.home.clicked.connect(self.home_clicked.emit)
        menu = self.before_menu = QMenu(self.before_btn)
        self.before_change_action = menu.addAction("Before this change")
        self.before_change_action.setEnabled(False)
        self.before_change_action.triggered.connect(lambda: self.before_picked.emit("change"))
        menu.addSeparator()
        self.before_actions = {}
        for k, text in W.VIEW["compare_menu"][:2]:
            a = menu.addAction(text); a.setCheckable(True); a.triggered.connect(lambda _=False, x=k: self.before_picked.emit(x)); self.before_actions[k] = a
        self.before_versions_sep = menu.addSeparator()
        self.before_version_actions = []                      # the last few versions, by date (set_before_versions)
        k, text = W.VIEW["compare_menu"][2]
        self.before_all_versions = menu.addAction(text); self.before_all_versions.triggered.connect(lambda _=False, x=k: self.before_picked.emit(x))
        self.before_btn.clicked.connect(lambda: menu.exec(self.before_btn.mapToGlobal(self.before_btn.rect().bottomLeft())))
        self.rebuild = Bar("RebuildBar", W.REBUILD_BAR["button"], W.REBUILD_BAR["model_note"]); self.rebuild.clicked.connect(self.rebuild_clicked.emit)
        self.notice = Bar("NoticeBar", "Show me", "Opens the first thing to check"); self.notice.btn.hide()   # the button shows only on a notice that has somewhere to go
        for b in (self.rebuild, self.notice): b.setParent(self.area); b.hide(); b.changed.connect(self._place)
        # the float buttons whose text changes are as wide as their longest text (the others do not slide along)
        fit_width(self.compare, [W.VIEW["compare"] + " ✓"], 28)
        tools = QHBoxLayout(); tools.setSpacing(14); tools.setContentsMargins(0, 0, 0, 0)
        self.rect_t = RoundTool("□", W.BOTTOM["rect"], "Rectangle (R): drag over what to select; Ctrl takes away")
        self.lasso_t = RoundTool("◯", W.BOTTOM["lasso"], "Lasso (L): draw round what to select; Ctrl takes away")
        self.rect_t.b.clicked.connect(lambda on: self.tool_picked.emit("rect" if on else "orbit"))
        self.lasso_t.b.clicked.connect(lambda on: self.tool_picked.emit("lasso" if on else "orbit"))
        self.through = button(W.BOTTOM["through"], "chip", "Also select what is hidden behind (T)"); self.through.setCheckable(True)
        self.through.toggled.connect(self.through_toggled.emit)
        self.sel_label = QLabel(""); self.sel_label.setProperty("role", "value")
        bf = QFont(self.sel_label.font()); bf.setBold(True)       # room for a 7-digit count: Delete / Invert never slide
        self.sel_label.setMinimumWidth(QFontMetrics(bf).horizontalAdvance(W.BOTTOM["selected"].format(count=8888888, what="polygons")) + 4)
        self.sel_delete = button(W.BOTTOM["sel_delete"], "stop", "Delete selected faces (Del). Undo restores them.")
        self.sel_invert = button(W.BOTTOM["sel_invert"], None, "Select everything else")
        self.sel_clear = button(W.BOTTOM["sel_clear"], "quiet", "Clear selection (Esc). The model is not changed.")
        self.sel_delete.clicked.connect(self.delete_clicked.emit); self.sel_invert.clicked.connect(self.invert_clicked.emit)
        self.sel_clear.clicked.connect(self.clear_clicked.emit)
        # the selection bar sits next to the tools when it fits, else on its own line under them (1280 x 720)
        self.sel_w = QWidget(); sh = QHBoxLayout(self.sel_w); sh.setContentsMargins(0, 0, 0, 0); sh.setSpacing(8)
        for w in (self.sel_label, self.sel_delete, self.sel_invert, self.sel_clear): sh.addWidget(w, 0, Qt.AlignmentFlag.AlignVCenter)
        sh.addStretch(1)
        self.tools_note = StableLabel("", 2); self.tools_note.setProperty("role", "hint"); self.tools_note.setMinimumWidth(120)
        # the selection bar and the "tools are off because..." note share one slot (never both): the slot is as big as
        # the bigger of them whichever shows, so a select or a note never moves the tools or resizes the view
        self.slot = QWidget(); self.slot_lay = QStackedLayout(self.slot); self.slot_lay.addWidget(self.sel_w); self.slot_lay.addWidget(self.tools_note)
        # no minimum width of its own: when the row is too narrow for it, _flow puts it on the line under the tools
        self.slot.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Fixed)
        tools.addStretch(1); tools.addWidget(self.rect_t); tools.addWidget(self.lasso_t); tools.addWidget(self.through, 0, Qt.AlignmentFlag.AlignVCenter)
        tools.addSpacing(10); self._sel_at = tools.count(); tools.addWidget(self.slot, 3, Qt.AlignmentFlag.AlignVCenter); tools.addStretch(1)
        self.tools_row = tools
        self.sel_row_w = QWidget(); self.sel_row = QHBoxLayout(self.sel_row_w); self.sel_row.setContentsMargins(0, 0, 0, 0)
        self.sel_row.addStretch(1); self.sel_row.addStretch(1); self.sel_row_w.hide()
        self.tools_w = QWidget(); tv = QVBoxLayout(self.tools_w); tv.setContentsMargins(0, 0, 0, 0); tv.setSpacing(4)
        tv.addLayout(tools); tv.addWidget(self.sel_row_w); v.addWidget(self.tools_w)
        # tools, their note and the selection bar keep their room when hidden (a stage without tools, no selection):
        # the view above them keeps its height
        for w in (self.rect_t, self.lasso_t, self.through, self.sel_label, self.sel_delete, self.sel_invert, self.sel_clear): keep_room(w)
        self.set_selection(0, "polygons")
        keep_room(self.slot); self._tools_show = True; self.set_edit_workspace(False)

    def set_edit_workspace(self, enabled):
        """Both workspaces use the full scene height; Edit owns selection in its palette."""
        self.edit_workspace = bool(enabled)
        self.tools_w.hide()
        for widget in (self.rect_t, self.lasso_t, self.through): widget.setVisible(self.edit_workspace and self._tools_show)
        self.slot.setVisible(self.edit_workspace)

    def _flow(self):
        """The selection bar beside Rectangle / Lasso / Through when the row has room, else on a line of its own."""
        # by the width alone (not whether something is selected): the second line is there or not before any select
        need = sum(w.sizeHint().width() for w in (self.rect_t, self.lasso_t, self.through, self.sel_w)) + 14 * 4 + 10
        below = need > self.width()
        in_row2 = self.sel_row.indexOf(self.slot) >= 0
        if below and not in_row2: self.tools_row.removeWidget(self.slot); self.sel_row.insertWidget(1, self.slot, 3)
        elif not below and in_row2:
            self.sel_row.removeWidget(self.slot); self.tools_row.insertWidget(self._sel_at, self.slot, 3, Qt.AlignmentFlag.AlignVCenter)
        self.sel_row_w.setVisible(below)

    # ---------------- state in ----------------
    @property
    def view(self): return self.main.view

    def set_tool(self, t):
        self.rect_t.b.setChecked(t == "rect"); self.lasso_t.b.setChecked(t == "lasso")

    def set_tools(self, on, note="", show=True):
        """Rectangle / Lasso / Through usable (on) or not (note says why); show=False hides the row's tools."""
        self._tools_show = show
        for w in (self.rect_t, self.lasso_t, self.through): w.setVisible(show and getattr(self, "edit_workspace", False)); w.setEnabled(on)
        self.tools_note.setText("" if on else (note or ""))
        self.slot_lay.setCurrentWidget(self.tools_note if (note and not on) else self.sel_w)

    def set_selection(self, count, what):
        on = count > 0
        self.sel_label.setText(W.BOTTOM["selected"].format(count=count, what=what) if on else "")
        for w in (self.sel_label, self.sel_delete, self.sel_invert, self.sel_clear): w.setVisible(on)   # their room stays
        self._flow()

    def _refresh_marked_action(self):
        action = getattr(self, '_marked_action', None)
        if action is None: return
        view = self.main.view
        action.setEnabled(view.would_go is not None and bool(np.any(view.would_go)))
        action.setChecked(view.marked_only)
        label = 'Marked only' if view.marked_only else getattr(self, '_colour_label', W.VIEW['colour'])
        self.colour_btn.setText(label)
        checkbox=self.colour_btn.marked
        checkbox.blockSignals(True);checkbox.setEnabled(action.isEnabled());checkbox.setChecked(view.marked_only);checkbox.blockSignals(False)

    def _marked_only_changed(self, enabled):
        self._refresh_marked_action(); self.marked_only_changed.emit(enabled)

    def set_projection_mode(self, mode):
        if not self.gl: return
        for pane in (self.main, self.before): pane.view.set_projection_mode(mode)
        for action in self.colour_menu.actions():
            if str(action.data()).startswith('projection:'):
                action.setChecked(action.data() == 'projection:' + mode)
        self.colour_btn.projection.blockSignals(True);self.colour_btn.projection.setCurrentIndex(self.colour_btn.projection.findData(mode));self.colour_btn.projection.blockSignals(False)
        self.projection_changed.emit(mode)

    def set_colours(self, modes, current):
        """modes: [(key, text)] for this stage (none: the button hides)."""
        options = tuple(modes)
        if options != getattr(self, '_colour_options', None):
            self.colour_menu.close()
            self.colour_menu.clear(); self._colour_options = options
            for key, text in options:
                action = self.colour_menu.addAction(text)
                action.setData(key); action.setCheckable(True)
                action.triggered.connect(lambda _=False, mode=key: self.colour_picked.emit(mode))
            if self.gl:
                self.colour_menu.addSeparator()
                for mode, text in [('perspective', 'Perspective'), ('orthographic', 'Orthographic')]:
                    action = self.colour_menu.addAction(text)
                    action.setData('projection:' + mode); action.setCheckable(True)
                    action.triggered.connect(lambda _=False, value=mode: self.set_projection_mode(value))
                self.colour_menu.addSeparator()
                self._marked_action = self.colour_menu.addAction('Show only what will be removed')
                self._marked_action.setData('marked-only'); self._marked_action.setCheckable(True)
                self._marked_action.triggered.connect(self.main.view.set_marked_only)
                self.colour_menu.addSeparator()
                set_home = self.colour_menu.addAction("Set this view as Home view"); set_home.triggered.connect(self.home_set_clicked.emit)
                reset_home = self.colour_menu.addAction("Reset Home view"); reset_home.triggered.connect(self.home_reset_clicked.emit)


        for action in self.colour_menu.actions():
            if str(action.data()).startswith('projection:'):
                action.setChecked(action.data() == 'projection:' + self.main.view.cam.projection_mode)
            elif action.data() != "marked-only": action.setChecked(action.data() == current)
        self.colour_btn.set_modes(modes,current)
        self.colour_btn.setVisible(bool(modes)); self.colour_btn.more.setVisible(bool(modes) and self.gl)
        self._colour_label = dict(modes).get(current, W.VIEW["colour"])
        self.colour_btn.setText(self._colour_label + "  \u25be"); self._refresh_marked_action(); self._place()

    def set_before_choice(self, kind, text):
        """The Before button names what it compares with ("Before: all tools ▾", "Before: Oct 22 20:05 ▾") and the menu
        ticks it."""
        self.before_btn.setText("%s: %s  ▾" % (W.VIEW["before"], text))
        for k, a in self.before_actions.items(): a.setChecked(k == kind)
        for a in self.before_version_actions: a.setChecked(kind == "version" and a.text().startswith(text))
        self.before_change_action.setCheckable(True); self.before_change_action.setChecked(kind == "change")
        if self.before_btn.isVisible(): self.before_btn.adjustSize(); self._place()

    def set_before_versions(self, rows):
        """rows: [(key16, text)] newest first, listed in the Before menu so an earlier version is one click away."""
        for a in self.before_version_actions: self.before_menu.removeAction(a)
        self.before_version_actions = []
        for k16, text in rows:
            a = QAction(text, self.before_menu); a.setCheckable(True); a.setData(text)
            a.triggered.connect(lambda _=False, k=k16: self.before_version_picked.emit(k))
            self.before_menu.insertAction(self.before_all_versions, a); self.before_version_actions.append(a)
        self.before_all_versions.setText(W.VIEW["compare_menu"][2][1] if not rows else W.VIEW["all_versions"])

    def set_points_mode(self, on):
        """Line-up Points: two small views on top (the base and the moving side, where you click), the lined-up result below (the main view)."""
        self.top_row.setVisible(bool(on)); self._place()

    def set_comparing(self, on):
        self.comparing = on; self.before.setVisible(on); self.before_btn.setVisible(on)
        self.compare.setText(W.VIEW["compare"] + (" ✓" if on else ""))
        self._place()

    def set_empty(self, text):
        """A plain line in the middle of the view while there is nothing to show (not built yet, or building)."""
        self.empty.setText(text or ""); self.empty.setVisible(bool(text) and self.veil.isHidden()); self._place()

    def set_loading(self, title, what=""):
        """The loading card over a dimmed view (title None takes it away). While it shows, the view and its buttons take no clicks."""
        if not title: self.veil.hide(); self.empty.setVisible(bool(self.empty.text())); self._place(); return
        self.empty.hide(); self.veil.setGeometry(self.area.rect()); self.veil.set_text(title, what); self.veil.show(); self.veil.raise_()

    def resizeEvent(self, e):
        super().resizeEvent(e); self._place(); self._flow()

    def eventFilter(self, obj, e):
        if obj is self.area and e.type() == QEvent.Type.Resize: self._place()
        return False

    def showEvent(self, e):
        super().showEvent(e); QTimer.singleShot(0, self._place)

    def _place(self):
        """Float buttons along the bottom of the view like a slicer's view bar: Home
        view and the View drop-down bottom left above the nav cube, the Look row and Compare bottom right; the notice top
        right, the progress card top centre."""
        a = self.area
        view_b = self.colour_btn.more
        # one height and one line for everything along the bottom: Home view and Compare were taller than View, the look
        # buttons and the Overlay drop-down, so each sat on its own level (2026-12-03: "these need to be on the same level")
        cb = self.colour_btn; row_h = self.home.sizeHint().height()
        for w in (self.home, self.compare, view_b, cb.overlays, *cb.looks, *getattr(cb.left_kind, "buttons", ())): w.setFixedHeight(row_h)
        left_row = [b for b in (self.home, view_b) if not b.isHidden()]
        x = 10
        for b in left_row:
            b.adjustSize(); b.move(x, a.height() - b.height() - 10); x += b.width() + 8; b.raise_()
        left_edge_used = x
        room = a.width() - left_edge_used - self.compare.sizeHint().width() - 30
        self.colour_btn.fit_width(max(1, room))
        right_row = [b for b in (self.compare, self.colour_btn) if not b.isHidden()]
        x = a.width() - 10
        for b in right_row:
            b.adjustSize(); b.move(x - b.width(), a.height() - b.height() - 10); x = b.x() - 8; b.raise_()
        shown = left_row + right_row
        row_top = min([b.y() for b in shown] or [a.height()])
        top_right = 10                                       # Frame part / Frame everything / Ghosts: top right, the notice under them
        if not self.guide_controls.isHidden():
            self.guide_controls.adjustSize()
            self.guide_controls.move(max(10, a.width() - self.guide_controls.width() - 10), 10)
            self.guide_controls.raise_(); top_right = self.guide_controls.y() + self.guide_controls.height() + 8
        taken = max((max(220, min(420, a.width() - 24)) + 8) if not self.notice.isHidden() else 0,
                    (self.guide_controls.width() + 8) if not self.guide_controls.isHidden() else 0)        # top right, beside the label
        self.main.set_label_room(max(80, a.width() - self.main.x() - 22 - taken))
        self.before.set_label_room(max(80, self.before.width() - 20))
        lift = (a.height() - row_top + 8) if shown else 0    # the count note sits above everything along the bottom
        # the Rebuild bar lives in the page header now (a pill beside the project name); here it only keeps its state.
        self.rebuild.setGeometry(0, 0, 0, 0)
        # the notice floats top right, under the guide controls when those show
        bw = max(220, min(420, a.width() - 24))
        x0 = a.width() - bw - 10; y = top_right
        for b in (self.notice,):
            if b.isHidden(): continue
            h = b.height_for(bw); b.setGeometry(max(8, x0), y, bw, h); b.raise_(); y += h + 6
        bars = 0
        self.main.set_note_lift(lift); self.before.set_note_lift(0)             # the bars float over the bottom of the view; nothing is pushed up
        if self.gl:
            for pane in (self.main, self.before):
                cube = pane.view.nav_cube
                clearance = 0
                left_edge = pane.x() + pane.view.x()
                for control in shown:                                # the notice and rebuild bars overlap the view, they do not lift the cube
                    if control.isHidden() or control.y() < a.height() / 2: continue
                    if control.x() < left_edge + cube.width() and control.x() + control.width() > left_edge:
                        clearance = max(clearance, a.height() - control.y() + 6)
                # The key spans the pane, including the narrow view's bottom
                # controls. Lift it above that row and keep the cube above it.
                key_inset=0
                for control in shown:
                    if control.y()<a.height()/2:continue
                    if control.x()<left_edge+pane.view.width() and control.x()+control.width()>left_edge:
                        key_inset=max(key_inset,a.height()-control.y()+pane.view.fontMetrics().lineSpacing()//2)
                pane.view.capture_key_inset=key_inset
                if getattr(pane.view,'capture_colors',False):
                    from app2.qt.capture_key import layout
                    clearance=max(clearance,key_inset+int(layout(pane.view.width(),pane.view.height())[0].height())+pane.view.fontMetrics().lineSpacing())
                pane.view.overlay.update()
                cube.set_bottom_inset(clearance)

        # the view's own line never peeks out from behind the progress card or the loading card
        self.empty.setVisible(bool(self.empty.text()) and self.veil.isHidden() and self.card.isHidden())
        if self.empty.isVisible():
            w_ = min(420, max(160, a.width() - 60))
            longest = max((self.empty.fontMetrics().horizontalAdvance(line) for line in self.empty.text().split("\n")), default=0)
            w_ = min(w_, longest + 50)                       # the plate hugs a short line, and wraps a long one at 420
            self.empty.setFixedWidth(w_); self.empty.adjustSize()
            self.empty.move((a.width() - w_) // 2, (a.height() - self.empty.height()) // 2); self.empty.raise_()
        if self.before_btn.isVisible():
            self.before_btn.adjustSize(); self.before_btn.move(10, 44); self.before_btn.raise_()

        if not self.veil.isHidden(): self.veil.setGeometry(a.rect()); self.veil.raise_()      # over the view and its floating buttons

        compact = self.window().height() <= 900
        w = min(420 if compact else CARD_W, max(240, a.width() - 40)); self.card.setFixedWidth(w)
        self.card.layout().setSpacing(4 if compact else 6)
        self.card.log.setFixedHeight(72 if compact else 150)
        self.card.cached.setVisible(not compact)             # its line keeps its room while empty: the card grew a line when the count came in ("it jumps", 2026-12-03)
        side = 56 if compact else globe_side(a.height())
        self.card.anim.setFixedSize(side, side); self.card.fit_failure(w); self.card.adjustSize()
        self.card.move(10 if compact else (a.width() - w) // 2, 52 if compact else max(52, (a.height() - self.card.height()) // 2))
        if not self.card.isHidden() and not self.notice.isHidden() and self.card.geometry().intersects(self.notice.geometry()):
            self.card.move(self.card.x(), self.notice.geometry().bottom() + 8)      # a small window: the card sits under the notice, not on its buttons
        if self.card.isVisible(): self.card.raise_()

    def set_guide_state(self, guide):
        """The ghost-scanner buttons work only when the guide has suggested spots; otherwise say why, in their tooltips."""
        have = bool(guide and guide.get("poses"))
        reason = (guide or {}).get("reason") or "Saved model placement is needed to suggest positions. Build the line-up first (Rebuild), then they appear."
        for b, tip in ((self.guide_ghosts, self.ghost_tip), (self.frame_everything, self.frame_everything.toolTip().split(" No suggested")[0])):
            b.setEnabled(have)
            b.setToolTip(tip if have else tip + " No suggested spots yet: " + reason)

    def _show_guide_ghosts(self, visible):
        if self.gl:
            self.view.guide_ghosts = visible
            self.view.overlay.update(); self.view.update()
