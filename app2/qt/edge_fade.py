"""Soft top and bottom edges on every scrolling list: content fades out where it runs under the edge instead of being
cut off flat. The top fades only once the list is scrolled down, the bottom only while there is more below. The fade
is an opacity mask on the content itself, so it works on any background. Installed once for the whole app."""
from PySide6.QtCore import QEvent, QObject, Qt, QTimer
from PySide6.QtGui import QBrush, QColor, QLinearGradient
from PySide6.QtWidgets import QAbstractScrollArea, QGraphicsOpacityEffect, QWidget

FADE_PX = 24
MIN_HEIGHT = 4 * FADE_PX       # shorter views keep hard edges: the fade would eat most of what shows


def _blocked(area):
    """Views the fade must leave alone: popups (combo lists), anything showing a GL view (an effect breaks it), views
    that already carry an effect, and ones that opt out with the property noEdgeFade."""
    if area.property("noEdgeFade"): return True
    if area.window().windowType() == Qt.WindowType.Popup: return True
    vp = area.viewport()
    if vp.graphicsEffect() is not None and not isinstance(vp.graphicsEffect(), _Fade): return True
    for w in vp.findChildren(QWidget):
        if w.graphicsEffect() is not None or "OpenGL" in type(w).__name__ or w.inherits("QOpenGLWidget"): return True
    return False


class _Fade(QGraphicsOpacityEffect):
    pass


class _Watcher(QObject):
    """Keeps one scroll area's mask up to date as it scrolls and resizes."""

    def __init__(self, area):
        super().__init__(area)
        self.area = area; self.effect = None
        for bar in (area.verticalScrollBar(),):
            bar.valueChanged.connect(self.refresh); bar.rangeChanged.connect(self.refresh)
        area.viewport().installEventFilter(self)
        self.refresh()

    def eventFilter(self, obj, ev):
        if ev.type() == QEvent.Type.Resize: QTimer.singleShot(0, self.refresh)
        return False

    def refresh(self, *_):
        area = self.area; vp = area.viewport(); bar = area.verticalScrollBar(); h = vp.height()
        top = bar.value() > bar.minimum(); bottom = bar.value() < bar.maximum()
        if h < MIN_HEIGHT or not (top or bottom):
            if self.effect is not None: self.effect.setEnabled(False)      # nothing to fade: no off-screen render
            return
        if self.effect is None:
            self.effect = _Fade(vp); vp.setGraphicsEffect(self.effect)
        f = FADE_PX / h; g = QLinearGradient(0, 0, 0, h)
        solid, clear = QColor(0, 0, 0, 255), QColor(0, 0, 0, 0)
        g.setColorAt(0.0, clear if top else solid); g.setColorAt(f, solid)
        g.setColorAt(1.0 - f, solid); g.setColorAt(1.0, clear if bottom else solid)
        self.effect.setOpacityMask(QBrush(g)); self.effect.setEnabled(True)


class _Installer(QObject):
    """App-wide: the first time a scroll area shows, it gets a watcher (unless blocked)."""

    def eventFilter(self, obj, ev):
        if ev.type() == QEvent.Type.Show and isinstance(obj, QAbstractScrollArea) and not obj.property("_edgeFade"):
            obj.setProperty("_edgeFade", True)
            try:
                if not _blocked(obj): _Watcher(obj)
            except RuntimeError:            # deleted while showing
                pass
        return False


def install(app):
    if app.property("_edgeFadeInstalled"): return
    app.setProperty("_edgeFadeInstalled", True)
    app._edge_fade = _Installer(app); app.installEventFilter(app._edge_fade)
