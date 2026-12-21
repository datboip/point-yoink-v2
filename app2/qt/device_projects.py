# SPDX-License-Identifier: AGPL-3.0-or-later
"""Scanner project import inside the unified app."""
import html
import json
import shutil
import time
import subprocess
import re
from datetime import datetime
import threading
import os
import sys
from pathlib import Path

from PySide6.QtCore import Qt, Signal, QProcess, QTimer, QSize, QUrl
from PySide6.QtGui import QPixmap, QBrush, QColor, QDesktopServices, QIcon, QPainter, QFont
from app2.scan.usb_mode import usb_mode
from app2.qt.icons import icon
from app2.qt import link_status
from app2 import disk_usage
from app2.qt.widgets import StableLabel, ElidedLabel, keep_room
from app2.library_dir import set_default, default_dir, capture_dir, set_capture_dir
from app2.qt.capture_grid import CapList, CaptureViewer, CAP_W, CAP_H
from app2.project_preview import rename_project
from scanner.adopt_device_scan import adopt_project, is_models_only, issue_summary
from app2.qt.theme import T
from PySide6.QtWidgets import (QFrame, QVBoxLayout, QHBoxLayout, QLabel, QPushButton,
                               QTreeWidget, QTreeWidgetItem, QProgressBar, QComboBox, QMessageBox, QWidget,
                               QCheckBox, QFileDialog, QInputDialog, QMenu, QTabBar, QListWidget, QListWidgetItem, QScrollArea, QLayout, QGridLayout, QAbstractItemView)

from app2 import REPO


PREVIEW = 120                  # side preview size in the strip under the table (px)
CARD_W = 240                   # least width of one side's card in the opened row: picture on top, lines under (px)
LONG_COPY_S = 30 * 60             # past this, suggest Wi-Fi
BYTES_PER_SECOND = 15 << 20       # big files (meshes) stream at ~15-19 MB/s over MTP
ROW_H = 40                      # px, every project row (see ProjectItem)
SECONDS_PER_FILE = 1.0          # USB File Transfer pays about a second per file (the raw frames are thousands of files)


def nice(n):
    from app2.disk_usage import nice as fmt
    return fmt(n)


def eta(files, size=0):
    """About how long copying this many files (size bytes) over USB File Transfer takes, in words."""
    s = files * SECONDS_PER_FILE + size / BYTES_PER_SECOND
    return "< 1 min" if s < 60 else "%d min" % round(s / 60) if s < 5400 else "%.1f hours" % (s / 3600)


def scanned_at(name):
    """The scan time the scanner writes into the project name (ProjectMMDDYYYYHHMMSS), as a timestamp, or None."""
    m = re.fullmatch(r'Project(\d{2})(\d{2})(\d{4})(\d{2})(\d{2})(\d{2})', name)
    if not m: return None
    mo, d, y, h, mi, se = map(int, m.groups())
    try: return datetime(y, mo, d, h, mi, se).timestamp()
    except ValueError: return None


def capture_time(name):
    """A screenshot or recording is named for when it was taken (MMDDYYYYHHMMSS.png), as a datetime, or None."""
    m = re.fullmatch(r'(\d{2})(\d{2})(\d{4})(\d{2})(\d{2})(\d{2})', Path(name).stem)
    if not m: return None
    mo, d, y, h, mi, se = map(int, m.groups())
    try: return datetime(y, mo, d, h, mi, se)
    except ValueError: return None


def capture_text(name):
    d = capture_time(name)
    return d.strftime('%b %d, %Y, %I:%M:%S %p').replace(' 0', ' ') if d else Path(name).stem


def scanned_text(name):
    """'Sep 10, 10:29 PM' this year, 'Sep 10, 2025' before (the full time is on hover)."""
    t = scanned_at(name)
    if not t: return ''
    d = datetime.fromtimestamp(t)
    return (d.strftime('%b %d, %I:%M %p') if d.year == datetime.now().year else d.strftime('%b %d, %Y')).replace(' 0', ' ')


def scan_details(side):
    """Settings from this scan's public project file, with missing fields stated plainly."""
    side=Path(side)
    try: info=json.loads((side/'property.rvproj').read_text())
    except (OSError,ValueError): info={}
    params=info.get('scan_param') or {}
    accuracy={1:'High',0:'Standard',2:'High-speed'}.get(params.get('accuracy_type'),'Unknown')
    object_type={0:'General',4:'Dark',3:'Body',5:'Large'}.get(params.get('scan_object'),'Unknown')
    color='Color on' if params.get('color_type')==1 else 'Color off' if params.get('color_type')==0 else 'Color unknown'
    w,h=params.get('depth_width'),params.get('depth_height')
    depth='%s x %s depth' % (w,h) if w and h else 'Depth size unknown'
    # the scan's own count first: listing hundreds of frame files over USB for every side held the scanner for minutes,
    # and the app sat waiting behind it (user 2026-12-10: "it made app stop responding")
    frames=info.get('vf_count')
    if not frames:
        try: frames=len(list((side/'cache').glob('*.dph'))) or None
        except OSError: frames=None
    count=('%s frame%s' % (frames,'' if frames==1 else 's')) if frames is not None else 'Frames unknown'
    stamp=scanned_text('Project'+side.name) or side.name
    # one fact per line with its name: the single line of bare words left the opened row mostly empty and unexplained
    # (user 2026-12-10: "the drop down info here are kinda blank and empty")
    from app2.scan.calibration import lens
    camera={'near':'Up close (Near)','far':'Distance scan (Far)'}.get(lens(side/'param'),'Camera unknown')
    done=[w for w,k in (('fused points','fuse_file'),('mesh','mesh_file'),('texture','texture_file')) if info.get(k)]
    # four short lines that fit beside a picture, so the sides sit in columns across the row (one long column left
    # most of the row empty, user 2026-12-10: "lot of blank space ... make use of the area")
    # the settings line is kept short: with "accuracy" and "object" spelled out it wrapped a lone "Color off" (user 2026-12-10)
    dim="<span style='color:%s'>%%s</span>" % T['ink3']
    return '<b>%s</b><br>%s, %s<br>%s<br>%s' % (stamp, camera, count, dim % ('%s, %s, %s' % (accuracy,object_type,color)),
                                             dim % ('On scanner: '+', '.join(done) if done else 'Raw scan only, not fused yet'))


def _names_path():
    config = Path(os.environ.get('POINTYOINK_CONFIG') or Path.home() / '.config/pointyoink/config.json')
    return config.parent / 'device-names.json'


def load_names():
    """Human names for scanner projects, by the scanner's own project name (kept on this PC)."""
    try:
        d = json.loads(_names_path().read_text()); return d if isinstance(d, dict) else {}
    except (OSError, ValueError): return {}


def save_names(names):
    p = _names_path(); p.parent.mkdir(parents=True, exist_ok=True); tmp = p.with_suffix('.tmp')
    tmp.write_text(json.dumps(names, indent=1)); tmp.replace(p)


def clock(seconds):
    """1:07 or 1:02:07."""
    s = int(max(0, seconds)); h, s = divmod(s, 3600); m, s = divmod(s, 60)
    return '%d:%02d:%02d' % (h, m, s) if h else '%d:%02d' % (m, s)


def no_widow(text):
    """Glue the last two words so a wrapped line never ends with one word alone."""
    head, sep, last = text.rpartition(' ')
    return head + '\u00a0' + last if sep and head else text


def cropped(data, dark=24, pad=0.08):
    """The scanner's preview is a small model on a big black picture: crop to the model (plus a margin) so it fills
    the thumbnail. Returns a QPixmap (empty when the picture can't be read)."""
    pm = QPixmap(); pm.loadFromData(data)
    if pm.isNull(): return pm
    try:
        import io, numpy as np
        from PIL import Image
        a = np.asarray(Image.open(io.BytesIO(data)).convert('L'))
        ys, xs = np.nonzero(a > dark)
        if len(xs) < 20: return pm
        x0, x1, y0, y1 = xs.min(), xs.max(), ys.min(), ys.max(); m = int(pad * max(x1 - x0, y1 - y0)) + 2
        x0, y0 = max(0, x0 - m), max(0, y0 - m); x1, y1 = min(a.shape[1] - 1, x1 + m), min(a.shape[0] - 1, y1 + m)
        side = max(x1 - x0, y1 - y0); cx, cy = (x0 + x1) // 2, (y0 + y1) // 2          # square, centered on the model
        return pm.copy(max(0, cx - side // 2), max(0, cy - side // 2), side, side)
    except Exception: return pm


def video_frame(path):
    """A picture from a third of the way into a recording (PNG bytes), or b'' when it cannot be read."""
    try:
        import cv2
        cap = cv2.VideoCapture(path)
        try:
            n = cap.get(cv2.CAP_PROP_FRAME_COUNT) or 0
            if n > 3: cap.set(cv2.CAP_PROP_POS_FRAMES, int(n / 3))
            ok, frame = cap.read()
        finally: cap.release()
        if not ok: return b''
        ok, png = cv2.imencode('.png', frame); return png.tobytes() if ok else b''
    except Exception: return b''


class Thumb(QLabel):
    """A side picture; hovering shows it bigger in a popup beside the pointer."""
    BIG = 420

    def __init__(self, pm, tip, parent=None, size=None):
        super().__init__(parent); self.full = pm; self.setToolTip(tip); self._pop = None; size = size or PREVIEW
        self.setFixedSize(size, size); self.setAlignment(Qt.AlignCenter); self.setStyleSheet('background:#0b0d10; border-radius:6px;')
        if not pm.isNull(): self.setPixmap(pm.scaled(size - 8, size - 8, Qt.KeepAspectRatio, Qt.SmoothTransformation))

    def enterEvent(self, e):
        if self.full.isNull(): return
        self._pop = QLabel(None, Qt.ToolTip | Qt.FramelessWindowHint)
        self._pop.setStyleSheet('background:#0b0d10; border:1px solid #3a414b; border-radius:8px; padding:6px;')
        self._pop.setPixmap(self.full.scaled(self.BIG, self.BIG, Qt.KeepAspectRatio, Qt.SmoothTransformation)); self._pop.adjustSize()
        g = self.mapToGlobal(self.rect().topRight()); self._pop.move(g.x() + 12, max(0, g.y() - self.BIG // 3)); self._pop.show()

    def leaveEvent(self, e):
        if self._pop: self._pop.close(); self._pop = None


class WayCard(QFrame):
    """One way to connect: icon, bold title, a dim line under it, and an optional live status line; the whole card clicks."""
    clicked = Signal()

    def __init__(self, icon_name, title, sub, parent=None):
        """In the strip across the top of Import: the icon, the name and one status line. What to do on the scanner is
        the hover text (it was a second line in a tall card when Step 1 was a column, user 2026-12-10)."""
        super().__init__(parent); self.setObjectName('ImportWay'); self.setCursor(Qt.PointingHandCursor); self.setToolTip(sub)
        h = QHBoxLayout(self); h.setContentsMargins(10, 6, 12, 6); h.setSpacing(10)
        ic = QLabel(); ic.setPixmap(icon(icon_name).pixmap(26, 26)); ic.setFixedSize(28, 28); h.addWidget(ic, 0, Qt.AlignVCenter)
        v = QVBoxLayout(); v.setSpacing(1)
        t = QLabel(title); t.setStyleSheet('font-size:14px; font-weight:600;'); v.addWidget(t)
        row = QHBoxLayout(); row.setSpacing(5)                  # status: the dot, the words beside it, cut with "..." when the card is narrow
        self.dot = QLabel('\u25cf'); self.dot.setFixedWidth(12); row.addWidget(self.dot)
        self.state = ElidedLabel(''); self.state.setStyleSheet('font-size:12px;'); row.addWidget(self.state, 1)
        v.addLayout(row)
        h.addLayout(v, 1); self.setChecked(False); self.setMinimumWidth(170); self.setMaximumWidth(330)

    def setChecked(self, on):
        self._on = on
        self.setStyleSheet('QFrame#ImportWay {border:%s; border-radius:10px; background:%s;}'
                           % (('2px solid %s' % T['accent'], '#1c2a3d') if on else ('1px solid #3a414b', '#22272e')))

    def set_state(self, color, text): self.dot.setStyleSheet('color:%s; font-size:12px;' % color); self.state.setText(text)

    def mousePressEvent(self, e):
        if self.isEnabled() and e.button() == Qt.LeftButton: self.clicked.emit()


class ProjectItem(QTreeWidgetItem):
    """A row that sorts by value, not by its text: sides, sizes and copy time as numbers, the name as text."""
    def __init__(self, *a):
        # sizes and copy times end at the same edge, so "MB" sits under "MB" and "min" under "min" (user 2026-12-10:
        # "so they all line up ... more like right aligned")
        super().__init__(*a)
        for c in (3, 4, 5, 6): self.setTextAlignment(c, Qt.AlignRight | Qt.AlignVCenter)
        # one height for every row: the status "↻ From last time" comes from a taller fallback font and stretched its row
        # by 5 px, so the whole list jumped shorter when the scanner's answer cleared it (user 2026-12-12)
        for c in range(11): self.setSizeHint(c, QSize(0, ROW_H))

    KEYS = {0: 'name', 1: 'what', 2: 'sides', 3: 'models', 4: 'mfiles', 5: 'full', 6: 'files', 7: 'mesh', 8: 'exists', 9: 'scanned', 10: 'state'}

    def __lt__(self, other):
        tree = self.treeWidget(); col = tree.sortColumn() if tree else 0
        ra = bool((self.data(0, Qt.UserRole + 1) or {}).get('sized')); rb = bool((other.data(0, Qt.UserRole + 1) or {}).get('sized'))
        if ra != rb:                         # sized rows above rows still loading, in either sort direction
            up = tree is None or tree.header().sortIndicatorOrder() == Qt.AscendingOrder
            return ra if up else rb
        key = self.KEYS.get(col)
        if key is None: return self.text(col).lower() < other.text(col).lower()
        a = (self.data(0, Qt.UserRole + 1) or {}).get(key); b = (other.data(0, Qt.UserRole + 1) or {}).get(key)
        if a is None or b is None: return (a is None) < (b is None)     # rows still being read sort last
        return a < b


class DeviceProjects(QFrame):
    open_requested = Signal(str)             # a received/imported project to open (right-click Open)
    _calibDone = Signal(object)                # {'near': folder or None, 'far': ...} from the camera files reader thread
    _capsListed = Signal(list)                 # the scanner's screenshots and recordings, from the reader thread
    _capThumb = Signal(str, bytes)            # (path on the scanner, png bytes) for a screenshot's row picture
    _previewed = Signal(str, list)            # (project name, [(side, png bytes)]) from the preview reader thread
    connect_requested = Signal(str)
    dismissed = Signal()
    imported = Signal(str)

    def __init__(self, library, parent=None):
        super().__init__(parent)
        self.setObjectName('DeviceProjects')
        self.setStyleSheet('''
            #DeviceProjects {background:#1a1d22;border:none;border-radius:0;color:#e6edf6;}
            #ImportConnection, #ImportList {background:#20252c;border:1px solid #35414e;border-radius:9px;}
            #ImportEyebrow {color:#8ebdff;font-weight:600;}
            #ImportHint {color:#a4b0bf;}
            #ImportPrimary {background:#5b9df0;color:#101923;border:0;border-radius:6px;font-weight:600;padding:9px 16px;}
            #ImportPrimary:disabled {background:#354355;color:#8290a2;}
            QTreeWidget {background:#14191f;border:1px solid #36414f;border-radius:6px;color:#e6edf6;}
            QTreeWidget::indicator {width:15px;height:15px;border:1px solid #8290a6;border-radius:3px;background:#1d232b;}
            QTreeWidget::indicator:checked {background:#5b9df0;border:1px solid #dceaff;}
            QTreeWidget::item {padding:9px 6px;}
            QHeaderView::section {background:#29323d;color:#c4d2e3;padding:7px;border:0;}
            QProgressBar {background:#11161c;border:1px solid #38434f;border-radius:5px;text-align:center;height:10px;}
            QProgressBar::chunk {background:#5b9df0;border-radius:4px;}
        ''')
        self.library = str(Path(library or default_dir()).expanduser().resolve())
        self._from_default = self.library == str(Path(default_dir()).expanduser().resolve())   # only then follow Preferences later
        self.mountpoint = str(Path.home()/'.cache/pointyoink/device-projects-mtp')
        self.root = None; self.receipt = None; self.proc = None; self.mode = None
        self.buffer = ''; self.failed = False; self.paused = False; self.incomplete = False; self.skipped = []; self._empty_sides = 0; self._all_empty = []
        self._side_picks = {}            # {scanner project: {side folder}}: single sides ticked on the opened row's cards
        self._prepare_notes = []; self._prepared_sides = 0
        box = QVBoxLayout(self); box.setContentsMargins(24, 12, 24, 12); box.setSpacing(8)   # less air around: the list gets the height (user 2026-12-10: "wish this area was bigger")
        title = QLabel('Import from scanner'); title.setStyleSheet('font-size:22px;font-weight:600;'); box.addWidget(title); self.page_title = title; title.hide()   # the bar above already says Import and which tab
        subtitle = QLabel('Bring complete scanner projects into this PC workspace. Raw scans and finished results stay together.')
        subtitle.setObjectName('ImportHint'); subtitle.setWordWrap(True); box.addWidget(subtitle); self.page_sub = subtitle
        content = QHBoxLayout(); content.setSpacing(12)
        connection = QFrame(); connection.setObjectName('ImportConnection')
        connection_layout = QVBoxLayout(connection); connection_layout.setContentsMargins(0, 0, 0, 0)
        self.connection_scroll = QScrollArea(); self.connection_scroll.setWidgetResizable(True)
        self.connection_scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff); self.connection_scroll.setVerticalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.connection_scroll.setStyleSheet('QScrollArea {border:none; background:transparent;}')
        body = QWidget(); body.setObjectName('ImportConnectionBody'); body.setStyleSheet('#ImportConnectionBody {background:transparent;}')
        self.connection_scroll.setWidget(body); connection_layout.addWidget(self.connection_scroll)
        # Step 1 is one row across the top, so the list below has the whole width of the window (user 2026-12-10, after
        # mockups: "yea A looks good"). It was a 280 px column down the left side.
        left = QHBoxLayout(body); left.setContentsMargins(14, 8, 14, 8); left.setSpacing(10)
        eyebrow = QLabel('STEP 1 · CONNECT SCANNER'); eyebrow.setObjectName('ImportEyebrow'); left.addWidget(eyebrow)
        # two plain choices instead of a dropdown and a paragraph; the (hidden) combo still carries which one is picked
        self.transport = QComboBox(); self.transport.addItems(['USB File Transfer', 'Wi-Fi Share to PC']); self.transport.hide()
        self.transport.currentIndexChanged.connect(self.transport_changed)
        self.way_b = {}
        for i, (ic, title, sub) in enumerate((('usb', 'USB cable', 'File Transfer on the scanner'), ('wifi', 'Wi-Fi', 'Share to PC on the scanner'))):
            b = WayCard(ic, title, sub); b.clicked.connect(lambda k=i: self.transport.setCurrentIndex(k)); left.addWidget(b, 2); self.way_b[i] = b
        self.help = StableLabel('', 2, ['Same Wi-Fi network for both. Enter the code shown below on the scanner.']); self.help.setObjectName('ImportHint'); self.help.setParent(body); self.help.hide()   # its words are the Connect button's hover text now
        self.connect_b = QPushButton('Connect USB'); self.connect_b.setObjectName('ImportPrimary'); self.connect_b.clicked.connect(self.connect)
        # one width for every label it shows: Wi-Fi on and off must not move the strip (user 2026-12-13)
        self._fix_connect_width()
        btn_row = QHBoxLayout(); btn_row.setSpacing(6); btn_row.addWidget(self.connect_b); left.addLayout(btn_row)   # [Stop | New code] while receiving
        self.code_box = QFrame(); self.code_box.setObjectName('ImportCode'); self.code_box.hide()
        # a card like the USB scanner card, in its slot beside the Step 2 title (user 2026-12-13: "look like import via usb")
        self.code_box.setStyleSheet('QFrame#ImportCode {border:1px solid #3a414b; border-radius:8px; background:#1a1e24;}')
        cb = QHBoxLayout(self.code_box); cb.setContentsMargins(12, 8, 16, 8); cb.setSpacing(12)
        wi = QLabel(); wi.setPixmap(icon('wifi').pixmap(24, 24)); wi.setStyleSheet('background:transparent; border:none;'); cb.addWidget(wi)
        self.code = QLabel(''); self.code.setTextFormat(Qt.RichText); self.code.setWordWrap(False); self.code.setAlignment(Qt.AlignVCenter | Qt.AlignLeft); self.code.setStyleSheet('background:transparent; border:none;'); cb.addWidget(self.code, 1)
        self.new_code_b = QPushButton(); self.new_code_b.setIcon(icon('refresh')); self.new_code_b.setToolTip('New code: restart the receiver with a fresh code')
        self.new_code_b.setFixedWidth(40); self.new_code_b.clicked.connect(self.new_code); btn_row.addWidget(self.new_code_b)
        sp = self.new_code_b.sizePolicy(); sp.setRetainSizeWhenHidden(True); self.new_code_b.setSizePolicy(sp); self.new_code_b.hide()   # its room stays, so the cards keep their width when it shows (user 2026-12-14)
        self.code.setText('')
        left.addStretch(1)                # the Wi-Fi code goes above the list (empty while the receiver waits), added below
        dest_title = QLabel('SAVE TO'); dest_title.setObjectName('ImportEyebrow'); left.addWidget(dest_title)
        box_ = QFrame(); box_.setObjectName('ImportDest'); box_.setStyleSheet('QFrame#ImportDest {border:1px solid #3a414b; border-radius:8px; background:#1a1e24;}')
        dest_row = QHBoxLayout(box_); dest_row.setContentsMargins(10, 6, 6, 6); dest_row.setSpacing(8); box_.setMinimumWidth(130); box_.setMaximumWidth(300)
        fi = QLabel(); fi.setPixmap(icon('projects').pixmap(20, 20)); dest_row.addWidget(fi)
        self.location = ElidedLabel(); self.location.setToolTip(self.library); dest_row.addWidget(self.location, 1)
        left.addWidget(box_, 3); self._show_library()
        opts = QHBoxLayout(); self.change_b = QPushButton('Change folder'); self.change_b.clicked.connect(lambda: self.pick_caps_dir() if self.tabs.currentIndex() else self.pick_library()); opts.addWidget(self.change_b)
        self.default_c = QCheckBox('Default'); self.default_c.setToolTip('New and imported projects go here from now on')
        self.default_c.toggled.connect(lambda on: set_default(self.library) if on else None); opts.addWidget(keep_room(self.default_c)); left.addLayout(opts)   # its room stays on the picture tabs: the strip does not shift between tabs
        connection.setFixedHeight(body.sizeHint().height() + 2); box.addWidget(connection); box.addLayout(content, 1); self.connection = connection
        listing = QFrame(); listing.setObjectName('ImportList')
        right = QVBoxLayout(listing); right.setContentsMargins(18, 12, 18, 10); right.setSpacing(9)
        self.list_title = QLabel('STEP 2 · CHOOSE PROJECTS'); self.list_title.setObjectName('ImportEyebrow')   # same blue heading as Step 1 (it was plain white)
        self.selection = QLabel('Connect to see scanner projects'); self.selection.setObjectName('ImportHint')
        self.refresh_b = QPushButton(' Refresh'); self.refresh_b.setIcon(icon('refresh')); self.refresh_b.setToolTip('Read the scanner again; reconnects if it stopped answering')
        self.refresh_b.clicked.connect(self.refresh)
        self.tabs = QTabBar(self); self.tabs.setDrawBase(False); self.tabs.setExpanding(False)
        for t in ('Projects', 'Screenshots', 'Screen recordings'): self.tabs.addTab(t)
        self.tabs.setStyleSheet('QTabBar::tab {background:#20252c; color:#a4b0bf; padding:7px 18px; border:1px solid #36414f; border-radius:6px; margin-right:6px;}'
                                'QTabBar::tab:selected {background:#2b3a4d; color:#e6edf6; border-color:#5b9df0;} QTabBar::tab:hover {color:#e6edf6;}')
        self.tabs.currentChanged.connect(self._tab)           # the shell moves these into the header bar, next to the page name
        self._caps_rows = None; self._thumbs = 0
        # the scanner itself: a small card with its name, serial and storage (shown once connected)
        self.dev_card = QFrame(); self.dev_card.setObjectName('ImportDevice')    # always shown: its room never jumps the table
        self.dev_card.setStyleSheet('QFrame#ImportDevice {border:1px solid #3a414b; border-radius:8px; background:#1a1e24;}')
        dc = QHBoxLayout(self.dev_card); dc.setContentsMargins(12, 8, 12, 8); dc.setSpacing(12)
        di = QLabel(); di.setPixmap(icon('usb').pixmap(24, 24)); dc.addWidget(di)
        dv = QVBoxLayout(); dv.setSpacing(4); top = QHBoxLayout()
        name = QLabel('MIRACO'); name.setStyleSheet('font-weight:600;'); top.addWidget(name); top.addStretch(1)
        self.eye_b = QPushButton(); self.eye_b.setIcon(icon('visible-only')); self.eye_b.setIconSize(QSize(16, 16)); self.eye_b.setCheckable(True); self.eye_b.setFixedSize(26, 22); self.eye_b.setToolTip('Show the serial number (hidden so it stays out of screenshots)')
        self.eye_b.setStyleSheet('QPushButton {border:none; background:transparent; border-radius:4px;} QPushButton:hover {background:#2a3038;} QPushButton:checked {background:#1c2a3d;}')
        self.eye_b.toggled.connect(lambda _on: self._show_serial()); top.addWidget(self.eye_b)
        self.dev_serial = QLabel(''); self.dev_serial.setObjectName('ImportHint')
        self.dev_serial.setFixedWidth(self.dev_serial.fontMetrics().horizontalAdvance('serial WWWWWWWWWWWWWWWWW') )   # same width shown or hidden
        top.addWidget(self.dev_serial)
        # the serial to the clipboard without showing it first, for a support message (user 2026-12-10: "a copy button of serial would be nice")
        self.copy_serial_b = QPushButton('Copy'); self.copy_serial_b.setToolTip('Copy the serial number'); self.copy_serial_b.setFixedHeight(22); self.copy_serial_b.hide()
        self.copy_serial_b.setStyleSheet('QPushButton {border:1px solid #3a414b; background:transparent; border-radius:4px; padding:0 8px; color:#a4b0bf;} QPushButton:hover {background:#2a3038; color:#e6edf6;}')
        self.copy_serial_b.clicked.connect(self._copy_serial); top.addWidget(self.copy_serial_b); dv.addLayout(top); self._serial = ''
        self.dev_bar = QProgressBar(); self.dev_bar.setFixedHeight(8); self.dev_bar.setTextVisible(False); dv.addWidget(self.dev_bar)
        self.dev_info = QLabel(''); self.dev_info.setObjectName('ImportHint')
        # with the scanner it belongs to, not among the list's buttons (user 2026-12-10: "move this ... to the miraco thing")
        self.dev_foot = QHBoxLayout(); self.dev_foot.setSpacing(8); self.dev_foot.addWidget(self.dev_info, 1); dv.addLayout(self.dev_foot)
        self.dev_bar.setRange(0, 1000); self.dev_bar.setValue(0)
        dc.addLayout(dv, 1); self.dev_card.setFixedWidth(560)
        keep_room(self.dev_card); self.dev_card.hide()          # its room is kept while empty: nothing jumps when it fills in
        self.code_box.setFixedSize(560, self.dev_card.sizeHint().height())     # the same card size: the slot never grows
        pick_row = QHBoxLayout(); pick_row.setSpacing(8)
        self.all_b = QPushButton('Select all'); self.all_b.clicked.connect(lambda: self.select_all(True)); pick_row.addWidget(self.all_b)
        self.none_b = QPushButton('Clear'); self.none_b.clicked.connect(lambda: self.select_all(False)); pick_row.addWidget(self.none_b)
        pick_row.addWidget(self.refresh_b)
        # the two cameras' files without importing a whole project for them (user 2026-12-10)
        self.calib_b = QPushButton('Get calibration files'); self.calib_b.setEnabled(False); self.calib_b.clicked.connect(self.get_camera_files); self._calib_busy = False
        self.calib_b.setToolTip('Copies the scanner\'s own calibration files to this PC, so the app can scan with it.\nNeeds one scan saved on the scanner in Near mode and one in Far mode. About 50 frames each is enough.')
        self.calib_b.setFixedHeight(24); self.calib_b.setStyleSheet('QPushButton {border:1px solid #3a414b; background:#272d36; border-radius:4px; padding:0 10px;} QPushButton:hover {background:#2f3742;} QPushButton:disabled {color:#6f7b8b;}')
        self.dev_foot.addWidget(self.calib_b); self._calibDone.connect(self._camera_files_done); pick_row.addSpacing(8); pick_row.addWidget(self.selection, 1)
        # the heading and the buttons share the scanner card's height, the count sits beside the buttons: one row less
        # above the list (user 2026-12-10: "move this camera thing to the top a bit and make some more room")
        picks = QVBoxLayout(); picks.setSpacing(8); picks.addWidget(self.list_title); picks.addStretch(1); picks.addLayout(pick_row)
        # the Wi-Fi code shares the scanner card's slot (empty in Wi-Fi mode): Step 2 and the table never move for it
        slot = QWidget(); sg = QGridLayout(slot); sg.setContentsMargins(0, 0, 0, 0)
        sg.addWidget(self.dev_card, 0, 0, Qt.AlignTop); sg.addWidget(self.code_box, 0, 0, Qt.AlignTop)
        top_row = QHBoxLayout(); top_row.addLayout(picks, 1); top_row.addWidget(slot, 0, Qt.AlignTop); right.addLayout(top_row)
        self.files = QTreeWidget(); self.files.setVerticalScrollMode(QAbstractItemView.ScrollPerPixel); self.files.setVerticalScrollBarPolicy(Qt.ScrollBarAlwaysOn)   # its room is always there: the columns jumped when it appeared (user 2026-12-10)
        self.files.verticalScrollBar().setSingleStep(24)   # by row it jumped past a whole opened project (user 2026-12-10: "scroll bar ... skips entire top")
        self.files.setHeaderLabels(['Project name', 'Copy', 'Sides', 'Models', 'Models copy', 'Full', 'Full copy', 'Mesh', 'On this PC', 'Scanned', 'Status'])
        self.files.setRootIsDecorated(True); self.files.setIndentation(30); self.files.setExpandsOnDoubleClick(False); self.files.setColumnWidth(0, 280)
        # the name takes whatever width is left and Status only what its words need: Status used to stretch across a
        # third of the list while long names were cut (user 2026-12-10: "status shorter and project name longer")
        from PySide6.QtWidgets import QHeaderView
        hd = self.files.header(); hd.setStretchLastSection(False); hd.setSectionResizeMode(0, QHeaderView.Stretch); hd.setMinimumSectionSize(40)
        self.files.setColumnWidth(10, self.files.fontMetrics().horizontalAdvance('Seen before') + 44)
        for c in (3, 4, 5, 6): self.files.headerItem().setTextAlignment(c, Qt.AlignRight | Qt.AlignVCenter)
        for col, w in self.COL_W: self.files.setColumnWidth(col, w)   # room for '1.8 GB', 'under a minute'
        # the sort last clicked, kept between runs; first time: Scanned, newest first. By name was the old default, but the
        # names are month-day-year, so a 2024 scan sorted above this week's (user 2026-12-12: "do it save your last filter?")
        from app2 import general_prefs
        try: col, up = general_prefs.get("import_sort"); col = int(col) if 0 <= int(col) < self.files.columnCount() else 9
        except (TypeError, ValueError): col, up = 9, False
        self.files.setSortingEnabled(True); self.files.sortByColumn(col, Qt.AscendingOrder if up else Qt.DescendingOrder)   # click a header to sort by it
        self.files.header().sortIndicatorChanged.connect(lambda c, order: general_prefs.save(import_sort=[int(c), order == Qt.AscendingOrder]))
        self.files.header().setToolTip('Click a column to sort by it; click again to reverse')
        fm = self.files.header().fontMetrics()                 # every column fits its title plus the sort arrow
        for col in range(self.files.columnCount()):
            need = fm.horizontalAdvance(self.files.headerItem().text(col)) + 40
            if self.files.columnWidth(col) < need: self.files.setColumnWidth(col, need)
        self.files.setStyleSheet('QHeaderView::section {border:none; border-right:1px solid #3a414b; padding-left:8px; padding-right:18px;}'   # room for the sort arrow
                                 'QHeaderView::section:hover {background:#2f3640;}'
                                 'QScrollBar:vertical {background:#14191f; width:14px; margin:0; border:none;}'
                                 'QScrollBar::handle:vertical {background:#4b5663; border-radius:3px; min-height:30px; margin:2px 3px;}'
                                 'QScrollBar::handle:vertical:hover {background:#5b6673;}'
                                 'QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {height:0;}'
                                 'QScrollBar::add-page:vertical, QScrollBar::sub-page:vertical {background:none;}'
                                 )
        cap = QWidget(); cap.setFixedHeight(self.files.header().sizeHint().height()); cap.setStyleSheet('background:#2a2f37;')
        self.files.addScrollBarWidget(cap, Qt.AlignTop)          # the scrollbar starts under the header row, not beside it
        self.files.header().geometriesChanged.connect(lambda c=cap: c.setFixedHeight(self.files.header().height()))   # its real height, after styling
        QTimer.singleShot(0, lambda c=cap: c.setFixedHeight(self.files.header().height()))
        self.names = load_names(); self.files.itemDoubleClicked.connect(self._rename)
        self.files.setContextMenuPolicy(Qt.CustomContextMenu); self.files.customContextMenuRequested.connect(self._row_menu)
        self.files.itemExpanded.connect(self._expanded); self.files.itemCollapsed.connect(self._collapsed)
        self.files.itemClicked.connect(self._toggle_copy); self.files.itemChanged.connect(self._ticked); self._ticking = False
        self.files.setColumnHidden(1, True)                     # the choice is the tick on Models or Full
        self.files.itemChanged.connect(self.update_selection); self.files.currentItemChanged.connect(self.update_selection)
        right.addWidget(self.files, 1)
        self.caps = CapList()
        self.caps.setIconSize(QSize(CAP_W, CAP_H)); self.caps.setWordWrap(True)
        self.caps.setStyleSheet('QListWidget {background:#14191f; border:1px solid #36414f; border-radius:6px;} QListWidget::item {background:transparent; border:none;}'
                                'QScrollBar:vertical {background:#14191f; width:14px; margin:0; border:none;} QScrollBar::handle:vertical {background:#4b5663; border-radius:3px; min-height:30px; margin:2px 3px;}'
                                'QScrollBar::handle:vertical:hover {background:#5b6673;}'
                                'QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {height:0;} QScrollBar::add-page:vertical, QScrollBar::sub-page:vertical {background:none;}')
        self.caps_look = self.caps.look
        self.caps.itemClicked.connect(self._cap_clicked); self._cap_data = {}
        self.caps_bar = QWidget(); cb2 = QHBoxLayout(self.caps_bar); cb2.setContentsMargins(0, 0, 0, 0); cb2.setSpacing(8)
        self.caps_dest = ElidedLabel(); self.caps_change = QPushButton('Change folder'); self.caps_change.clicked.connect(self.pick_caps_dir)
        # The same look as SAVE TO in Step 1 (2026-12-03: "make screenshot and screen recording save to look a bit more like the
        # import from scanner one"): the small heading, the folder in a box with its icon and ~ for home, the button beside it.
        caps_title = QLabel('SAVE TO'); caps_title.setObjectName('ImportEyebrow'); cb2.addWidget(caps_title)
        caps_box = QFrame(); caps_box.setObjectName('ImportDest'); caps_box.setStyleSheet('QFrame#ImportDest {border:1px solid #3a414b; border-radius:8px; background:#1a1e24;}')
        cr = QHBoxLayout(caps_box); cr.setContentsMargins(10, 6, 6, 6); cr.setSpacing(8)
        ci = QLabel(); ci.setPixmap(icon('projects').pixmap(20, 20)); cr.addWidget(ci); cr.addWidget(self.caps_dest, 1)
        caps_box.setFixedWidth(360); cb2.addWidget(caps_box); cb2.addWidget(self.caps_change); cb2.addStretch(1); self.caps_bar.hide()
        right.addWidget(self.caps_bar)
        self.caps.itemChanged.connect(self.update_selection); self.caps.hide(); right.addWidget(self.caps, 1)
        self._capsListed.connect(self._caps_ready); self._capThumb.connect(self._cap_thumb)
        self.detail = QLabel('Full project import includes raw scan files and any finished results.')
        self.detail.setObjectName('ImportHint'); self.detail.setWordWrap(True)
        self.slow_note = QLabel(''); self.slow_note.setWordWrap(True); self.slow_note.setStyleSheet('color:%s;' % T['warn'])
        # one line under the list for both: the warning used to have a line of its own that sat empty almost always
        # (user 2026-12-10: "is there a reason why this part is empty")
        notes = QHBoxLayout(); notes.setSpacing(16); notes.addWidget(self.detail, 1); notes.addWidget(self.slow_note, 1); right.addLayout(notes)
        # the picked project's side previews (the scanner's own data/<side>/preview.png), read off the device in the
        # background so a slow USB read never holds the page
        strip = QWidget(); self.previews = QHBoxLayout(strip); strip.setVisible(False); self.previews.setContentsMargins(0, 4, 0, 0); self.previews.setSpacing(8)
        self.previews.addStretch(1); strip.setFixedHeight(PREVIEW + 8); strip.hide(); right.addWidget(strip); self.preview_strip = strip   # shown once a project is picked
        self._preview_for = None; self._previewed.connect(self._show_previews)
        content.addWidget(listing, 1)
        # no "0%" while nothing runs: the percent shows only once a copy reports progress
        self.progress = QProgressBar(); self.progress.setRange(0,100); self.progress.setValue(0); self.progress.setTextVisible(False); box.addWidget(self.progress)
        # its room is always kept and it only shows during a copy: shown empty at rest and hidden on Connect, it made
        # the whole list jump taller (user 2026-12-10: "refresh makes window bigger or something adjusts and removes something")
        self.progress.setStyleSheet('QProgressBar {background:%s; border:1px solid %s; border-radius:5px; text-align:center; color:#ffffff; font-weight:600;}'
                                    'QProgressBar::chunk {background:#2b64ad; border-radius:4px;}' % (T['well'], T['line']))   # white text on a deeper blue reads on both halves (user 2026-12-14)
        keep = self.progress.sizePolicy(); keep.setRetainSizeWhenHidden(True); self.progress.setSizePolicy(keep); self.progress.hide()
        self.status = QLabel(''); self.status.setWordWrap(True); self.status.setMinimumWidth(1)
        actions = QHBoxLayout(); actions.setSpacing(10)
        self.copy_b = QPushButton('Import selected projects'); self.copy_b.setObjectName('ImportPrimary'); self.copy_b.clicked.connect(self.copy); actions.addWidget(self.copy_b)
        self.stop_b = QPushButton('Cancel transfer'); self.stop_b.clicked.connect(self.cancel); actions.addWidget(self.stop_b)
        actions.addWidget(self.status, 1)                    # the status line sits between the buttons, not on a row of its own
        self.close_b = QPushButton('Back'); self.just_imported = False; self.close_b.clicked.connect(self.dismiss); actions.addWidget(self.close_b)
        box.addLayout(actions)
        self.timer = QTimer(self); self.timer.setSingleShot(True); self.timer.timeout.connect(self.timed_out)
        self.transport_changed(); self._buttons(); self.hide()
        self._dot_timer = QTimer(self); self._dot_timer.timeout.connect(self._tick_dots); self._dot_timer.start(450)
        self._usb_timer = QTimer(self); self._usb_timer.timeout.connect(self.refresh_usb_state); self._usb_timer.start(2000)   # live USB mode

    def present(self):
        self.show(); self.raise_()

    def pick_library(self):
        d = QFileDialog.getExistingDirectory(self, 'Save imported projects to', self.library)
        if not d: return
        self.library = str(Path(d).resolve()); self._picked_here = True; self._show_library()
        if self.default_c.isChecked(): set_default(self.library)

    _picked_here = False

    def showEvent(self, event):
        """The Projects folder may have changed in Preferences since this page was made: follow it, unless a folder was picked here."""
        if not self._picked_here and self._from_default:
            current = str(Path(default_dir()).expanduser().resolve())
            if current != self.library: self.library = current; self._show_library()
        self._auto_connected = False                   # opening the page again may connect by itself again
        super().showEvent(event)

    def _show_library(self):
        home = str(Path.home()); t = self.library.replace(home, '~', 1) if self.library.startswith(home) else self.library
        self.location.setText(t); self.location.setToolTip(self.library)
        if hasattr(self, 'tabs') and self.tabs.currentIndex(): self._show_caps_dest()      # the strip shows the open tab's folder

    def refresh_usb_state(self):
        mode = usb_mode(); wifi = self.transport.currentIndex() == 1
        text = {'transfer': ('#6ccf8e', 'Scanner in File Transfer'), 'pc': ('#f2b43a', 'In PC mode: pick File Transfer'),
                'other': ('#f2b43a', 'Found: pick File Transfer on it'), None: (T['ink3'], 'No scanner on USB')}[mode]
        self.way_b[0].set_state(*text)
        if not (self.proc and self.mode == 'wifi'): self.way_b[1].set_state(T['ink3'], 'Receiver off')
        # File Transfer is on and this page is open: connect by itself, once per plug-in (it said "Scanner connected" and still
        # wanted Connect USB pressed, user 2026-12-10). After Stop reading it does not start again until the mode changes.
        if mode != 'transfer': self._auto_connected = False
        elif not wifi and self.isVisible() and not self.root and not self.proc and not getattr(self, '_auto_connected', False):
            self._auto_connected = True; self.status.setText('The scanner is in File Transfer. Connecting...'); QTimer.singleShot(0, self.connect)

    def transport_changed(self):
        wifi = self.transport.currentIndex() == 1
        for k, b in self.way_b.items(): b.setChecked(k == self.transport.currentIndex())
        self.refresh_usb_state()
        self.help.setText('Same Wi-Fi network for both. Enter the code shown below on the scanner.' if wifi else
                          'Copies go to this PC. The scanner keeps its originals.')
        self.connect_b.setToolTip(self.help.text())
        self.connect_b.setText('Start Wi-Fi receiver' if wifi else 'Connect USB')
        self.status.setText('Start the receiver, then send projects from the scanner.' if wifi else 'Choose File Transfer on the scanner, then connect USB.')
        self._side_picks = {}; self.just_imported = False; self._wifi_received = []; self._received_view(wifi)
        self.code.setText(''); self.dev_card.hide(); self.files.clear(); self.caps.clear(); self._caps_rows = None; self._cap_data = {}; self.root = None; self.incomplete = False; self._side()
        self.tabs.setVisible(not wifi)
        self.list_title.setText('STEP 2 \u00b7 ' + ('RECEIVED PROJECTS' if wifi else 'CHOOSE PROJECTS'))
        if wifi: self.tabs.setCurrentIndex(0)             # screenshots and recordings come over the cable only
        self._buttons(); self.update_selection()

    def _buttons(self):
        busy = self.proc is not None
        self.transport.setEnabled(not busy and not self.receipt)
        for c in getattr(self, 'way_b', {}).values(): c.setEnabled(not busy and not self.receipt)
        receiving = busy and self.mode == 'wifi'
        self.connect_b.setEnabled(not busy or receiving)
        if self.transport.currentIndex() == 1: self.connect_b.setText('Stop Wi-Fi receiver' if receiving else 'Start Wi-Fi receiver')
        self.connect_b.setStyleSheet('QPushButton {background:#d9534f; color:white;} QPushButton:hover {background:#e06561;}' if receiving else '')   # red while it stops something
        if hasattr(self, 'code_box'): self.code_box.setVisible(receiving and bool(self.code.text())); self.new_code_b.setVisible(receiving)
        usb = self.transport.currentIndex() == 0
        # one button at a time: Connect before the scanner is open, Refresh after (both did the same, user 2026-12-10: "whats the point lol")
        if usb: self.connect_b.setText('Disconnect USB' if self.root else 'Connect USB'); self.connect_b.setEnabled(not busy)
        if hasattr(self, 'refresh_b'): self.refresh_b.setEnabled(not busy and (bool(self.root) or not usb))
        if hasattr(self, 'calib_b'): self.calib_b.setEnabled(not busy and bool(self.root) and self.mode != 'wifi' and not self._calib_busy)
        self.files.setEnabled(not busy or receiving); self.caps.setEnabled(not busy); self.tabs.setEnabled(not busy)
        tree = self.caps if self.tabs.currentIndex() else self.files
        self.all_b.setEnabled(not busy and (tree.count() if tree is self.caps else tree.topLevelItemCount()) > 0)
        self.none_b.setEnabled(not busy and (tree.count() if tree is self.caps else tree.topLevelItemCount()) > 0)
        selected = bool(self.caps_picked()) if self.tabs.currentIndex() else (any(self.picked(self.files.topLevelItem(i)) for i in range(self.files.topLevelItemCount())) or bool(getattr(self, '_side_picks', None)))
        self.copy_b.setEnabled(not busy and bool(self.root) and selected and not self.incomplete)
        for b in (self.copy_b, self.all_b, self.none_b): b.setVisible(usb)      # Wi-Fi projects arrive whole: nothing to pick or import
        self.stop_b.setMinimumHeight(self.copy_b.sizeHint().height())     # the bottom row keeps its height without the Import button
        self.stop_b.setEnabled(busy and self.mode != 'unmount')
        self.stop_b.setText('Stop reading' if busy and self.mode in ('mount', 'list') else 'Cancel transfer')   # reading the list is not a transfer (user 2026-12-10: "there is no stop tho")
        self.close_b.setEnabled(not busy or receiving)        # Show in Your projects works while the Wi-Fi receiver waits: it stops it

    @staticmethod
    def _code_html(code, ip):
        return ('<table width="100%%" cellspacing="0" cellpadding="0"><tr>'
                '<td valign="middle" style="white-space:nowrap;"><div style="font-size:16px;font-weight:600;color:#e6edf6;">Enter this code on the scanner</div>'
                '<div style="font-size:13px;color:#a3aab3;">Share to PC on the scanner · same Wi-Fi · this PC %s</div></td>'
                '<td valign="middle" align="right"><span style="font-size:34px;font-weight:700;letter-spacing:6px;color:#91c0fa;">%s</span></td>'
                '</tr></table>' % (ip, code))

    @staticmethod
    def _receiving_html(name, got, rate):
        """The Wi-Fi card while a project comes in: what is arriving and how fast, in place of the code."""
        more = nice(got) + ' so far' + (' · %.1f MB/s' % (rate / 1048576) if rate else '')
        return ('<table width="100%%" cellspacing="0" cellpadding="0"><tr>'
                '<td valign="middle" style="white-space:nowrap;"><div style="font-size:16px;font-weight:600;color:#e6edf6;">Receiving %s</div>'
                '<div style="font-size:13px;color:#a3aab3;">%s · keep the scanner on this screen until it finishes</div></td></tr></table>') % (html.escape(name), more)

    def _wifi_receiving(self, name=None, got=None, rate=None):
        if name: self._wifi_name = name
        name = getattr(self, '_wifi_name', None) or 'a project'
        if got is not None: self._wifi_got = got
        if rate is not None: self._wifi_rate = rate
        self.code.setText(self._receiving_html(name, getattr(self, '_wifi_got', 0), getattr(self, '_wifi_rate', 0)))
        self.code_box.setVisible(self.proc is not None)
        self.way_b[1].set_state('#6ccf8e', ('Receiving ' + name) if len(name) <= 26 else ('Receiving ' + name[:24] + '...'))

    def _fix_connect_width(self):
        """One width for every label the Step 1 button shows, measured with its real style: Wi-Fi on and off must not
        move the strip, and no label may be cut off (user 2026-12-13)."""
        b = self.connect_b; keep = b.text(); b.ensurePolished(); w = 0
        for t in ('Connect USB', 'Disconnect USB', 'Start Wi-Fi receiver', 'Stop Wi-Fi receiver'):
            b.setText(t); w = max(w, b.sizeHint().width())
        b.setText(keep); b.setMinimumWidth(w + 12); b.setMaximumWidth(w + 12)

    def _place_received(self, stage):
        """Wi-Fi already brought whole projects to this PC (into a holding folder in the library): move each into the
        library as is (a rename on the same drive, instant), then empty the holding folder. No Models/Full step: it's here."""
        stage = Path(stage); source = stage / 'Projects' if (stage / 'Projects').is_dir() else stage
        placed = []; attention = []
        for proj in sorted(p for p in source.iterdir() if p.is_dir() and not p.is_symlink() and (p / 'data').is_dir()):
            from app2.transfer.incoming import install_received, received_target
            from app2.transfer.projects import library_folder
            target = received_target(proj, library_folder(self.library, proj.name))
            from app2.transfer.projects import MODELS_ONLY_MARK
            from scanner.adopt_device_scan import has_raw_frames
            was_models = (target / MODELS_ONLY_MARK).exists()
            try: install_received(proj, target)
            except (OSError, ValueError):
                attention.append(proj.name + ': could not update this copy. Send the project again.'); continue
            if was_models and has_raw_frames(target):     # the models-only copy got its frames: a full project now (user 2026-12-14: "it didnt say")
                (target / MODELS_ONLY_MARK).unlink(missing_ok=True)
                attention.append(proj.name + ': its scan frames were added to the models-only copy you had. It is a full project now and can be built.')
            try:
                report = adopt_project(target)
                if report['issues']: attention.append(proj.name + ': ' + issue_summary(report))
            except (OSError, ValueError) as exc:
                attention.append(proj.name + ': could not prepare raw scan frames: ' + str(exc))
            if self.names.get(proj.name):
                try: rename_project(str(target), self.names[proj.name])
                except (OSError, ValueError): pass
            placed.append((proj.name, target)); self.imported.emit(str(target))
        try:
            if stage.name != '.wifi-incoming' and '.wifi-incoming' in stage.parts and not any(source.iterdir()):
                shutil.rmtree(stage)   # keep any failed incoming project for a later retry
        except OSError: pass
        self._received_view(True)
        names = {n for n, _ in placed}
        self._wifi_received = [n for n in getattr(self, '_wifi_received', []) if n not in names] + [n for n, _ in placed]
        self.files.clear()                 # only the newest project shows; earlier ones are named in the line above the list
        for name, target in placed:
            try: sides = sum(1 for d in (target / 'data').iterdir() if d.is_dir())
            except OSError: sides = 0
            size = disk_usage.folder_bytes(str(target))
            it = ProjectItem([name, '', str(sides), '', '', nice(size), '', '', 'Yes', scanned_text(name), 'Received ' + datetime.now().strftime('%I:%M %p').lstrip('0')])
            it.setData(0, Qt.UserRole, name); it.setData(0, Qt.UserRole + 1, dict(name=name, sized=True, sides=sides, full=size, path=str(target)))
            it.setChildIndicatorPolicy(QTreeWidgetItem.ShowIndicator)
            self.files.addTopLevelItem(it);self._relabel(it)
        if placed:                         # the one that just came stays open with its sides, as it was while arriving
            last = self.files.topLevelItem(self.files.topLevelItemCount() - 1); self.files.setCurrentItem(last)
            self._preview_for = None; self._load_previews(last)
        self.files.setColumnWidth(10, max(self.files.columnWidth(10), max((self.files.fontMetrics().horizontalAdvance(self.files.topLevelItem(i).text(10)) for i in range(self.files.topLevelItemCount())), default=0) + 40))   # "Received 10:42 PM" whole
        self.root = None; self.just_imported = self.just_imported or bool(placed)
        if placed: self.close_b.setText('Show in Your projects')
        t0 = getattr(self, '_wifi_t0', None) or self._t0; self._wifi_t0 = None; self._wifi_name = None; self._wifi_got = 0; self._wifi_rate = 0
        self.status.setText(('Received %d project%s over Wi-Fi in %s. They are in Your projects.' % (len(placed), 's' if len(placed) != 1 else '', clock(time.monotonic() - t0)))
                            if placed else 'Nothing complete arrived. Send the project again from the scanner.')
        if placed and self.proc is not None and self.mode == 'wifi': self.status.setText(self.status.text() + ' The receiver is still on: send the next one from the scanner.')
        if attention: self.status.setText(self.status.text() + ' ' + ' '.join(attention))
        self.update_selection()

    COL_W = ((1, 118), (2, 55), (3, 115), (4, 105), (5, 115), (6, 105), (7, 60), (8, 90), (9, 150))

    def _received_view(self, on):
        """Wi-Fi lists what already arrived: no Models/Full choice or USB copy times, just the project, sides, size, status."""
        for col in (3, 4, 6, 7): self.files.setColumnHidden(col, on)
        # Wi-Fi brings one project at a time: it shows open with its sides, no arrow to fold it (user 2026-12-14)
        self.files.setRootIsDecorated(not on); self.files.setItemsExpandable(not on)
        if not on:                         # back to USB: every column gets its room again (user 2026-12-14: Models came back a sliver)
            fm = self.files.header().fontMetrics()
            for col, w in self.COL_W: self.files.setColumnWidth(col, max(w, fm.horizontalAdvance(self.files.headerItem().text(col)) + 40))
        self.files.headerItem().setText(0, 'Project name'); self.files.headerItem().setText(5, 'Size' if on else 'Full')

    def _row_menu(self, pos):
        """Right-click a project: Rename, and for one on this PC, Open and Show in folder."""
        item = self.files.itemAt(pos)
        if item is None or item.parent() is not None: return
        row = item.data(0, Qt.UserRole + 1) or {}
        from app2.transfer.projects import library_folder
        path = row.get('path') or str(library_folder(self.library, item.data(0, Qt.UserRole)))
        m = QMenu(self); here = os.path.isdir(os.path.join(path, 'data'))
        m.addAction('Rename...', lambda: self._rename(item, 0))
        a = m.addAction('Open', lambda: self.imported.emit(path) or self.open_requested.emit(path)); a.setEnabled(here)
        b = m.addAction('Show in folder', lambda: QDesktopServices.openUrl(QUrl.fromLocalFile(path))); b.setEnabled(here)
        name = item.data(0, Qt.UserRole)
        c = m.addAction('Use its calibration files', lambda: self.get_camera_files(only=name)); c.setEnabled(bool(self.root) and self.mode != 'wifi' and not self._calib_busy and self.proc is None)
        c.setToolTip('Copies this scan\'s calibration files to this PC. The app tells by itself whether they are for Near or Far.'); m.setToolTipsVisible(True)
        m.exec(self.files.viewport().mapToGlobal(pos))

    def new_code(self):
        """Restart the Wi-Fi receiver: the scanner then shows a fresh code to enter."""
        if self.proc and self.mode == 'wifi': self._restart_wifi = True; self.cancel()

    def connect(self):
        if self.proc and self.mode == 'wifi': self.cancel(); return          # the button is Stop while the receiver waits
        if self.proc: return
        if self.transport.currentIndex() == 0 and self.root: self.disconnect_usb(); return      # the button reads Disconnect USB then
        self.connect_requested.emit('wifi' if self.transport.currentIndex() == 1 else 'usb')

    def disconnect_usb(self):
        """Let go of the scanner and stay on Import, so it can be switched to PC mode or Wi-Fi without leaving the page
        (user 2026-12-10: "a button for usb disconnect so we can switch it to ... wifi ... or pc mode")."""
        if self.proc: return
        self._preview_for = None; self._thumbs += 1; self.stop_sizes(); self._auto_connected = True     # and no connecting again by itself
        if self.receipt and self.receipt.get('owned'):
            self._stay = True; self.run('unmount', ['--mountpoint', self.receipt['mountpoint'], '--token', self.receipt['token']])
        else: self._released()

    def _released(self):
        self.receipt = None; self.root = None; self.files.clear(); self.caps.clear(); self._caps_rows = None; self._cap_data = {}
        self.dev_card.hide(); self._buttons(); self.update_selection()
        self.status.setText('USB released. The scanner can now be switched to PC mode or Wi-Fi, or unplugged.')

    def start_transport(self):
        if self.transport.currentIndex() == 1:
            self.root = None; self.files.clear()
            self.run('wifi', ['--dest', self.library])
        elif self.root and self._root_ok():
            self.scan()
        else:
            self.root = None; self.receipt = None; self._side()
            self.run('mount', ['--mountpoint', self.mountpoint])

    def _root_ok(self):
        """The scanner still answers through our mount; a dead one (I/O error, or gone) is released so we can mount again."""
        try: os.listdir(self.root); return True
        except OSError:
            subprocess.run(['fusermount', '-u', self.mountpoint], capture_output=True, timeout=10)   # our own mount only
            return False

    def refresh(self):
        """Read the list again. A mount that stopped answering (I/O errors) is released first, then connected again."""
        if self.proc: return
        self.stop_sizes()
        if self.root and self.transport.currentIndex() == 0 and not self._root_ok():
            self.status.setText('The scanner stopped answering. Reconnecting...')
        self.connect_requested.emit('wifi' if self.transport.currentIndex() == 1 else 'usb')     # read again (the Connect button would disconnect)

    def scan(self):
        self._received_view(False); self._caps_rows = None; self._cap_data = {}
        self.files.clear(); self._show_remembered(); self.run('list', ['--root', self.root, '--dest', self.library])

    KINDS = {1: 'image', 2: 'video'}
    PAGES = (('Import from scanner', 'Bring complete scanner projects into this PC workspace. Raw scans and finished results stay together.'),
             ('Import screenshots', "Copy pictures of the scanner's screen to this PC. Click one to see it larger. The scanner keeps its originals."),
             ('Import screen recordings', "Copy the scanner's screen recordings to this PC. Click one to play it. The scanner keeps its originals."))
    def _tab(self, i):
        """Projects / Screenshots / Recordings: one list shown at a time; the scanner and its mount are shared."""
        # the same strip and heading on all three tabs; Save to in the strip shows the open tab's folder. Screenshots and
        # Screen recordings had a layout of their own (user 2026-12-10: "match it to projects too")
        self.files.setVisible(i == 0); self.caps.setVisible(i > 0); self.caps_bar.setVisible(False)
        # Default on the picture tabs: shown ticked and fixed, because a folder chosen there is always remembered
        # (user 2026-12-10: "no default button for folder on screen shots or screen recording?")
        held = self.default_c.blockSignals(True)
        if i and self.default_c.isEnabled(): self._default_was = self.default_c.isChecked()
        self.default_c.setChecked(True if i else getattr(self, '_default_was', self.default_c.isChecked())); self.default_c.setEnabled(i == 0)
        self.default_c.setToolTip('New and imported projects go here from now on' if i == 0 else 'The folder chosen here is always remembered for %s' % ('screenshots', 'screen recordings')[i - 1])
        self.default_c.blockSignals(held)
        self.list_title.setText('STEP 2 \u00b7 ' + ('RECEIVED PROJECTS' if self.transport.currentIndex() == 1 else 'CHOOSE PROJECTS', 'CHOOSE SCREENSHOTS', 'CHOOSE SCREEN RECORDINGS')[i])
        if i == 0: self._show_library()
        elif not self.proc: self.status.setText('')         # the projects' line does not belong under pictures
        self.detail.setVisible(i == 0); self.slow_note.setVisible(i == 0)
        if i: self._show_caps_dest()
        if i: self.preview_strip.hide()
        self._side()
        title, sub = self.PAGES[i]; self.page_title.setText(title); self.page_sub.setText(sub)
        if i and self.root and self._caps_rows is None and not self.proc: self._list_caps()
        elif i and self._caps_rows is not None: self._fill_caps()
        elif i == 0 and self.root and self.files.topLevelItemCount() and not getattr(self, 'sizer', None): self.start_sizes()
        if i and not self.root:
            self.caps.clear(); word = ('screenshots', 'screen recordings')[i - 1]; self.copy_b.setText('Import selected ' + word); self._buttons()
            if not self.proc and self.transport.currentIndex() == 0 and usb_mode() == 'transfer':
                self.selection.setText('Connecting to the scanner...'); self.connect()          # File Transfer is on: no separate Connect step needed
            else: self.selection.setText('Plug in the scanner and choose File Transfer on it, then press Refresh to see its ' + word)
        else: self.update_selection()

    def _side(self):
        """Screenshots and Recordings only need the scanner already connected: the connect column steps aside for the grid."""
        self.connection.setVisible(True)

    def _kind(self): return ('screenshots', 'recordings')[self.tabs.currentIndex() - 1]

    def _show_caps_dest(self):
        d = capture_dir(self._kind()); home = str(Path.home())
        self.caps_dest.setText(d.replace(home, '~', 1) if d.startswith(home) else d); self.caps_dest.setToolTip(d + '\nChange it here, or for all of them in File > Preferences.')
        if self.tabs.currentIndex(): self.location.setText(self.caps_dest.text()); self.location.setToolTip(self.caps_dest.toolTip())

    def pick_caps_dir(self):
        d = QFileDialog.getExistingDirectory(self, 'Save %s to' % self._kind(), capture_dir(self._kind()))
        if d: set_capture_dir(self._kind(), d); self._show_caps_dest(); self._fill_caps()

    def _cap_clicked(self, item):
        if self.caps_look.ticked: self.caps_look.ticked = False; return          # that click was the tick circle
        rel = item.data(Qt.UserRole)
        if self.tabs.currentIndex() == 2:                                       # a recording plays in the PC's video player
            QDesktopServices.openUrl(QUrl.fromLocalFile(os.path.join(self.root, rel))); return
        rows = [(self.caps.item(i).data(Qt.UserRole), self.caps.item(i).toolTip()) for i in range(self.caps.count())]
        start = next((i for i, (r, _) in enumerate(rows) if r == rel), 0)
        def get(r):
            if r not in self._cap_data:
                try:
                    with open(os.path.join(self.root, r), 'rb') as f: self._cap_data[r] = f.read()
                except OSError: return b''
            return self._cap_data[r]
        def find(r): return next((self.caps.item(i) for i in range(self.caps.count()) if self.caps.item(i).data(Qt.UserRole) == r), None)
        CaptureViewer(rows, start, get, lambda r: (find(r) is not None and find(r).checkState() == Qt.Checked),
                      lambda r, on: find(r).setCheckState(Qt.Checked if on else Qt.Unchecked), self).exec()

    def _list_caps(self):
        self.stop_sizes(); self.caps.clear(); self.selection.setText('Reading the scanner...'); root = self.root
        def read():
            from app2.transfer.captures import list_captures
            try: rows = list_captures(root)
            except (OSError, ValueError): rows = []
            self._capsListed.emit(rows)
        threading.Thread(target=read, name='import-captures', daemon=True).start()

    def _caps_ready(self, rows):
        self._caps_rows = sorted(rows, key=lambda r: (capture_time(r['name']) or datetime.fromtimestamp(r['modified'])), reverse=True)
        if self.tabs.currentIndex(): self._fill_caps()

    def _fill_caps(self):
        kind = self.KINDS.get(self.tabs.currentIndex()); self.caps.blockSignals(True); self.caps.clear(); todo = []
        dest = Path(capture_dir(self._kind()))
        for r in self._caps_rows or []:
            if r['kind'] != kind: continue
            d = capture_time(r['name']); when = (d.strftime('%b %d, %I:%M %p') if d.year == datetime.now().year else d.strftime('%b %d, %Y')).replace(' 0', ' ') if d else r['name']
            it = QListWidgetItem(QIcon(self._blank(kind)), '%s\n%s%s' % (when, nice(r['size']), ' · on this PC' if (dest / r['name']).exists() else ''))
            it.setCheckState(Qt.Unchecked); it.setData(Qt.UserRole, r['relpath']); it.setFlags(Qt.ItemIsEnabled | Qt.ItemIsSelectable | Qt.ItemIsUserCheckable); it.setToolTip(capture_text(r['name'])); self.caps.addItem(it)
            it.setData(Qt.UserRole + 1, r['kind']); todo.append(r['relpath'])
        self.caps.blockSignals(False); self.update_selection()
        if todo and self.root:                            # pictures fill in one at a time behind the list; a copy stops them
            self._thumbs += 1; gen = self._thumbs; root = self.root
            # A small copy of each picture is kept on this PC after its first read, and a file already imported is read
            # from the PC: opening the tab again does not pull every screenshot off the scanner again (user 2026-12-10:
            # "still gotta find a way to cache screen shots"). The name and size together say which picture it is.
            keep = Path(os.environ.get('XDG_CACHE_HOME') or Path.home()/'.cache')/'pointyoink'/'import-thumbs'
            sizes = {r['relpath']: r.get('size', 0) for r in self._caps_rows or []}
            def read():
                from PySide6.QtGui import QImage
                for rel in todo:
                    if gen != self._thumbs: return
                    name = Path(rel).name; small = keep/('%s.%s.jpg' % (name, sizes.get(rel, 0)))
                    try: data = small.read_bytes()
                    except OSError: data = b''
                    if data: self._capThumb.emit(rel, data); continue
                    local = dest/name; source = os.path.join(root, rel)
                    try:
                        if local.is_file() and local.stat().st_size == sizes.get(rel): source = str(local)
                    except OSError: pass
                    try:
                        if rel.lower().endswith(('.png', '.jpg', '.jpeg')):
                            with open(source, 'rb') as f: data = f.read()
                            self._cap_data[rel] = data
                        else: data = video_frame(source)
                    except OSError: continue
                    if not data: continue
                    self._capThumb.emit(rel, data)
                    try:
                        img = QImage.fromData(data)
                        if not img.isNull(): keep.mkdir(parents=True, exist_ok=True); img.scaled(CAP_W, CAP_H, Qt.KeepAspectRatio, Qt.SmoothTransformation).save(str(small), 'JPG', 88)
                    except OSError: pass
            threading.Thread(target=read, name='import-thumbs', daemon=True).start()

    @staticmethod
    def _blank(kind):
        """The picture before a screenshot or recording loads: a dark tile."""
        pm = QPixmap(CAP_W, CAP_H); pm.fill(QColor('#0d1116')); p = QPainter(pm)
        p.end(); return pm

    def _cap_thumb(self, rel, data):
        pm = QPixmap(); pm.loadFromData(data)
        if pm.isNull(): return
        pm = pm.scaled(CAP_W, CAP_H, Qt.KeepAspectRatio, Qt.SmoothTransformation)
        for i in range(self.caps.count()):
            it = self.caps.item(i)
            if it.data(Qt.UserRole) == rel: it.setIcon(QIcon(pm)); break

    def caps_picked(self):
        return [self.caps.item(i).data(Qt.UserRole) for i in range(self.caps.count()) if self.caps.item(i).checkState() == Qt.Checked]

    def select_all(self, selected):
        if self.tabs.currentIndex():
            for i in range(self.caps.count()): self.caps.item(i).setCheckState(Qt.Checked if selected else Qt.Unchecked)
            return
        for index in range(self.files.topLevelItemCount()):
            it = self.files.topLevelItem(index); it.setCheckState(3, Qt.Checked if selected else Qt.Unchecked)
            if not selected: it.setCheckState(5, Qt.Unchecked)
        if not selected and self._side_picks:            # None clears single sides too, and their tick boxes on the open row
            self._side_picks = {}; name = self._preview_for; self._preview_for = None
            if name: self._load_previews(next((self.files.topLevelItem(i) for i in range(self.files.topLevelItemCount()) if self.files.topLevelItem(i).data(0, Qt.UserRole) == name), None))
        self.update_selection()

    def _list_line(self):
        n = self.files.topLevelItemCount(); coming = self._arriving()
        if not n: return 'Projects you send from the scanner show up here' if self.transport.currentIndex() == 1 else 'Connect to see scanner projects'
        if not self.files.isColumnHidden(3): return '%d project%s on the scanner' % (n, 's' if n != 1 else '')
        got = getattr(self, '_wifi_received', []); before = got[:-1] if not coming else got
        if coming: return coming + ' arriving' + (' · received before: ' + ', '.join(before) if before else '')
        return '%d received' % len(got) + (' · before this one: ' + ', '.join(before) if before else '')

    def _arriving(self):
        """The Wi-Fi project still coming in, by name ('' when none): it is not counted as received yet."""
        return next((self.files.topLevelItem(i).text(0) for i in range(self.files.topLevelItemCount()) if self.files.topLevelItem(i).text(10) == 'Receiving...'), '')

    def update_selection(self, *_args):
        if self.tabs.currentIndex():
            n = len(self.caps_picked()); total = self.caps.count(); word = ('screenshot', 'screen recording')[self.tabs.currentIndex() - 1]
            self.selection.setText((f'{n} selected' if n else f'{total} {word}' + ('s' if total != 1 else '') + ' on the scanner') if total else 'Nothing of this kind on the scanner')
            self.copy_b.setText(f'Import {n} {word}' + ('s' if n != 1 else '') if n else f'Import selected {word}s'); self._buttons(); return
        count = 0; models = full = files = mfiles = nfull = 0; known = True
        for index in range(self.files.topLevelItemCount()):
            item = self.files.topLevelItem(index)
            if self.picked(item):
                row = item.data(0, Qt.UserRole + 1) or {}; count += 1; known = known and bool(row.get('sized'))
                if row.get('what') == 'full': full += row.get('full') or 0; files += row.get('files') or 0; nfull += 1
                else: models += row.get('models') or 0; mfiles += row.get('mfiles') or 0
        secs = files * SECONDS_PER_FILE + full / BYTES_PER_SECOND + mfiles * SECONDS_PER_FILE + models / BYTES_PER_SECOND
        sizes = (f' · {count - nfull} models only, {nfull} full · {nice(models + full)}, about {eta(files + mfiles, models + full)}' if known else ' · sizes still loading')
        long_ = known and count and secs > LONG_COPY_S and self.transport.currentIndex() == 0
        self.slow_note.setText('Over USB this takes about %s. Wi-Fi Share to PC may be faster for full projects.' % eta(files + mfiles, models + full) if long_ else '')
        self.selection.setText(f'{count} selected' + sizes if count else
                               self._list_line())
        singles = {n: v for n, v in self._side_picks.items() if v}
        if singles:
            k = sum(len(v) for v in singles.values())
            self.selection.setText((self.selection.text() + ' · ' if count else '') + f'{k} single side' + ('s' if k != 1 else '') + ' picked')
        self.copy_b.setText((f'Import {count} project' + ('s' if count != 1 else '') if count else
                             f'Import {self._side_pick_count()} side' + ('s' if self._side_pick_count() != 1 else '')) if count or singles else 'Import selected projects')
        current = self.files.currentItem()
        row = current.data(0, Qt.UserRole + 1) if current else None
        if row:
            self.detail.setText(f"{row['name']} · {row['sides']} side" + ('s' if row['sides'] != 1 else '') +
                                (f" · {row['files']} files" if row.get('files') is not None else "") +
                                ("" if row.get('mesh') is None else f" · {'Finished mesh included' if row['mesh'] else 'No finished mesh yet'}"))   # a received project has no scanner listing to say
        else: self.detail.setText('Full project import includes raw scan files and any finished results.')
        self._buttons()

    def _show_device(self):
        """Scanner storage from the mounted file system, and its serial from the USB ids (nothing sent to the device)."""
        serial = ''
        try:
            for d in os.scandir('/sys/bus/usb/devices'):
                try:
                    if open(os.path.join(d.path, 'idVendor')).read().strip() == '2207': serial = open(os.path.join(d.path, 'serial')).read().strip(); break
                except OSError: continue
        except OSError: pass
        try:
            st = os.statvfs(self.root); total = st.f_blocks * st.f_frsize; free = st.f_bavail * st.f_frsize
        except (OSError, TypeError): total = free = 0
        self._serial = serial; self._show_serial()
        if total:
            self.dev_info.setText('%s used · %s free of %s' % (nice(total - free), nice(free), nice(total)))
            self.dev_bar.setRange(0, 1000); self.dev_bar.setValue(int(1000 * (total - free) / total))
        else: self.dev_info.setText('Storage not reported')
        self.dev_card.show()

    def _relabel(self, item):
        """The project cell: open/closed arrow, the human name (with the scanner's name after it) and a warning mark."""
        row = item.data(0, Qt.UserRole + 1) or {}; name = item.data(0, Qt.UserRole)
        human = self.names.get(name)
        text = (f'{human}   ({name})' if human else name) + ('  \u26a0' if row.get('bad') else '')
        item.setText(0, text)
        bad = row.get('bad')     # the mark explains itself where it is shown: its reason was only on the Models copy cell (user 2026-12-10)
        why = ('\u26a0 %d file%s in this project report%s a broken size on the scanner and will be skipped when importing. The rest imports as usual.\n' % (bad, '' if bad == 1 else 's', 's' if bad == 1 else '')) if bad else ''
        item.setToolTip(0, why + (f'{human}\nScanner name: {name}\n' if human else '') + 'Double-click to give it a name')

    def _rename(self, item, col):
        if col != 0 or item.parent() is not None: return
        name = item.data(0, Qt.UserRole)
        text, ok = QInputDialog.getText(self, 'Name this project', f'A name for {name} (kept on this PC; the scanner name stays):', text=self.names.get(name, ''))
        if not ok: return
        text = text.strip()[:100]
        if text: self.names[name] = text
        else: self.names.pop(name, None)
        save_names(self.names); self._relabel(item)
        if text:                                   # already received: its library copy takes the name too, not only the next import
            from app2.transfer.projects import library_folder
            path = library_folder(self.library, name)
            if path.is_dir() and not path.is_symlink():
                try: rename_project(str(path), text); self.imported.emit(str(path))
                except (OSError, ValueError): pass

    def _pick_side(self, name, side, on):
        got = self._side_picks.setdefault(name, set())
        (got.add if on else got.discard)(side)
        if not got: self._side_picks.pop(name, None)
        self.update_selection()

    def _side_pick_count(self): return sum(len(v) for v in self._side_picks.values())

    @staticmethod
    def picked(item):
        """What this row imports: 'full', 'models' or None (the ticks sit on the Models and Full cells)."""
        if item.checkState(5) == Qt.Checked: return 'full'
        if item.checkState(3) == Qt.Checked: return 'models'
        return None

    def _ticked(self, item, col):
        """Models and Full are either/or on a row: Full already holds the models."""
        if col not in (3, 5) or item.parent() is not None or self._ticking: return
        self._ticking = True
        try:
            if item.checkState(col) == Qt.Checked: item.setCheckState(5 if col == 3 else 3, Qt.Unchecked)
            row = dict(item.data(0, Qt.UserRole + 1) or {}); row['what'] = self.picked(item) or 'models'; item.setData(0, Qt.UserRole + 1, row)
        finally: self._ticking = False
        self.update_selection()

    def _set_copy(self, item, what):
        row = dict(item.data(0, Qt.UserRole + 1) or {}); row['what'] = what
        item.setData(0, Qt.UserRole + 1, row); self.update_selection()

    def _show_serial(self):
        s = self._serial
        if s and not self.eye_b.isChecked(): s = '\u2022' * len(s)     # fully hidden by default: nothing to match in a screenshot
        self.dev_serial.setText(('serial ' + s) if s else ''); self.eye_b.setVisible(bool(self._serial))
        self.copy_serial_b.setVisible(bool(self._serial))

    def _copy_serial(self):
        from PySide6.QtWidgets import QApplication
        if not self._serial: return
        QApplication.clipboard().setText(self._serial); self.copy_serial_b.setText('Copied'); QTimer.singleShot(1500, lambda: self.copy_serial_b.setText('Copy'))

    DOTS = ('\u2022', '\u2022 \u2022', '\u2022 \u2022 \u2022')

    def _tick_dots(self):
        """Rows whose size is not read yet show moving dots, so a long read looks alive (user 2026-12-10: "need like 3 dots
        loading or something ... it could be reading for ages")."""
        if not self.isVisible() or self.mode == 'wifi': return
        self._dot = (getattr(self, '_dot', 0) + 1) % 3; text = self.DOTS[self._dot]; held = self.files.blockSignals(True)
        try:
            for i in range(self.files.topLevelItemCount()):
                item = self.files.topLevelItem(i); row = item.data(0, Qt.UserRole + 1) or {}
                if row.get('sized') or 'models' in row or 'path' in row: continue       # read, or counting with real numbers so far
                item.setText(3, text); item.setText(5, text)
        finally: self.files.blockSignals(held)

    def _toggle_copy(self, item, col):
        """A click anywhere on a project row ticks it for import (Models), or clears it; the Models and Full cells keep their own ticks."""
        if col == 2 and item.parent() is None:     # the Sides number opens and closes the sides: the little arrow alone was hard to hit (user 2026-12-10)
            item.setExpanded(not item.isExpanded()); return
        if col in (3, 5) or item.parent() is not None or self.mode == 'wifi': return      # Wi-Fi rows have no ticks
        if self.picked(item): item.setCheckState(3, Qt.Unchecked); item.setCheckState(5, Qt.Unchecked)
        else: item.setCheckState(3, Qt.Checked)

    def _expanded(self, item):
        """The arrow opened a project: read its side pictures (the placeholder child keeps the arrow showing until then)."""
        if item.parent() is None and not getattr(self, '_opening', False): self._preview_for = None; self._load_previews(item)

    def _collapsed(self, item):
        if item.parent() is None and self._preview_for == item.data(0, Qt.UserRole): self._preview_for = None

    def _load_previews(self, item=None, quiet=False):
        from app2.transfer.projects import side_is_empty
        item = item or self.files.currentItem(); name = item.data(0, Qt.UserRole) if item else None
        if name == self._preview_for: return
        self._preview_for = name
        if not quiet: self._show_previews(name, None)     # a refresh while Wi-Fi files arrive keeps the pictures up (user 2026-12-15: "keeps flashing")
        if not name:return
        row=item.data(0,Qt.UserRole+1) or {}
        project_path=Path(row['path']) if row.get('path') else None
        if project_path is None:
            if not self.root:return
            base=Path(self.root)/'Projects' if (Path(self.root)/'Projects').is_dir() else Path(self.root)
            project_path=base/name
        # pictures and facts read from the scanner once are kept on this PC: opening the same project again is instant
        # (user 2026-12-10: "if seen before y not cache the images"). A project that changed on the scanner is read again.
        keep = None
        if not row.get('path'):
            keep = Path(os.environ.get('XDG_CACHE_HOME') or Path.home()/'.cache')/'pointyoink'/'import-previews'/name
        fresh = row.get('state') == 'changed'
        def read():
            got = []; skipped = 0
            try:
                for side in sorted(p for p in (project_path/'data').iterdir() if '.' not in p.name):   # no is_dir() per entry: each one is a round trip to the scanner
                    if self._preview_for != name: return                         # the row was closed or another opened: stop reading this one
                    png = keep/(side.name+'.png') if keep else None; txt = keep/(side.name+'.2.html') if keep else None
                    if keep and not fresh and txt.is_file():
                        try: got.append((side.name, png.read_bytes() if png.is_file() else b'', txt.read_text())); continue
                        except OSError: pass
                    if keep and not fresh and (keep/(side.name+'.empty')).is_file(): skipped += 1; continue
                    try: data=(side/'preview.png').read_bytes()
                    except OSError: data=b''
                    if not data and side_is_empty(side):       # a scan start that saved nothing: not shown, counted
                        skipped += 1
                        if keep:
                            try: keep.mkdir(parents=True, exist_ok=True); (keep/(side.name+'.empty')).touch()
                            except OSError: pass
                        continue
                    details=scan_details(side); got.append((side.name,data,details))
                    if keep:
                        try:
                            keep.mkdir(parents=True, exist_ok=True); txt.write_text(details)
                            if data: png.write_bytes(data)
                        except OSError: pass
            except OSError: pass
            if skipped: got.append(('', b'', None, skipped))
            self._previewed.emit(name, got)
        threading.Thread(target=read, name='import-previews', daemon=True).start()

    def _open_preview_row(self, name):
        for i in range(self.files.topLevelItemCount()):
            it = self.files.topLevelItem(i)
            if it.data(0, Qt.UserRole) == name and it.childCount(): return True
        return False

    def _show_previews(self, name, shots):
        """The picked project's side pictures in a row that opens right under it (one open at a time)."""
        if name != self._preview_for: return                     # the pick moved on while this was read
        empty = sum(x[3] for x in shots if len(x) > 3) if shots else 0       # empty scan starts, counted by the reader
        if shots: shots = [x for x in shots if len(x) < 4]
        seen = (name, tuple((x[0], len(x[1]), x[2] if len(x) > 2 else '') for x in shots) if shots is not None else None, empty)
        if shots is not None and seen == getattr(self, '_shown_previews', None) and self._open_preview_row(name): return   # nothing new: no rebuild
        self._shown_previews = seen if shots is not None else None
        for i in range(self.files.topLevelItemCount()):          # close any open preview row
            it = self.files.topLevelItem(i)
            while it.childCount(): it.removeChild(it.child(0))
            self._relabel(it)
        item = next((self.files.topLevelItem(i) for i in range(self.files.topLevelItemCount())
                     if self.files.topLevelItem(i).data(0, Qt.UserRole) == name), None)
        if item is None: return
        box=QWidget();h=QVBoxLayout(box);h.setContentsMargins(0,6,6,8);h.setSpacing(8)   # in line with the project's name above
        # its own plain ground: the list's hover color showed through as a brown band over the whole opened project
        # (user 2026-12-10: "weird highlight")
        box.setObjectName('ImportSides');box.setAttribute(Qt.WA_StyledBackground,True);box.setStyleSheet('#ImportSides {background:#14191f;}')
        if shots is None or not shots:
            lab = QLabel('Reading this project\'s pictures from the scanner...' if shots is None else
                         'Every side here is an empty scan start (no frames). Nothing to import.' if empty else
                         'No preview pictures on the scanner for this project.')
            lab.setObjectName('ImportHint'); h.addWidget(lab)
        else:
            # the picture on top, as big as its column, and the lines under it (user 2026-12-10: "would be nice if the text
            # was under the previews instead of next to it so the image could be bigger")
            lines=self.fontMetrics().lineSpacing()*5+6+30                          # four lines, one to spare if a long one wraps, and the tick box
            # few sides share the whole width with bigger pictures, as tall as the list allows (user 2026-12-14: "too much space")
            room=self.files.viewport().width()-40;wide=max(1,min(len(shots),room//CARD_W));gap=16
            tall_room=self.files.viewport().height()-self.files.visualItemRect(self.files.topLevelItem(0)).height()-lines-40
            pic=max(CARD_W-gap,min(480,room//wide-gap,tall_room))
            grid=QGridLayout();grid.setContentsMargins(0,0,0,0);grid.setHorizontalSpacing(gap);grid.setVerticalSpacing(12)
            for k,shot in enumerate(shots):
                side,data=shot[:2];details=shot[2] if len(shot)>2 else side
                row=QWidget();row.setFixedSize(pic,pic+6+lines);layout=QVBoxLayout(row);layout.setContentsMargins(0,0,0,0);layout.setSpacing(6)
                if data: layout.addWidget(Thumb(cropped(data),'Scan '+side,size=pic))
                else:
                    image=QLabel('No picture');image.setFixedSize(pic,pic);image.setAlignment(Qt.AlignCenter)
                    image.setStyleSheet('background:#0b0d10; border-radius:6px; color:%s;' % T['ink3']);layout.addWidget(image)
                if self.transport.currentIndex()==0:      # over Wi-Fi the project is already here: nothing to tick
                    pick=QCheckBox('Import this side');pick.setChecked(side in self._side_picks.get(name,()))
                    pick.setToolTip('Import only the ticked sides of this project, with their scan frames. If the project is already on this PC, they are added to it.')
                    pick.toggled.connect(lambda on,n=name,sd=side:self._pick_side(n,sd,on));layout.addWidget(pick)
                label=QLabel(details);label.setTextFormat(Qt.RichText);label.setWordWrap(True);label.setAlignment(Qt.AlignTop|Qt.AlignLeft);layout.addWidget(label,1);grid.addWidget(row,k//wide,k%wide)
            grid.setColumnStretch(wide,1);h.addLayout(grid)
            if empty:
                note=QLabel('%d empty side%s (scan starts with no frames) not shown. They are left out of the import.' % (empty,'s' if empty!=1 else ''))
                note.setObjectName('ImportHint');h.addWidget(note)
        h.addStretch(1)
        child = QTreeWidgetItem(item); child.setFirstColumnSpanned(True); child.setFlags(Qt.ItemIsEnabled)
        tall = (pic+6+lines+12)*(-(-len(shots)//wide))+16+(self.fontMetrics().lineSpacing()+8 if empty else 0) if shots else 34                     # the row's real height (a widget's size hint is 0 before it is shown)
        child.setSizeHint(0, QSize(0, tall)); box.setFixedHeight(tall); self.files.setItemWidget(child, 0, box)
        self._opening = True; item.setExpanded(True); self._opening = False; self._relabel(item)
        self.files.scrollToItem(item)  # keep the project's count and sizes visible above its previews

    def copy(self):
        if self.tabs.currentIndex():
            paths = self.caps_picked()
            if not paths: self.status.setText('Select at least one.'); return
            self._thumbs += 1                                  # stop the picture reader: the scanner takes one reader at a time
            self._cap_paths = paths; self._cap_dest = capture_dir(self._kind()); self.run('capcopy', ['--root', self.root, '--dest', self._cap_dest, '--flat', '--paths-json', json.dumps(paths)]); return
        names = [self.files.topLevelItem(i).data(0, Qt.UserRole)
                 for i in range(self.files.topLevelItemCount()) if self.picked(self.files.topLevelItem(i))]
        # a ticked project imports whole; a project with only single sides ticked imports just those, with their frames
        singles = {n: sorted(v) for n, v in self._side_picks.items() if v and n not in names}
        names += sorted(singles)
        if not names: self.status.setText('Select at least one project.'); return
        from app2.transfer.projects import library_folder
        full = {self.files.topLevelItem(i).data(0, Qt.UserRole) for i in range(self.files.topLevelItemCount())
                if self.picked(self.files.topLevelItem(i)) == 'full'}
        # Full on a project this PC only has as finished models adds the frames to that copy: nothing to ask
        existing = [n for n in names if n not in singles and os.path.lexists(library_folder(self.library, n))
                    and not (n in full and is_models_only(library_folder(self.library, n)))]
        policy = 'skip'
        if existing:
            policy = self.ask_existing(existing)
            if policy is None: return
        what = {}
        for i in range(self.files.topLevelItemCount()):
            it = self.files.topLevelItem(i)
            if self.picked(it): what[it.data(0, Qt.UserRole)] = self.picked(it)
        for n in singles: what[n] = 'full'
        self.run('import', ['--root', self.root, '--dest', self.library, '--names-json', json.dumps(names), '--existing', policy,
                            '--what-json', json.dumps(what), '--sides-json', json.dumps(singles)])

    def ask_existing(self, existing):
        """Some picked projects are already on this PC: skip them (default), import another copy, or stop."""
        n = len(existing)
        box = QMessageBox(self); box.setWindowTitle('Already on this PC'); box.setIcon(QMessageBox.Information)
        box.setText((f'{existing[0]} is' if n == 1 else f'{n} of the selected projects are') + ' already on this PC.')
        box.setInformativeText('Skip keeps the copy you have. Import again adds a second copy with a number after its name.')
        skip = box.addButton('Skip', QMessageBox.AcceptRole); again = box.addButton('Import again', QMessageBox.DestructiveRole)
        box.addButton('Cancel', QMessageBox.RejectRole); box.setDefaultButton(skip); box.exec()
        return 'skip' if box.clickedButton() is skip else 'copy' if box.clickedButton() is again else None

    def get_camera_files(self, only=None):
        if self._calib_busy or not self.root: return
        self._calib_only = only
        from app2.scan import settings
        self._calib_busy = True; self._buttons(); self.status.setText('Looking for the calibration files on the scanner...'); self.calib_b.setText('Looking for calibration files...')
        root = os.path.join(self.root, 'Projects'); folder = settings.path().parent
        def work():
            from app2.scan.calibration import store_from_scanner
            try: got = store_from_scanner(root, folder, only=only)
            except Exception: got = {'near': None, 'far': None}
            self._calibDone.emit(got)
        threading.Thread(target=work, daemon=True).start()

    def _camera_files_done(self, got):
        from app2.scan import settings
        self._calib_busy = False; self._buttons()
        self.calib_b.setText('Get calibration files')
        keep = {k + '_param': v for k, v in got.items() if v}
        if keep:
            was = settings.SECTION; settings.SECTION = 'scan'          # these are the MIRACO's, whichever scanner was used last
            try: settings.save(**keep)
            finally: settings.SECTION = was
        names = {'near': 'Up close (Near)', 'far': 'Distance scan (Far)'}; how = 'On the scanner, scan anything in %s mode (about 50 frames) and save it as a new project, then press Get calibration files again.'
        if getattr(self, '_calib_only', None):
            text = ('Calibration files saved for %s, from %s.' % (' and '.join(names[k] for k in ('near', 'far') if got[k]), self._calib_only) if keep
                    else 'No calibration files the app can use in %s. Pick a scan made on the scanner itself.' % self._calib_only)
        elif all(got.values()): text = 'Calibration files saved for both cameras. The app is set up to scan in Up close and Distance scan.'
        elif keep:
            have, miss = [(k, o) for k, o in (('near', 'far'), ('far', 'near')) if got[k]][0]
            text = 'Calibration files saved for %s. None found for %s. ' % (names[have], names[miss]) + how % ('Far' if miss == 'far' else 'Near')
        else: text = 'No calibration files found on the scanner. ' + how % 'Near' + ' Do the same in Far mode.'
        self.status.setText(text); self.camera_files = got
        if self.isVisible():        # said in a small window too: one line at the bottom was easy to miss (user 2026-12-10: "has no real feedback")
            box = QMessageBox(QMessageBox.Information if keep else QMessageBox.Warning, 'Calibration files', text, QMessageBox.Ok, self)
            box.setAttribute(Qt.WA_DeleteOnClose); box.open()

    def start_sizes(self):
        """Read every project's models-only and full size in a second worker, filling the Size column as it goes. The
        list stays usable; any other job stops it first (the scanner takes one reader at a time)."""
        self.stop_sizes()
        if not self.root: return
        p = QProcess(self); self.sizer = p; self._size_buf = ''
        p.setWorkingDirectory(REPO); p.setProgram(sys.executable)
        p.setArguments(['-m', 'app2.transfer.projects', 'sizes', '--root', self.root])
        def read():
            if self.sizer is not p: return
            self._size_buf += bytes(p.readAllStandardOutput()).decode('utf8', 'replace')
            while '\n' in self._size_buf:
                line, self._size_buf = self._size_buf.split('\n', 1)
                try: event = json.loads(line)
                except ValueError: continue
                if event.get('event') == 'size': self.worker_event(event)
        p.readyReadStandardOutput.connect(read)
        p.finished.connect(lambda *_: (read(), setattr(self, 'sizer', None) if self.sizer is p else None, p.deleteLater()))
        p.start()

    def stop_sizes(self):
        p = getattr(self, 'sizer', None); self.sizer = None
        if not p: return
        p.terminate()
        def kill():
            try:
                if p.state() != QProcess.NotRunning: p.kill()
            except RuntimeError: pass                  # already finished and deleted
        QTimer.singleShot(1500, kill)

    def run(self, mode, args):
        self._t0 = time.monotonic()
        if mode == 'import': self._import_names = json.loads(args[args.index('--names-json') + 1])
        self.stop_sizes(); self.mode = mode; self.buffer = ''; self.failed = False; self.skipped = []; self._prepare_notes = []; self._prepared_sides = 0; self._empty_sides = 0; self._all_empty = []
        process = QProcess(self); self.proc = process
        process.setWorkingDirectory(REPO); process.setProgram(sys.executable)
        process.setArguments(['-m', 'app2.transfer.captures', 'copy'] + args if mode == 'capcopy' else ['-m', 'app2.transfer.projects', mode] + args)
        process.readyReadStandardOutput.connect(self.read)
        process.finished.connect(self.finished); process.errorOccurred.connect(self.process_error)
        self.status.setText({'mount':'Connecting to USB File Transfer...', 'list':'Reading scanner projects...',
                             'import':'Copying complete projects...', 'wifi':'Waiting for scanner Wi-Fi transfer...',
                             'unmount':'Releasing USB...' if getattr(self, '_stay', False) else 'Leaving Import: letting go of the scanner...', 'capcopy':'Copying from the scanner...'}[mode])
        self.progress.setRange(0,100 if mode=='wifi' else 0);self.progress.setValue(0)
        self.progress.setVisible(mode in ('import','capcopy'));self.progress.setTextVisible(False);self._buttons()   # only a copy shows the bar: reading the list is not an import
        self.timer.start(60000 if mode != 'wifi' else 1800000); process.start()

    def read(self):
        if not self.proc: return
        self.timer.start(60000 if self.mode != 'wifi' else 1800000)
        self.buffer += bytes(self.proc.readAllStandardOutput()).decode('utf8', 'replace')
        while '\n' in self.buffer:
            line, self.buffer = self.buffer.split('\n', 1)
            try: self.worker_event(json.loads(line))
            except (ValueError, TypeError): continue

    def _list_file(self): return Path(os.environ.get('XDG_CACHE_HOME') or Path.home()/'.cache')/'pointyoink'/'import-list.json'

    def _show_remembered(self):
        """The list as it was last time, shown at once while the scanner is read again; each row is marked until the
        scanner confirms it (user 2026-12-10: "can we cache this list too with an icon on it ... saying its old")."""
        try: rows = json.loads(self._list_file().read_text())
        except (OSError, ValueError): return
        for event in rows if isinstance(rows, list) else []:
            if isinstance(event, dict) and event.get('name'): self._add_project(event, old=True)

    OLD = '\u21bb From last time'

    def _add_project(self, event, old=False):
        name = event['name']; mine = None
        for i in range(self.files.topLevelItemCount()):
            if self.files.topLevelItem(i).data(0, Qt.UserRole) == name: mine = self.files.topLevelItem(i); break
        if mine is not None:                 # a remembered row the scanner just confirmed: it keeps its place, ticks and open sides
            row = dict(mine.data(0, Qt.UserRole + 1) or {}, **event); row.pop('old', None); mine.setData(0, Qt.UserRole + 1, row)
            mine.setText(2, str(event['sides'])); mine.setText(7, 'Yes' if event['mesh'] else 'No'); mine.setText(8, 'Yes' if event.get('exists') else 'Not yet')
            if mine.text(10) == self.OLD: mine.setText(10, ''); mine.setToolTip(10, '')
            self.update_selection(); return
        event = dict(event, what='models', scanned=scanned_at(name) or event.get('modified') or 0)
        if old: event['old'] = True
        item = ProjectItem([name, '', str(event['sides']), self.DOTS[0], '', self.DOTS[0], '', 'Yes' if event['mesh'] else 'No',
                            'Yes' if event.get('exists') else 'Not yet', scanned_text(name), self.OLD if old else ''])
        item.setData(0, Qt.UserRole, name); item.setData(0, Qt.UserRole + 1, event)
        if old: item.setToolTip(10, 'Shown from the last time this scanner was read. It is being checked against the scanner now.'); item.setForeground(10, QBrush(QColor(T['ink3'])))
        if event.get('scanned'): item.setToolTip(9, datetime.fromtimestamp(event['scanned']).strftime('%A, %B %d, %Y, %I:%M:%S %p'))
        if self.mode != 'wifi':
            item.setCheckState(3, Qt.Unchecked); item.setCheckState(5, Qt.Unchecked)     # USB Models or Full choice
            item.setToolTip(3, 'Tick to import the finished models and previews (fast)'); item.setToolTip(5, 'Tick to import the full project with every raw frame (slow over USB)')
        else:
            for column in (1,4,6): self.files.setColumnHidden(column,True)
        item.setChildIndicatorPolicy(QTreeWidgetItem.ShowIndicator)                 # the arrow opens its side pictures
        item.setToolTip(2, 'Click to show or hide the sides of this project')
        self.files.addTopLevelItem(item); self._relabel(item); self.update_selection()

    def _settle_list(self, ok):
        """The scanner's list is in: rows it no longer has go away, and the list is remembered for next time."""
        keep = []
        for i in reversed(range(self.files.topLevelItemCount())):
            item = self.files.topLevelItem(i); row = item.data(0, Qt.UserRole + 1) or {}
            if row.get('old'): self.files.takeTopLevelItem(i)
            else: keep.append({k: row[k] for k in ('name', 'sides', 'mesh', 'meshes', 'modified') if k in row})
        if not ok: return
        try: f = self._list_file(); f.parent.mkdir(parents=True, exist_ok=True); f.write_text(json.dumps(keep))
        except OSError: pass

    def worker_event(self, event):
        kind = event.get('event')
        if kind == 'mounted': self.root = event['root']; self.receipt = event; self._show_device(); self._side()
        elif kind == 'project':
            self._add_project(event)
        elif kind == 'size':
            for i in range(self.files.topLevelItemCount()):
                item = self.files.topLevelItem(i); row = item.data(0, Qt.UserRole + 1) or {}
                if row.get('name') != event['name']: continue
                row.update(models=event['models'], full=event['full'], files=event['files'], mfiles=event.get('mfiles'), sized=event['done'])
                item.setData(0, Qt.UserRole + 1, row)
                item.setText(3, nice(event['models'])); item.setText(4, eta(event.get('mfiles') or 0, event['models']))
                item.setText(5, nice(event['full'])); item.setText(6, eta(event['files'], event['full']))
                if event.get('bad'):
                    row['bad'] = event['bad']; item.setData(0, Qt.UserRole + 1, row); self._relabel(item)
                    item.setToolTip(4, '%d file%s in this project report a broken size on the scanner. They are skipped when importing.' % (event['bad'], 's' if event['bad'] != 1 else ''))
                for c in (3, 4, 5, 6): item.setForeground(c, QBrush(QColor(T['ink'] if event['done'] else T['ink3'])))   # dim while still counting
                if event.get('state'):
                    row['state'] = event['state']; item.setData(0, Qt.UserRole + 1, row)
                    item.setText(10, {'seen': 'Seen before', 'changed': 'Changed', 'new': 'New'}[event['state']] if event['done'] else 'Counting...')
                    if event.get('first_seen'): item.setToolTip(10, ('Changed on the scanner since this PC last read it. ' if event['state'] == 'changed' else '') + 'First seen here ' + datetime.fromtimestamp(event['first_seen']).strftime('%b %d, %Y, %I:%M %p'))
                for c in (3, 4, 5, 6): item.setToolTip(c, f"Finished models {nice(event['models'])}; full project {nice(event['full'])} in {event['files']} files, about {eta(event['files'])} to copy over USB" + ('' if event['done'] else ' (still counting)'))
            # the rows said "reading" with nothing moving (user 2026-12-10: "reading needs like a loading thing cause it dont show much")
            if not self.progress.isVisible():
                n = self.files.topLevelItemCount(); got = sum(1 for i in range(n) if (self.files.topLevelItem(i).data(0, Qt.UserRole + 1) or {}).get('sized'))
                self.status.setText('Reading project sizes: %d of %d done. You can already tick the ones that show a size.' % (got, n) if got < n
                                    else '%d projects found, all sizes read. Select those to import.' % n)
            self.update_selection()
        elif kind == 'listening':
            self.code.setText(self._code_html(event['code'], event['ip']))
            self.way_b[1].set_state('#6ccf8e', 'Waiting for the scanner'); link_status.set_wifi('waiting', event['code']); self.code_box.show(); self._stage = event.get('stage')      # the code arrives after the buttons were set
            self._received_view(True)
            if not self.just_imported: self.status.setText('Waiting for the scanner')
            self.progress.hide()
        elif kind=='searching':
            from app2.scan.scanner_ip import remember; remember(event.get('ip'))      # the scanner's address, for its motion stream
        elif kind=='connected':
            self._wifi_t0 = getattr(self, '_wifi_t0', None) or time.monotonic(); self._wifi_receiving(); self.progress.hide()
        elif kind=='received_file':
            self.root=event.get('stage') or self.root
            name=event.get('name');scan=event.get('scan');self._current_file=event.get('relpath','')
            item=next((self.files.topLevelItem(i) for i in range(self.files.topLevelItemCount())
                       if self.files.topLevelItem(i).data(0,Qt.UserRole)==name),None)
            if name and item is None:
                self.files.clear()         # a new project is coming: it takes the place of the last one
                self.worker_event(dict(event='project',name=name,sides=0,mesh=False))
                item=self.files.topLevelItem(self.files.topLevelItemCount()-1)
            if item is not None:
                from app2.transfer.incoming import project_path, side_names
                row=item.data(0,Qt.UserRole+1) or {}
                incoming = project_path(event.get('stage') or self.root, name)
                row['path'] = str(incoming)
                scans=set(row.get('received_scans',[])); scans.update(side_names(incoming))
                if scan: scans.add(scan)
                row['received_scans']=sorted(scans); item.setText(2,str(len(scans))); row['sides']=len(scans); row['mesh']=None   # nothing known about a mesh until it is here
                sizes = dict(row.get('received_sizes', {})); rel = event.get('relpath', '')
                if rel:
                    count = event.get('file_bytes')
                    if count is None:
                        try: count = (Path(event.get('stage') or self.root) / rel).stat().st_size
                        except OSError: count = 0
                    sizes[rel] = int(count)
                row['received_sizes'] = sizes
                row['full'] = sum(sizes.values()); row['models'] = sum(n for path,n in sizes.items() if 'cache' not in Path(path).parts)
                row['sized'] = False; item.setData(0,Qt.UserRole+1,row)
                item.setText(3, nice(row['models'])); item.setText(5, nice(row['full'])); item.setText(10, 'Receiving...')
                item.setText(4, ''); item.setText(6, '')
                self._wifi_t0 = getattr(self, '_wifi_t0', None) or time.monotonic(); self._wifi_receiving(item.text(0) or name, row['full'])
                for column in (3,5,10):
                    item.setToolTip(column, 'Files received so far. The project is incomplete until the transfer ends.')
                    self.files.setColumnWidth(column, max(self.files.columnWidth(column), self.files.sizeHintForColumn(column)))
                now=time.monotonic(); new_side=len(scans)>len(getattr(self,'_received_sides_seen',{}).get(name,()))
                self._received_sides_seen={name:set(scans)}
                if not row.get('opened'):          # the scanner sends one project: open it so its sides fill the list (user 2026-12-14)
                    row['opened']=True;item.setData(0,Qt.UserRole+1,row);self.files.setCurrentItem(item)
                    self._received_preview_at=now;self._preview_for=None;self._load_previews(item)
                elif item.isExpanded() and (new_side or Path(rel).name in ('preview.png','property.rvproj')) and now-getattr(self,'_received_preview_at',0)>=1:
                    self._received_preview_at=now;self._preview_for=None;self._load_previews(item,quiet=True)   # only when a side or its picture came in
            self.progress.show()
            self.status.setText('Receiving '+self._current_file)
        elif kind == 'progress':
            self.progress.show()
            if event.get('relpath'): self._current_file=event['relpath']
            total = event.get('total') or 0; done = event.get('bytes') or 0
            if total: self.progress.setRange(0,100); self.progress.setTextVisible(True); self.progress.setValue(min(99,int(done*100/total)))
            rate = event.get('rate') or 0; names = getattr(self, '_import_names', []); link_status.set_rate(rate)
            if self.mode == 'wifi': link_status.set_wifi('receiving', link_status.state.get('code')); self._wifi_receiving(rate=rate)
            if self.mode == 'capcopy':
                paths = getattr(self, '_cap_paths', []); k = paths.index(event['relpath']) + 1 if event.get('relpath') in paths else 0
                self.progress.setRange(0, 100); self.progress.setValue(int(100 * (k - 1) / max(1, len(paths))))
                self.status.setText('Copying %d of %d · %s elapsed' % (k, len(paths), clock(time.monotonic() - self._t0))); return
            which = (' %d of %d' % (names.index(event['name']) + 1, len(names))) if event.get('name') in names else ''
            eta_total=event.get('transfer_total') if self.mode=='wifi' else total
            left=(' · about %s left' % clock((eta_total-done)/rate)) if eta_total and rate else ' · time left unknown'
            self.progress.setFormat('Known files: %p%' if self.mode=='wifi' else '%p%')
            self.status.setText(f"{'Copying' + which if self.mode == 'import' else 'Receiving'} · {clock(time.monotonic() - self._t0)} elapsed{left} · "
                                f"{done/1048576:.1f} of {total/1048576:.1f} MB · {rate/1048576:.1f} MB/s" if total else
                                f"{done/1048576:.1f} MB received · {rate/1048576:.1f} MB/s · time left unknown")
            current=event.get('relpath') or getattr(self,'_current_file','')
            if current: self.status.setText(current+' · '+self.status.text())
        elif kind == 'done' and self.mode == 'wifi':        # one transfer ended; the receiver listens again for the next
            self.incomplete = bool(event.get('incomplete')); self.progress.hide(); self.progress.setValue(0)
            if self.incomplete:
                self.root = event.get('stage'); self.status.setText('Transfer has incomplete files. Send the projects again from the scanner.')
            elif event.get('stage'): self._place_received(event['stage'])
        elif kind == 'badfiles':
            self.status.setText('%s: skipped %d file%s the scanner reports with a broken size.' % (event['name'], event['count'], 's' if event['count'] != 1 else ''))
        elif kind == 'saved' and self.mode == 'capcopy': pass
        elif kind == 'saved':
            if self.names.get(event['name']):
                try: rename_project(event['path'], self.names[event['name']])
                except (OSError, ValueError): pass
            prepared = event.get('prepared') or {}
            if prepared.get('issues'):
                self._prepare_notes.append(event['name'] + ': ' + issue_summary(prepared))
            elif prepared.get('status') == 'prepared':
                self._prepared_sides += len(prepared['sides'])
            self.imported.emit(event['path']); self.status.setText('Imported ' + event['name'] + ' into this PC library.')
            for i in range(self.files.topLevelItemCount()):
                if self.files.topLevelItem(i).data(0, Qt.UserRole) == event['name']: self.files.topLevelItem(i).setText(8, 'Yes')
        elif kind == 'empty': self._empty_sides += event['count']
        elif kind == 'allempty':
            self._all_empty.append(event['name']); self.status.setText('Skipped ' + event['name'] + ': every side in it is empty.')
        elif kind == 'exists':
            self.skipped.append(event['name']); self.status.setText('Skipped ' + event['name'] + ': it is already on this PC.')
        elif kind == 'badcode': self.status.setText('Incorrect code entered on scanner. Restart receiver if locked.' if event.get('locked') else 'Incorrect scanner code; try the code above.')
        elif kind == 'error': self.failed = True; self.status.setText(event.get('message', 'Transfer failed.'))

    def finished(self, code, _status):
        process = self.proc
        if not process: return
        self.read(); mode = self.mode; error = bytes(process.readAllStandardError()).decode('utf8','replace')
        self.timer.stop(); self.proc = None; process.deleteLater()
        if mode == 'list': self._settle_list(not code and not self.failed)
        if self.dismiss_when_done and mode != 'unmount':          # the app is closing: release USB and leave
            self.dismiss_when_done = False; QTimer.singleShot(0, self.dismiss); return
        if mode == 'wifi':                                       # the receiver ended: nothing left on screen from it
            link_status.set_wifi(None); self.code.setText(''); self.code_box.hide(); self.progress.setRange(0, 100); self.progress.setValue(0); self.progress.setTextVisible(False)
            self.way_b[1].set_state(T['ink3'], 'Receiver off')
            st = getattr(self, '_stage', None)
            if st and os.path.isdir(st) and not os.listdir(st) and '.wifi-incoming' in Path(st).parts: os.rmdir(st)   # nothing came: no empty folder left
            if code or self.failed:
                self.status.setText('Wi-Fi receiver stopped.' + (' What arrived is in Your projects.' if self.just_imported else '')); self.failed = True
        if getattr(self, '_restart_wifi', False) and mode == 'wifi':
            self._restart_wifi = False; self.code.setText(''); self.failed = False; self.run('wifi', ['--dest', self.library]); return
        self.progress.setRange(0,100); self.progress.hide(); self._buttons()
        if code or self.failed:
            if not self.failed: self.status.setText('Transfer stopped. ' + (error.strip()[-300:] or 'Try connecting again.'))
            return
        if mode in ('import', 'wifi', 'capcopy'): self.progress.setTextVisible(True); self.progress.setValue(100)
        else: self.progress.setTextVisible(False); self.progress.setValue(0)
        if mode == 'mount': self.scan()
        elif mode == 'wifi':
            if self.incomplete: self._buttons()
            elif self.root: self._place_received(self.root)
            else: self.status.setText('No projects received. Start the receiver and try again.')
        elif mode == 'list':
            self.status.setText(f'{self.files.topLevelItemCount()} projects found. Sizes fill in as they are read. Select those to import.')
            if self.tabs.currentIndex(): self._list_caps()
            else: self.start_sizes()
        elif mode == 'capcopy':
            n = len(getattr(self, '_cap_paths', [])); self._fill_caps()
            self.status.setText('Copied %d to %s in %s. The scanner kept its originals.' % (n, self._cap_dest, clock(time.monotonic() - self._t0)))
        elif mode == 'import':
            self._side_picks = {}
            skipped = ('Skipped %d already on this PC. ' % len(self.skipped)) if self.skipped else ''
            self.just_imported = True; self.close_b.setText('Show in Your projects')
            self.status.setText(skipped + 'Import complete in %s. Open a project from Workspace. Scanner originals were kept.' % clock(time.monotonic() - self._t0))
            if self._prepared_sides: self.status.setText(self.status.text() + ' Prepared %d raw side%s for Build.' %
                                                         (self._prepared_sides, 's' if self._prepared_sides != 1 else ''))
            if self._prepare_notes: self.status.setText(self.status.text() + ' ' + ' '.join(self._prepare_notes))
            if self._empty_sides: self.status.setText(self.status.text() + ' Left out %d empty side%s (scan starts with no frames).' %
                                                      (self._empty_sides, 's' if self._empty_sides != 1 else ''))
            if self._all_empty: self.status.setText(self.status.text() + ' Not imported, every side empty: ' + ', '.join(self._all_empty) + '.')
        elif mode == 'unmount':
            if getattr(self, '_stay', False): self._stay = False; self._released()         # Disconnect USB: the page stays
            else: self.receipt = None; self.root = None; self._dismissed()

    def process_error(self, error):
        if error == QProcess.FailedToStart:
            self.timer.stop(); self.proc.deleteLater(); self.proc = None; self._buttons()
            self.status.setText('Could not start the transfer worker.')

    dismiss_when_done = False

    def cancel(self):
        if self.proc:
            self.failed = True; self.status.setText('Stopping...' if self.mode in ('mount', 'list') else 'Canceling transfer. Partial projects will not appear in Workspace.')
            process = self.proc; process.terminate()
            QTimer.singleShot(1500, lambda: process.kill() if self.proc is process else None)

    def timed_out(self):
        self.cancel(); self.status.setText('The scanner stopped responding. Check the connection and try again.')

    def dismiss(self):
        if self.proc and self.mode == 'wifi': self.dismiss_when_done = True; self.cancel(); return   # stop the receiver, then go
        if self.proc: return
        self._preview_for = None; self._thumbs += 1      # stop the picture readers first: the scanner is let go faster
        if self.receipt and self.receipt.get('owned'):
            self.run('unmount', ['--mountpoint', self.receipt['mountpoint'], '--token', self.receipt['token']])
        else: self._dismissed()

    def _dismissed(self):
        self.hide(); self.dismissed.emit()
