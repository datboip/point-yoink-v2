# SPDX-License-Identifier: AGPL-3.0-or-later
"""Read-only Build view for a project that has finished models and no prepared scan frames ("model only").

The page says what is known and no more (2026-12-02, "this from the scanner?"): a model-only project may come from the
scanner's own Import (the import leaves a mark, and only then the page says so) or from anywhere else in project form."""
import os
import re
import shutil
from concurrent.futures import ThreadPoolExecutor

import numpy as np
from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QFont, QPixmap
from PySide6.QtWidgets import QFileDialog, QFrame, QHBoxLayout, QLabel, QPushButton, QScrollArea, QVBoxLayout, QWidget

from app2 import library_dir
from app2.builder import export_model
from app2.qt.build_view import BuildViewPanel
from app2.qt.stage_bridge import StageBridge
from app2.qt.theme import ui_font

MODELS_ONLY_MARK = ".pointyoink-models-only"     # left by Import when it copied finished models without the frames


def from_scanner(project):
    """True only when the import recorded it: the mark Import leaves on a models-only copy. A folder name is not proof."""
    from scanner.adopt_device_scan import is_models_only
    return bool(project) and is_models_only(project)                 # a mark is stale once the frames have arrived


def side_label(index, name):
    """The scanner names a side with a bare number (11142026060737): show "Side 1" for those, a real name as it is."""
    return name if not re.fullmatch(r"[\d_\-]+", name or "") else "Side %d" % (index + 1)


def about_text(project, n_sides, unprepared=False):
    """(what this project is, why Edit and rebuild are off): only what is known."""
    many = n_sides > 1
    if unprepared:
        return (("These finished models" if many else "This finished model") + " came with the project. Its scan frames are not prepared yet.",
                "Edit and rebuild are off until the frames are prepared: choose Prepare on its project card.")
    what = "Model only: this project has %s and no scan frames, so it cannot be rebuilt." % ("finished models" if many else "a finished model")
    if from_scanner(project): what += " It was imported from the scanner without its frames."
    return what, "Edit and rebuild are off because there are no scan frames to work from."


def size_text(points):
    """"120 x 80 x 40 mm" from an (n, 3) array, or ""."""
    try:
        if points is None or not len(points): return ""
        d = np.asarray(points).max(0) - np.asarray(points).min(0)
        return "%s x %s x %s mm" % tuple(("%.0f" if v >= 10 else "%.1f") % v for v in d[:3])
    except (ValueError, TypeError): return ""


def render_model_picture(path, facts=None):
    """A bounded, unsaved picture for the Build view when OpenGL is unavailable. facts: a dict that gets size= (the page's facts line)."""
    from app2.builder.view_data import estimate_bytes, load_file
    if estimate_bytes(path) > 256 * 1024 ** 2: return None
    data = load_file(path)
    if facts is not None: facts["size"] = size_text(data["P"] if data["kind"] == "points" else data["V"])
    if data["kind"] == "points":
        from stages.preview import render_points
        points = data["P"]
        if not len(points): return None
        step = max(1, len(points) // 200_000)
        return np.asarray(render_points(points[::step], data["N"][::step], views=1))
    vertices, faces = data["V"], data["F"]
    if not len(vertices) or not len(faces): return None
    vertices = vertices.astype(np.float64, copy=True)
    vertices -= (vertices.min(0) + vertices.max(0)) / 2
    vertices *= .85 / max(float(np.abs(vertices).max()), 1e-9)
    faces = faces[::max(1, (len(faces) + 39_999) // 40_000)]
    import shade
    return np.asarray(shade.render(vertices, faces, size=(900, 600), grid=False, gizmo=False))


class ImportedModelsPage(QWidget):
    """The Build viewer with scanner side selection, without a stage host or edit tools."""
    changed = Signal()
    message = Signal(str, str)
    _export_done = Signal(object)
    _picture_done = Signal(object)

    def __init__(self, gl=False, parent=None):
        super().__init__(parent)
        self.gl = gl; self.project = None; self.sides = []; self.selected = None; self.request_id = 0
        self.loader = None; self.bridge = StageBridge(self); self.bridge.stage_view.connect(self._view_ready)
        self.executor = ThreadPoolExecutor(max_workers=1, thread_name_prefix="imported-export")
        self.picture_executor = ThreadPoolExecutor(max_workers=1, thread_name_prefix="imported-picture")
        self.export_future = None; self.ask_save = self._ask_save
        self._export_done.connect(self._finish_export)
        self._picture_done.connect(self._finish_picture)
        row = QHBoxLayout(self); row.setContentsMargins(14, 12, 14, 12); row.setSpacing(14)
        # the Build look (2.0.8): name and facts at the left, the model big, Export at the right; no numbered steps for a page with one thing on it
        left = QFrame(); left.setProperty("role", "panel"); left.setFixedWidth(248); self.left = left
        lv = QVBoxLayout(left); lv.setContentsMargins(12, 12, 12, 12); lv.setSpacing(8)
        self.title = QLabel(""); self.title.setFont(ui_font(16, QFont.Weight.DemiBold)); self.title.setWordWrap(True); lv.addWidget(self.title)
        self.note = QLabel(""); self.note.setWordWrap(True); lv.addWidget(self.note)          # plain text color: the gray hint color was hard to read here (2.0.12)
        self.facts = QLabel(""); self.facts.setWordWrap(True); lv.addWidget(self.facts)
        self.why = QLabel(""); self.why.setWordWrap(True); self.why.setProperty("role", "hint"); lv.addWidget(self.why)
        self.sides_head = QLabel(""); self.sides_head.setFont(ui_font(13, QFont.Weight.DemiBold)); lv.addWidget(self.sides_head)
        scroll = QScrollArea(); scroll.setWidgetResizable(True); scroll.setFrameShape(QFrame.Shape.NoFrame); self.sides_scroll = scroll
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.list_host = QWidget(); self.list_layout = QVBoxLayout(self.list_host)
        self.list_layout.setContentsMargins(0, 0, 0, 0); self.list_layout.setSpacing(6)
        scroll.setWidget(self.list_host); lv.addWidget(scroll, 1)
        self.left_gap = QWidget(); lv.addWidget(self.left_gap, 1)             # takes the room when there is no side list
        row.addWidget(left)
        self.vp = BuildViewPanel(gl); self.vp.tools_w.hide(); self.vp.compare.hide(); self.vp.rebuild.hide(); self.vp.colour_btn.hide()
        self.vp.home.clicked.connect(self.home)
        row.addWidget(self.vp, 1)
        right = QFrame(); right.setProperty("role", "panel"); right.setFixedWidth(290); self.right = right
        rv = QVBoxLayout(right); rv.setContentsMargins(16, 16, 16, 16); rv.setSpacing(12)
        export_heading = QLabel("Export"); export_heading.setFont(ui_font(17, QFont.Weight.DemiBold)); rv.addWidget(export_heading); self.export_heading = export_heading
        self.detail = QLabel(""); self.detail.setWordWrap(True); self.detail.setProperty("role", "hint"); rv.addWidget(self.detail)
        self.export_stl_b = QPushButton("Export STL"); self.export_stl_b.clicked.connect(self.export_stl); rv.addWidget(self.export_stl_b)
        self.export_as_b = QPushButton("More formats..."); self.export_as_b.clicked.connect(self.open_export); rv.addWidget(self.export_as_b)
        context = QLabel(""); context.setWordWrap(True); context.setProperty("role", "hint"); rv.addWidget(context); self.context = context
        rv.addStretch(1)
        guide = QLabel("Drag to rotate, scroll to zoom, or use the corner cube to choose a view." if gl else
                       "This is a rendered picture. OpenGL is needed to rotate the model in 3D.")
        guide.setWordWrap(True); guide.setProperty("role", "hint"); rv.addWidget(guide)
        row.addWidget(right)
        self.buttons = []; self._facts = {}; self.unprepared = False; self._select(None)

    def source_label(self):
        """The header's source word: "Model only", and the scanner only when the import recorded it."""
        return "Model only, from the scanner" if from_scanner(self.project) else "Model only"

    def label(self, index):
        return side_label(index, self.sides[index]["name"])

    def open_project(self, path, sides):
        self.project = path; self.sides = list(sides); self._facts = {}
        from scanner.adopt_device_scan import needs_preparation
        from app2.project_preview import project_name
        self.unprepared = needs_preparation(path)
        self.title.setText(project_name(path) or os.path.basename(path))
        what, why = about_text(path, len(self.sides), self.unprepared)
        self.note.setText(what); self.why.setText(why)
        self.context.setText("Export saves a new file. The project's own model stays unchanged.")
        while self.list_layout.count():
            item = self.list_layout.takeAt(0)
            if item.widget(): item.widget().hide(); item.widget().deleteLater()
        self.buttons = []
        for i, side in enumerate(self.sides):          # names only: the scanner's white preview sheet looked pasted on the dark panel, and the model is in the view
            button = QPushButton(self.label(i)); button.setAccessibleName("Show " + self.label(i))
            if self.label(i) != side["name"]: button.setToolTip("Folder " + side["name"])
            button.setCheckable(True); button.clicked.connect(lambda _=False, n=i: self._select(n))
            self.buttons.append(button); self.list_layout.addWidget(button)
        self.list_layout.addStretch(1)
        many = len(self.sides) > 1                     # one side: nothing to choose, so no list
        self.sides_head.setText("Sides (%d)" % len(self.sides)); self.sides_head.setVisible(many); self.sides_scroll.setVisible(many); self.left_gap.setVisible(not many)
        self.export_heading.setText("Export this side" if many else "Export")
        self._select(0 if self.sides else None)

    def _show_facts(self):
        """Size, faces or points, and file size of the side shown; the size comes when the model has loaded."""
        side = self.current_side()
        if not side: self.facts.setText(""); return
        f = self._facts.setdefault(side["path"], {})
        if "count" not in f:
            try:
                from stages import plyio
                c = plyio.counts(side["path"]); n = c.get("face") or c.get("vertex", 0)
                f["count"] = "%s %s%s" % (format(n, ","), "face" if c.get("face") else "point", "" if n == 1 else "s")
            except Exception: f["count"] = ""
            try:
                from app2 import disk_usage
                f["file"] = disk_usage.nice(os.path.getsize(side["path"]))
            except OSError: f["file"] = ""
            from app2.imported_projects import color_words
            f["color"] = color_words(side["path"], os.path.dirname(side["path"])) or "None, shown in grey"
        size = f.get("size")                           # always its line, so the panel does not jump when the model has loaded
        lines = [("Size", "measuring..." if size is None else size or "not measured"), ("Mesh" if side["faces"] else "Point cloud", f.get("count")), ("File", f.get("file")), ("Color", f.get("color"))]
        self.facts.setText("\n".join("%s: %s" % (k, v) for k, v in lines if v))

    def clear_project(self):
        self.project = None; self.sides = []; self.request_id += 1; self._select(None)
        for w in (self.title, self.note, self.why): w.setText("")
        if self.loader: self.loader.clear()
        if self.gl: self.vp.view.clear()
        else: self.vp.main.set_image(None)

    def _select(self, index):
        self.request_id += 1
        self.selected = index
        for i, button in enumerate(self.buttons): button.setChecked(i == index)
        side = self.sides[index] if index is not None else None
        self.export_stl_b.setEnabled(bool(side and side["faces"]))
        self.export_as_b.setEnabled(bool(side))
        if not side:
            self.detail.setText(""); self.vp.main.set_chips([], center="No model open"); self._show_facts()
            self.changed.emit(); return
        many = len(self.sides) > 1
        self.detail.setText(((self.label(index) + ": ") if many else "") + ("Finished mesh, ready to export." if side["faces"] else
                            "Point cloud only. It exports as PLY; STL needs a finished mesh."))
        self.vp.main.set_chips([("Model only" + ((" · " + self.label(index)) if many else ""), None), ("Read only", None)])
        self._show_facts()
        if self.gl:
            if self.loader is None:
                from app2.builder.view_data import ViewLoader
                self.loader = ViewLoader(self.bridge)
            self.request_id += 1
            self.loader.request(dict(id=self.request_id, slot="main", items=[dict(key="main", path=side["path"])],
                                     edit=None, mode="scan_color", stage="meshed", path=side["path"], readonly=True, check_mem=True))   # the scan's color when it has any, plain grey when not
        else:
            from PIL import Image
            try:
                with Image.open(side["preview"]) as picture: self.vp.main.set_image(np.asarray(picture.convert("RGB")))
            except (OSError, ValueError): self.vp.main.set_image(None)
            future = self.picture_executor.submit(render_model_picture, side["path"], self._facts.setdefault(side["path"], {}))
            request_id = self.request_id
            future.add_done_callback(lambda done, n=request_id: self._picture_done.emit((n, done)))
        self.changed.emit()

    def _finish_picture(self, result):
        request_id, future = result
        if request_id != self.request_id or self.selected is None: return
        try: picture = future.result()
        except Exception: picture = None
        if picture is not None: self.vp.main.set_image(picture)
        side = self.current_side()
        if side: self._facts.setdefault(side["path"], {}).setdefault("size", "")       # too big or unreadable: not measured
        self._show_facts()

    def _view_ready(self, out):
        if out.get("id") != self.request_id or self.selected is None: return
        if out.get("error") or out.get("too_big") or not out.get("items"):
            side = self.current_side()
            if side: self._facts.setdefault(side["path"], {}).setdefault("size", ""); self._show_facts()
            self.vp.view.clear()
            self.vp.main.set_chips([("Model only", None)], center="Could not show this model here.")
            return
        side = self.current_side(); first = out["items"][0]
        if side: self._facts.setdefault(side["path"], {})["size"] = size_text(first.get("V") if first.get("kind") == "mesh" else first.get("P")); self._show_facts()
        self.vp.view.show_items(out["items"], edit=None, elements=None, frame=True)
        self.vp.view.tools_on = False
        self.home()

    def home(self):
        if self.gl:
            self.vp.view.go_home()
            self.vp.view.cam.orbit(95, -65)
            self.vp.view.cam.zoom(-1.5)
            self.vp.view.camera_moved.emit()
            self.vp.view.update()

    def current_side(self):
        return self.sides[self.selected] if self.selected is not None and self.selected < len(self.sides) else None

    def can_export(self): return bool(self.current_side())

    def _ask_save(self, default, title, filter_text):
        library_dir.ensure_parent(default)
        return QFileDialog.getSaveFileName(self, title, default, filter_text)[0]

    def export_stl(self): self._choose_export("stl")

    def open_export(self):
        if not self.can_export(): return
        from app2.qt.export_sheet import ExportDialog
        dialog = self.__dict__.get("export_dialog")
        if dialog is None:
            dialog = self.export_dialog = ExportDialog(self.window())
            dialog.cancel.connect(dialog.close_sheet)
            dialog.ok.connect(lambda fmt, _zip: (dialog.close_sheet(), self._choose_export(fmt)))
        side = self.current_side()
        formats = [key for key, _label in export_model.formats()] if side["faces"] else ["ply"]
        dialog.present(formats, export_model.last_format() if export_model.last_format() in formats else formats[0], can_zip=False)
        dialog.set_dims(""); dialog.set_texture(bool(side.get("texture")))

    def _choose_export(self, fmt):
        side = self.current_side()
        if not side or self.export_future is not None: return
        if not side["faces"] and fmt != "ply":
            self.message.emit("This side is a point cloud. Export it as PLY; STL needs a finished mesh.", "warn"); return
        base = " ".join(re.sub(r"[^\w\-. ]+", " ", self.title.text() or os.path.basename(self.project or "model")).split()) or "model"
        default = library_dir.export_path(base + (("_" + self.label(self.selected).replace(" ", "_")) if len(self.sides) > 1 else "") + "_model." + fmt)
        dst = self.ask_save(default, "Export model", fmt.upper() + " files (*." + fmt + ")")
        if not dst: return
        if not dst.lower().endswith("." + fmt): dst += "." + fmt
        src = side["path"]
        if os.path.realpath(src) == os.path.realpath(dst):
            self.message.emit("Choose a different file so the project's own model stays unchanged.", "warn"); return
        export_model.save_format(fmt)
        self.export_stl_b.setEnabled(False); self.export_as_b.setEnabled(False)
        self.message.emit("Exporting " + os.path.basename(dst) + "...", "info")

        def write():
            if not side["faces"] and fmt == "ply":
                temp = os.path.join(os.path.dirname(dst), "." + os.path.basename(dst) + ".part")
                try:
                    shutil.copyfile(src, temp); os.replace(temp, dst)
                finally:
                    if os.path.exists(temp): os.remove(temp)
            elif fmt == "obj" and side.get("texture"):
                export_model.write_textured_obj(side["texture"], dst)
            else:
                export_model.export(src, dst, fmt)
            return dst

        self.export_future = self.executor.submit(write)
        self.export_future.add_done_callback(lambda future: self._export_done.emit(future))

    def _finish_export(self, future):
        self.export_future = None
        side = self.current_side(); self.export_stl_b.setEnabled(bool(side and side["faces"])); self.export_as_b.setEnabled(bool(side))
        try: dst = future.result()
        except Exception as exc: self.message.emit("Export failed: " + str(exc).splitlines()[0][:160], "warn")
        else:
            extra = " with its color picture (.mtl and .jpg beside it)" if dst.lower().endswith(".obj") and side and side.get("texture") else ""
            self.message.emit("Saved " + os.path.basename(dst) + extra, "info")

    def shutdown(self):
        self.bridge.close()
        if self.loader: self.loader.close(0); self.loader = None
        self.picture_executor.shutdown(wait=False, cancel_futures=True)
        self.executor.shutdown(wait=False, cancel_futures=True)
