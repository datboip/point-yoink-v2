# SPDX-License-Identifier: AGPL-3.0-or-later
"""Projects > Organize sides: tick sides from any of your projects and copy or move them into a new project or an
existing one (user 2026-12-10: "select certain scans or sides ... and make new projects with them"). The work is
app2.side_moves; this is its window. The open project is shown but can't be a source or a target.

Looks like the Projects list (user 2026-12-12: "needs a better ui that kind matches the project ui"): one card per
project, its sides as picture tiles that are picked by a click, Copy / Move as two buttons. It slides in beside the
project list and fills the page there (user 2026-12-12: "what if organize slide just slides out ... here"), Done closes it."""
import os
import threading
from datetime import datetime

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QFont, QPixmap
from PySide6.QtWidgets import (QCheckBox, QComboBox, QFrame, QGridLayout, QHBoxLayout, QLabel, QLineEdit,
                               QMessageBox, QProgressBar, QPushButton, QScrollArea, QVBoxLayout, QWidget)

from app2 import disk_usage, side_moves
from app2.project_preview import project_rows
from app2.qt.theme import T, ui_font

TILE_W, PIC_H = 184, 112
NEW = "__new__"

QSS = """
#OrgPanel {background:%(window)s; border-left:1px solid %(line)s;}
QLabel {color:%(ink)s; background:transparent;}
QLabel[role="hint"] {color:%(ink2)s;}
#OrgProject {background:%(panel)s; border:1px solid %(line)s; border-radius:8px;}
#OrgSide {background:%(raised)s; border:1px solid %(line)s; border-radius:8px;}
#OrgSide:hover {border-color:%(accent)s;}
#OrgSide[picked="true"] {border:2px solid %(accent)s; background:#26344a;}
#OrgSide[usable="false"] {background:%(panel)s;}
#OrgPic {background:%(well)s; border-radius:5px;}
#OrgWay {background:%(raised)s; border:1px solid %(line)s; border-radius:7px; padding:6px 14px; color:%(ink2)s;}
#OrgWay:checked {background:#223c5d; border-color:#406c9d; color:%(accent_hi)s; font-weight:700;}
#OrgGo {background:#223c5d; border:1px solid #406c9d; border-radius:7px; color:%(accent_hi)s; font-weight:700; padding:6px 16px;}
#OrgGo:hover {background:#2b4d78;}
#OrgGo:disabled {background:%(raised)s; border-color:%(line)s; color:%(ink3)s; font-weight:400;}
"""


def side_when(name):
    try: return datetime.strptime(name[:14], "%m%d%Y%H%M%S").strftime("%b %d, %I:%M %p").replace(" 0", " ")
    except ValueError: return name


class SideTile(QFrame):
    """One side: its picture, "Side 2", when it was scanned and its frames, and a tick. A click anywhere picks it."""
    toggled = Signal()

    def __init__(self, row, locked_why=""):
        super().__init__(); self.setObjectName("OrgSide"); self.row = row; self.setFixedWidth(TILE_W)
        why = locked_why or ("" if row["usable"] else row["why"])
        self.usable = not why
        self.setProperty("usable", "true" if self.usable else "false"); self.setProperty("picked", "false")
        v = QVBoxLayout(self); v.setContentsMargins(8, 8, 8, 8); v.setSpacing(4)
        pic = QLabel(); pic.setObjectName("OrgPic"); pic.setFixedSize(TILE_W - 16, PIC_H); pic.setAlignment(Qt.AlignmentFlag.AlignCenter)
        pm = QPixmap(row["picture"]) if row["picture"] else QPixmap()
        if not pm.isNull(): pic.setPixmap(pm.scaled(TILE_W - 16, PIC_H, Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation))
        else: pic.setText("No picture"); pic.setProperty("role", "hint")
        v.addWidget(pic)
        head = QHBoxLayout(); head.setSpacing(6)
        self.tick = QCheckBox(); self.tick.setEnabled(self.usable); self.tick.setVisible(self.usable); self.tick.toggled.connect(self._changed)
        self.tick.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)        # the whole tile is the click
        title = QLabel(("Side %d" % row["no"]) if row["no"] else "Side"); title.setFont(ui_font(12, QFont.Weight.DemiBold))
        head.addWidget(self.tick); head.addWidget(title, 1); v.addLayout(head)
        sub = side_when(row["name"]) + ((" · %s frames" % format(row["frames"], ",")) if row["frames"] is not None else "")
        s = QLabel(sub); s.setProperty("role", "hint"); s.setFont(ui_font(11)); s.setWordWrap(True); v.addWidget(s)
        if why:
            w = QLabel(why); w.setFont(ui_font(11)); w.setWordWrap(True); w.setStyleSheet("color:%s;" % T["warn"]); v.addWidget(w)
            self.setToolTip(why)
        if self.usable: self.setCursor(Qt.CursorShape.PointingHandCursor)

    def mousePressEvent(self, e):
        if self.usable and e.button() == Qt.MouseButton.LeftButton: self.tick.toggle()
        super().mousePressEvent(e)

    def _changed(self, on):
        self.setProperty("picked", "true" if on else "false"); self.style().unpolish(self); self.style().polish(self)
        self.toggled.emit()

    @property
    def picked(self): return self.usable and self.tick.isChecked()


class OrganizeSides(QFrame):
    _progress = Signal(int, int, str)
    _done = Signal(object, str)                     # (target folder or None, error text)
    changed = Signal()                              # projects on disk changed: the Projects list refreshes
    closed = Signal()                               # Done: the page goes back to what was there

    def __init__(self, library, busy=(), parent=None):
        super().__init__(parent); self.setObjectName("OrgPanel"); self.resize(880, 700)
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True); self.setStyleSheet(QSS % T)
        self.library = library; self.busy = [b for b in busy if b]; self.worker = None; self._sizes = {}; self.tiles = []
        # spaced like the project list: the scroll bar sits in the panel's right edge with 6 px of air both sides of its
        # handle, and the cards end where the boxes under them end (user 2026-12-12: "match the spacing like the left one")
        v = QVBoxLayout(self); v.setContentsMargins(20, 16, 3, 16); v.setSpacing(10)
        def add(w, stretch=0):
            h = QHBoxLayout(); h.setContentsMargins(0, 0, 17, 0); h.addWidget(w); v.addLayout(h, stretch)
        title = QLabel("Organize sides"); title.setFont(ui_font(18, QFont.Weight.Bold)); add(title)
        hint = QLabel("Click the sides you want, from any project, then choose where they go. "
                      "Each side keeps its scan frames, so the new project builds like any scan.")
        hint.setWordWrap(True); hint.setProperty("role", "hint"); add(hint)
        self.scroll = QScrollArea(); self.scroll.setFrameShape(QFrame.Shape.NoFrame); self.scroll.setWidgetResizable(True)
        self.scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.body = QWidget(); self.cards = QVBoxLayout(self.body); self.cards.setContentsMargins(0, 0, 3, 0); self.cards.setSpacing(10)
        self.scroll.setWidget(self.body); v.addWidget(self.scroll, 1)

        foot = QFrame(); foot.setObjectName("OrgProject"); f = QVBoxLayout(foot); f.setContentsMargins(14, 12, 14, 12); f.setSpacing(10)
        # stacked, each as wide as the panel: a project's name and folder fit on its line (user 2026-12-12)
        lab = QLabel("Put them in"); lab.setFont(ui_font(12, QFont.Weight.DemiBold)); f.addWidget(lab)
        self.target = QComboBox(); self.target.currentIndexChanged.connect(self._update); f.addWidget(self.target)
        name_row = QHBoxLayout(); name_row.setSpacing(8)
        self.name_label = QLabel("Name"); self.name_label.setFixedWidth(64); self.name_label.setProperty("role", "hint"); name_row.addWidget(self.name_label)
        self.name = QLineEdit(); self.name.textChanged.connect(self._update); name_row.addWidget(self.name, 1)
        self.name_note = QLabel(""); self.name_note.setProperty("role", "hint"); name_row.addWidget(self.name_note); f.addLayout(name_row)
        self.target.currentIndexChanged.connect(self._target_picked)
        how = QHBoxLayout(); how.setSpacing(6)
        self.how_note = QLabel(""); self.how_note.setProperty("role", "hint")
        self.copy_r = QPushButton("Copy"); self.move_r = QPushButton("Move")
        self.copy_r.setToolTip("The sides stay where they are too"); self.move_r.setToolTip("The sides are taken out of their projects once the copy is complete")
        for b in (self.copy_r, self.move_r):
            b.setObjectName("OrgWay"); b.setCheckable(True); b.setAutoExclusive(True); b.toggled.connect(self._update); how.addWidget(b)
        self.copy_r.setChecked(True)
        how.addSpacing(8); how.addWidget(self.how_note, 1)
        f.addLayout(how)
        self.note = QLabel(""); self.note.setWordWrap(True); self.note.setProperty("role", "hint"); f.addWidget(self.note)
        self.bar = QProgressBar(); self.bar.setRange(0, 1000); self.bar.hide(); f.addWidget(self.bar)
        row = QHBoxLayout(); row.addStretch(1)
        # no Done here: the Organize sides button (‹) and Esc close the panel (user 2026-12-12: "what is diff between done and copy")
        self.close_b = QPushButton("Done"); self.close_b.clicked.connect(self.reject); self.close_b.hide()
        self.go_b = QPushButton("Copy"); self.go_b.setObjectName("OrgGo"); self.go_b.setMinimumWidth(160); self.go_b.setDefault(True); self.go_b.clicked.connect(self.run); row.addWidget(self.go_b)
        f.addLayout(row); add(foot)
        self._progress.connect(self._show_progress); self._done.connect(self._finished)
        self.fill()

    # ------------------------------------------------------------------ the list
    def _is_busy(self, path): return any(os.path.realpath(path) == os.path.realpath(b) for b in self.busy)

    def _columns(self): return max(1, (self.scroll.viewport().width() - 30) // (TILE_W + 10))

    def fill(self):
        keep = {t.row["path"] for t in self.tiles if t.picked}
        while self.cards.count():
            item = self.cards.takeAt(0)
            if item.widget(): item.widget().hide(); item.widget().deleteLater()
        self.tiles = []
        try: rows = [r for r in project_rows(self.library) if r.get("sides")]
        except (OSError, ValueError): rows = []
        self.projects = rows; cols = self._columns()
        for r in rows:
            busy = self._is_busy(r["path"])
            card = QFrame(); card.setObjectName("OrgProject"); cv = QVBoxLayout(card); cv.setContentsMargins(14, 12, 14, 14); cv.setSpacing(8)
            head = QHBoxLayout(); head.setSpacing(8)
            name = QLabel(r["name"]); name.setFont(ui_font(13, QFont.Weight.DemiBold)); head.addWidget(name)
            sides = side_moves.side_rows(r["path"])
            meta = "%d side%s" % (len(sides), "" if len(sides) == 1 else "s")
            if busy: meta += " · open now, close it to use its sides"
            m = QLabel(meta); m.setProperty("role", "hint"); m.setFont(ui_font(11)); head.addWidget(m, 1)
            grid = QGridLayout(); grid.setHorizontalSpacing(10); grid.setVerticalSpacing(10)
            mine = []
            for k, s in enumerate(sides):
                t = SideTile(s, "Open now" if busy else ""); t.toggled.connect(self._update)
                if s["path"] in keep and t.usable: t.tick.setChecked(True)
                grid.addWidget(t, k // cols, k % cols, Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignTop); self.tiles.append(t); mine.append(t)
            grid.setColumnStretch(cols, 1)
            if any(t.usable for t in mine):
                allb = QPushButton("Pick all"); allb.setToolTip("Pick every side of this project, or none when they all are")
                allb.clicked.connect(lambda _=False, ts=mine: self._pick_all(ts))
                head.addWidget(allb)
            cv.addLayout(head)
            last = side_moves.read_history(r["path"])[-1:]                   # the newest change to its sides, if any
            if last:
                cv.addWidget(self._history_line(last[0]))
            cv.addLayout(grid); self.cards.addWidget(card)
        if not rows:
            e = QLabel("No projects with sides yet."); e.setProperty("role", "hint"); self.cards.addWidget(e)
        self.cards.addStretch(1)
        cur = self.target.currentData()
        self.target.blockSignals(True); self.target.clear(); self.target.addItem("A new project", NEW)
        for r in rows:          # the card's name and its folder (user 2026-12-12: "idk where half these get the name")
            if not self._is_busy(r["path"]):
                self.target.addItem("%s   (%s%s, %d side%s)" % (r["name"], "not named, " if r.get("unnamed") else "", r["folder"],
                                                             r["sides"], "" if r["sides"] == 1 else "s"), r["path"])
        i = self.target.findData(cur); self.target.setCurrentIndex(max(0, i))
        self.target.blockSignals(False)
        self._laid_cols = cols
        self._target_picked()

    @staticmethod
    def history_text(e):
        n = len(e.get("sides") or ()); what = "%d side%s" % (n, "" if n == 1 else "s")
        try: when = datetime.fromisoformat(e["time"]).strftime("%b %d, %I:%M %p").replace(" 0", " ")
        except (KeyError, ValueError): when = ""
        parts = (e.get("action") or "changed").split(); verb = parts[0]; way = parts[1] if len(parts) > 1 else ""
        other = e.get("source_name") if way == "in" else e.get("target_name")
        text = ("Last change: %s %s %s %s" % (verb, what, "from" if way == "in" else "to", other)) if other else "Last change: %s %s" % (verb, what)
        return text + (", " + when if when else "") + "."

    def _history_line(self, e):
        l = QLabel(self.history_text(e)); l.setProperty("role", "hint"); l.setFont(ui_font(11)); l.setWordWrap(True)
        return l

    def _target_picked(self, *_):
        """Name for a new project, or Rename for the one picked, filled with its current name (user 2026-12-12)."""
        t = self._target()
        # the name as its card shows it ("Scan · Dec 8, 2:34 AM" for one never named): left as it is, nothing is renamed
        shown = {r["path"]: r["name"] for r in getattr(self, "projects", [])}
        self._current_name = shown.get(t, "") if t else ""
        unnamed = bool(t) and any(r["path"] == t and r.get("unnamed") for r in getattr(self, "projects", []))
        self.name_note.setText("* not named yet, this is its scan date" if unnamed else "")
        self.name_note.setVisible(unnamed)
        self.name_label.setText("Rename" if t else "Name")
        self.name.setPlaceholderText("A name for this project" if t else "Optional: leave empty for the date and time")
        self.name.blockSignals(True); self.name.setText(self._current_name); self.name.blockSignals(False)
        self._update()

    def _pick_all(self, tiles):
        on = not all(t.tick.isChecked() for t in tiles if t.usable)
        for t in tiles:
            if t.usable: t.tick.setChecked(on)

    def resizeEvent(self, e):
        super().resizeEvent(e)
        if getattr(self, "_laid_cols", None) is not None and self._columns() != self._laid_cols and self.worker is None: self.fill()

    def picks(self): return [t.row["path"] for t in self.tiles if t.picked]

    def _target(self):
        t = self.target.currentData(); return None if t in (None, NEW) else t

    def _update(self, *_):
        if not hasattr(self, "note"): return                   # a button fired while the window is still being built
        picks = self.picks(); n = len(picks); move = self.move_r.isChecked()

        self.how_note.setText("The sides are taken out of their projects." if move else "The sides stay where they are too.")
        word = "Move" if move else "Copy"
        self.go_b.setText("%s %d side%s" % (word, n, "" if n == 1 else "s") if n else word)
        if not n:
            self.note.setText("No sides picked yet."); self.go_b.setEnabled(False); return
        for p in picks:                                    # measured once per side: a side can be thousands of frame files
            if p not in self._sizes: self._sizes[p] = side_moves.folder_bytes(p)
        size = sum(self._sizes[p] for p in picks)
        check = side_moves.plan(picks, self._target(), self.busy, self._sizes)
        if len(self.name.text().strip()) > 100: check["errors"].insert(0, "Use 100 characters or fewer for the name.")
        if check["errors"]:
            self.note.setText(check["errors"][0]); self.go_b.setEnabled(False); return
        text = "%d side%s picked, %s." % (n, "" if n == 1 else "s", disk_usage.nice(size))
        if move: text += " A model already built in a project they leave is out of date until it is built again."
        self.note.setText(text); self.go_b.setEnabled(self.worker is None)

    # ------------------------------------------------------------------ the work
    def run(self):
        picks = self.picks()
        if not picks or self.worker is not None: return
        target = self._target(); move = self.move_r.isChecked(); name = self.name.text().strip() or None
        rename = name if target and name and name != getattr(self, "_current_name", "") else None
        if move:
            emptied = [r["name"] for r in self.projects
                       if (lambda own: own and all(p in picks for p in own))([s["path"] for s in side_moves.side_rows(r["path"]) if s["usable"]])]
            ask = "Move %d side%s? They are deleted from where they are now once the copy is complete." % (len(picks), "" if len(picks) == 1 else "s")
            if emptied: ask += "\n\nThis leaves no sides in: " + ", ".join(emptied) + "."
            if QMessageBox.question(self, "Move sides", ask) != QMessageBox.StandardButton.Yes: return
        self.go_b.setEnabled(False); self.close_b.setEnabled(False); self.scroll.setEnabled(False); self.bar.setValue(0); self.bar.show()
        self.note.setText("Copying...")

        def work():
            try:
                dest = side_moves.copy_sides(picks, target=target, library=self.library, name=None if target else name, move=move,
                                             busy=self.busy, notify=lambda d, t, s: self._progress.emit(d, t, s))
                if rename:
                    from app2.project_preview import rename_project
                    rename_project(dest, rename)
                self._done.emit(str(dest), "")
            except Exception as e:                                       # shown in the window, nothing half done is left
                self._done.emit(None, str(e).splitlines()[0][:200] if str(e) else e.__class__.__name__)
        self.worker = threading.Thread(target=work, daemon=False, name="organize-sides"); self.worker.start()

    def _show_progress(self, done, total, side):
        self.bar.setValue(int(1000 * done / max(1, total)))
        self.note.setText("Copying %s of %s..." % (disk_usage.nice(done), disk_usage.nice(total)))

    def _finished(self, dest, err):
        if self.worker is not None: self.worker.join(); self.worker = None
        self.bar.hide(); self.close_b.setEnabled(True); self.scroll.setEnabled(True)
        if err:
            self.fill(); self.note.setText("Nothing was changed: " + err); return
        for t in self.tiles: t.tick.setChecked(False)
        self._sizes = {}; self.changed.emit(); self.fill()
        from app2.project_preview import project_name
        self.note.setText("Done. The sides are in %s." % (project_name(dest) or os.path.basename(dest)))
        self.last_target = dest

    def reject(self):
        if self.worker is not None: return                     # a copy is running: it finishes first
        self.hide(); self.closed.emit()

    def busy_copying(self): return self.worker is not None

    def keyPressEvent(self, e):
        if e.key() == Qt.Key.Key_Escape: self.reject(); return
        super().keyPressEvent(e)

    def closeEvent(self, e):
        if self.worker is not None: e.ignore(); return
        super().closeEvent(e)
