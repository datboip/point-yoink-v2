"""Scrolling lists fade at the edge they run under: top only once scrolled, bottom only while more is below."""
from PySide6.QtWidgets import QApplication, QLabel, QScrollArea, QVBoxLayout, QWidget

from app2.qt import edge_fade


def _area(n):
    app = QApplication.instance() or QApplication([]); edge_fade.install(app)
    area = QScrollArea(); area.setWidgetResizable(True); inner = QWidget(); lay = QVBoxLayout(inner)
    for i in range(n): lay.addWidget(QLabel("row %d" % i))
    area.setWidget(inner); area.resize(240, 300); area.show()
    for _ in range(5): app.processEvents()
    return app, area


def test_long_list_fades_bottom_then_both():
    app, area = _area(60)
    eff = area.viewport().graphicsEffect()
    assert eff is not None and eff.isEnabled()
    stops = dict(eff.opacityMask().gradient().stops())
    assert stops[0.0].alpha() == 255 and stops[1.0].alpha() == 0        # at the top: bottom fades only
    area.verticalScrollBar().setValue(area.verticalScrollBar().maximum() // 2); app.processEvents()
    stops = dict(area.viewport().graphicsEffect().opacityMask().gradient().stops())
    assert stops[0.0].alpha() == 0 and stops[1.0].alpha() == 0
    area.verticalScrollBar().setValue(area.verticalScrollBar().maximum()); app.processEvents()
    stops = dict(area.viewport().graphicsEffect().opacityMask().gradient().stops())
    assert stops[0.0].alpha() == 0 and stops[1.0].alpha() == 255
    area.close()


def test_short_list_has_no_fade():
    app, area = _area(2)
    eff = area.viewport().graphicsEffect()
    assert eff is None or not eff.isEnabled()
    area.close()


def test_opt_out():
    app = QApplication.instance() or QApplication([]); edge_fade.install(app)
    area = QScrollArea(); area.setProperty("noEdgeFade", True); inner = QWidget(); lay = QVBoxLayout(inner)
    for i in range(60): lay.addWidget(QLabel("row %d" % i))
    area.setWidget(inner); area.resize(240, 300); area.show(); app.processEvents()
    assert area.viewport().graphicsEffect() is None
    area.close()
