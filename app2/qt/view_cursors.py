# SPDX-License-Identifier: AGPL-3.0-or-later
"""The mouse pointer says what a drag in a 3D view is doing: a turning arrow while it turns the view (or a gizmo ring),
a closed hand while it moves the view (or a gizmo arrow). The pointer from before the drag comes back on release."""
import math

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QCursor, QPainter, QPainterPath, QPen, QPixmap, QPolygonF

_ROTATE = None


# the corner cube's colors (viewnav), so the pointer matches the cube in the view's corner
_EDGE, _TEXT, _DARK = QColor(184, 199, 224), QColor(224, 230, 237), QColor(20, 22, 26)
_FACES = (QColor(64, 69, 77), QColor(48, 51, 59), QColor(56, 60, 68))
_AXIS = {"x": QColor(242, 122, 122), "y": QColor(107, 219, 122), "z": QColor(140, 140, 230)}


def _arc_arrow(p, rect, start, span, color, w):
    path = QPainterPath(); path.arcMoveTo(rect, start); path.arcTo(rect, start, span)
    p.setBrush(Qt.BrushStyle.NoBrush); p.setPen(QPen(color, w, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap)); p.drawPath(path)
    t = math.radians(start + span); cx, cy = rect.center().x(), rect.center().y(); rx, ry = rect.width() / 2, rect.height() / 2
    tip = QPointF(cx + rx * math.cos(t), cy - ry * math.sin(t))
    dx, dy = -rx * math.sin(t), -ry * math.cos(t); n = math.hypot(dx, dy) or 1.0; dx, dy = dx / n, dy / n
    if span < 0: dx, dy = -dx, -dy
    nx, ny = -dy, dx
    head = QPolygonF([QPointF(tip.x() + 5 * dx, tip.y() + 5 * dy), QPointF(tip.x() + 4 * nx - dx, tip.y() + 4 * ny - dy),
                      QPointF(tip.x() - 4 * nx - dx, tip.y() - 4 * ny - dy)])
    p.setPen(QPen(color, max(1.0, w - 2), Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin))
    p.setBrush(color); p.drawPolygon(head)


def rotate_cursor():
    """The corner cube (its faces, and its X/Y/Z edges in red, green, blue) inside a round arrow; white with a dark
    outline so it shows on a light model and on the dark background."""
    global _ROTATE
    if _ROTATE is not None: return _ROTATE
    s = 32; pm = QPixmap(s, s); pm.fill(Qt.GlobalColor.transparent)
    p = QPainter(pm); p.setRenderHint(QPainter.RenderHint.Antialiasing)
    cx, cy, e = 16.0, 15.0, 7.0; h = e * 0.5; k = e * 0.87
    top = [(cx, cy - e), (cx + k, cy - h), (cx, cy), (cx - k, cy - h)]
    left = [(cx - k, cy - h), (cx, cy), (cx, cy + e), (cx - k, cy + h)]
    right = [(cx, cy), (cx + k, cy - h), (cx + k, cy + h), (cx, cy + e)]
    for face, col in zip((top, left, right), _FACES):
        p.setPen(QPen(_EDGE, 1.0)); p.setBrush(col); p.drawPolygon(QPolygonF([QPointF(*q) for q in face]))
    near = QPointF(cx, cy + e)
    for key, end in (("x", QPointF(cx - k, cy + h)), ("y", QPointF(cx + k, cy + h)), ("z", QPointF(cx, cy))):
        p.setPen(QPen(_AXIS[key], 1.8)); p.drawLine(near, end)
    for col, w in ((_DARK, 4.6), (_TEXT, 2.0)): _arc_arrow(p, QRectF(3, 3, 26, 26), 110, 250, col, w)
    p.end()
    _ROTATE = QCursor(pm, 16, 16)
    return _ROTATE


def move_cursor():
    return QCursor(Qt.CursorShape.ClosedHandCursor)


def show_drag(widget, turning):
    """Call on each drag step: the first one saves the widget's pointer and shows the drag's own."""
    if getattr(widget, "_rest_cursor", None) is None:
        widget._rest_cursor = widget.cursor()
        widget._drag_turning = None
    if widget._drag_turning is not turning:
        widget._drag_turning = turning
        widget.setCursor(rotate_cursor() if turning else move_cursor())


def end_drag(widget):
    """On release: the pointer from before the drag."""
    rest = getattr(widget, "_rest_cursor", None)
    if rest is not None:
        widget.setCursor(rest); widget._rest_cursor = None; widget._drag_turning = None
