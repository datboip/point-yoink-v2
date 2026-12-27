"""A drag in a 3D view shows what it does: a turning arrow to turn, a closed hand to move; the old pointer comes back."""
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QApplication, QWidget

from app2.qt import view_cursors as VC


def test_turn_then_move_then_release():
    app = QApplication.instance() or QApplication([])
    w = QWidget(); w.setCursor(Qt.CursorShape.OpenHandCursor)
    VC.show_drag(w, True)
    assert w.cursor().shape() == Qt.CursorShape.BitmapCursor and not w.cursor().pixmap().isNull()
    VC.show_drag(w, False)
    assert w.cursor().shape() == Qt.CursorShape.ClosedHandCursor
    VC.end_drag(w)
    assert w.cursor().shape() == Qt.CursorShape.OpenHandCursor
    VC.end_drag(w)                                       # a second release changes nothing
    assert w.cursor().shape() == Qt.CursorShape.OpenHandCursor
