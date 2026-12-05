# uq-copy 1.0.0
""" "Copy to clipboard" for an error, a problem code or an id, in Python apps.

The same job as UqCopy.qml: a small icon button that puts the whole message (with its code or
id) on the clipboard and shows a tick for a moment. Vendor this file unchanged.

GTK 4:            box.append(uq_copy.gtk_button(lambda: label.get_text()))
Qt Widgets:       layout.addWidget(uq_copy.qt_button(lambda: label.text()))
A QMessageBox:    uq_copy.qt_message_box(box)  # a Copy button that leaves the box open
A status line:    row.append(uq_copy.gtk_follow(label))  # shown only while it reports a failure
                  layout.addWidget(uq_copy.qt_follow(label))

`text` is a string or a function returning one, read when the button is pressed.
"""

from __future__ import annotations

import re
from collections.abc import Callable
from typing import Any

TIP = "Copy to clipboard"
DONE = "Copied"
TICK_MS = 1500

Text = str | Callable[[], str]

# A status line that says something failed: "Couldn't save: …", "Scan failed", "Error: …".
_FAILED = re.compile(
    r"^(couldn't|could not|can't|cannot)\b|\bfail|\berror\b|\bunavailable\b", re.IGNORECASE
)


def looks_failed(text: str) -> bool:
    """Whether a status line reports a failure (and so gets a copy button)."""
    return bool(_FAILED.search(text or ""))


def _read(text: Text) -> str:
    value = text() if callable(text) else text
    return "" if value is None else str(value)


def join(*parts: Any) -> str:
    """The non-empty parts, one per line: a title, the message, "Code: X"."""
    return "\n".join(str(p) for p in parts if p not in (None, ""))


def gtk_button(text: Text) -> Any:
    """A flat GTK 4 icon button that copies `text`."""
    import gi

    gi.require_version("Gtk", "4.0")
    gi.require_version("Gdk", "4.0")
    from gi.repository import Gdk, GLib, Gtk

    button = Gtk.Button.new_from_icon_name("edit-copy-symbolic")
    button.add_css_class("flat")
    button.add_css_class("uq-copy")
    button.set_tooltip_text(TIP)
    button.set_valign(Gtk.Align.START)
    button.update_property([Gtk.AccessibleProperty.LABEL], [TIP])

    def back() -> bool:
        button.set_icon_name("edit-copy-symbolic")
        button.set_tooltip_text(TIP)
        return False

    def clicked(_b: Any) -> None:
        value = _read(text)
        if not value:
            return
        display = button.get_display() or Gdk.Display.get_default()
        display.get_clipboard().set(value)
        button.set_icon_name("object-select-symbolic")
        button.set_tooltip_text(DONE)
        GLib.timeout_add(TICK_MS, back)

    button.connect("clicked", clicked)
    return button


def gtk_follow(label: Any) -> Any:
    """A gtk_button() beside a status `label` (Gtk.Label) that shows only while the label
    reports a failure (looks_failed) and copies its text."""
    button = gtk_button(label.get_text)

    def sync(*_a: Any) -> None:
        button.set_visible(looks_failed(label.get_text()))

    label.connect("notify::label", sync)
    sync()
    return button


def _qt() -> Any:
    try:
        from PyQt6 import QtCore, QtGui, QtWidgets
    except ImportError:  # pragma: no cover - PySide6 apps
        from PySide6 import QtCore, QtGui, QtWidgets  # type: ignore[no-redef]
    return QtCore, QtGui, QtWidgets


def _qt_copy(button: Any, text: Text, label: bool) -> None:
    QtCore, QtGui, _ = _qt()
    value = _read(text)
    if not value:
        return
    QtGui.QGuiApplication.clipboard().setText(value)
    button.setIcon(QtGui.QIcon.fromTheme("checkmark", QtGui.QIcon.fromTheme("dialog-ok")))
    button.setToolTip(DONE)
    if label:
        button.setText(DONE)

    def back() -> None:
        button.setIcon(QtGui.QIcon.fromTheme("edit-copy"))
        button.setToolTip(TIP)
        if label:
            button.setText("Copy")

    QtCore.QTimer.singleShot(TICK_MS, back)


def qt_button(text: Text, parent: Any = None) -> Any:
    """A flat Qt Widgets tool button that copies `text`."""
    _, QtGui, QtWidgets = _qt()
    button = QtWidgets.QToolButton(parent)
    button.setObjectName("uqCopy")
    button.setAutoRaise(True)
    button.setIcon(QtGui.QIcon.fromTheme("edit-copy"))
    button.setText(TIP)
    button.setToolTip(TIP)
    button.setAccessibleName(TIP)
    button.clicked.connect(lambda: _qt_copy(button, text, False))
    return button


def qt_follow(label: Any, parent: Any = None) -> Any:
    """A qt_button() beside a status `label` (QLabel) that shows only while the label reports a
    failure (looks_failed) and copies its text. Call `sync()` on the result after setText."""
    QtCore, _, _ = _qt()
    button = qt_button(label.text, parent)

    def sync() -> None:
        button.setVisible(looks_failed(label.text()))

    button.sync = sync  # type: ignore[attr-defined]
    timer = QtCore.QTimer(button)
    timer.setInterval(250)
    last = {"text": None}

    def tick() -> None:
        if label.text() != last["text"]:
            last["text"] = label.text()
            sync()

    timer.timeout.connect(tick)
    timer.start()
    sync()
    return button


def qt_message_box(box: Any, text: Text | None = None) -> Any:
    """Add a Copy button to a QMessageBox; it copies the title, text and details and the box
    stays open. Returns the button."""
    _, QtGui, QtWidgets = _qt()

    def whole() -> str:
        return join(box.windowTitle(), box.text(), box.informativeText(), box.detailedText())

    button = QtWidgets.QPushButton(QtGui.QIcon.fromTheme("edit-copy"), "Copy")
    button.setObjectName("uqCopy")
    button.setToolTip(TIP)
    box.addButton(button, QtWidgets.QMessageBox.ButtonRole.ActionRole)
    button.clicked.disconnect()  # QMessageBox closes on any button; this one only copies
    button.clicked.connect(lambda: _qt_copy(button, whole if text is None else text, True))
    return button
