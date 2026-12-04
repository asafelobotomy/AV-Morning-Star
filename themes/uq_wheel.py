"""uq-wheel 1.0.0

The mouse wheel only scrolls. Over a Qt widget that holds a value (a combo box, spin box, slider
or tab bar) the wheel would change that value, so a page scrolled with the pointer passing over
its controls changes settings nobody chose. With this guard installed the widget never sees the
wheel: the scroll area it sits in scrolls instead. An open drop-down list and every scrolling
view work as before. Vendor this file unchanged (see uQ's native/uq-wheel/README.md).

    from uq_wheel import guard_widgets
    app = QApplication(sys.argv)
    guard_widgets(app)

Works with PyQt6 and PySide6, whichever the app has already imported. A widget that must keep
the wheel opts out: widget.setProperty("uqWheelChanges", True).
"""

import sys

_GUARD_ATTR = "_uq_wheel_guard"


def _qt():
    for name in ("PyQt6", "PySide6"):
        if name + ".QtWidgets" in sys.modules:
            return sys.modules[name + ".QtCore"], sys.modules[name + ".QtWidgets"]
    try:
        from PyQt6 import QtCore, QtWidgets
    except ImportError:
        from PySide6 import QtCore, QtWidgets
    return QtCore, QtWidgets


def holds_value(widget, QtWidgets=None):
    """Whether the wheel would change `widget`'s value (and the widget hasn't opted out)."""
    if QtWidgets is None:
        _, QtWidgets = _qt()
    kind = isinstance(widget, (QtWidgets.QComboBox, QtWidgets.QAbstractSpinBox, QtWidgets.QTabBar)) or (
        isinstance(widget, QtWidgets.QAbstractSlider) and not isinstance(widget, QtWidgets.QScrollBar)
    )
    return kind and not widget.property("uqWheelChanges")


def guard_widgets(app):
    """Install the guard on `app` (a QApplication). A second call does nothing."""
    if getattr(app, _GUARD_ATTR, None) is not None:
        return
    QtCore, QtWidgets = _qt()
    wheel = QtCore.QEvent.Type.Wheel

    class _Guard(QtCore.QObject):
        def eventFilter(self, watched, event):  # noqa: N802 (Qt's name)
            if event.type() != wheel or not isinstance(watched, QtWidgets.QWidget):
                return False
            if not holds_value(watched, QtWidgets):
                return False
            # Filtered and not accepted: QApplication offers the wheel to the parent next, so
            # the scroll area the widget sits in scrolls.
            event.ignore()
            return True

    guard = _Guard(app)
    app.installEventFilter(guard)
    setattr(app, _GUARD_ATTR, guard)
