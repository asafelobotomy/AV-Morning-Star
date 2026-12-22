#!/usr/bin/env python3
"""
AV Morning Star - Media Downloader
A PyQt6 application for downloading videos and audio from URLs
"""

import logging
import os
import sys
import traceback

from constants import (
    APP_FULL_TITLE,
    APP_VERSION,
    DEFAULT_FILENAME_TAGS,
    ICON_FILENAME,
    MODE_BASIC,
)
from settings import load_browser_preference, load_output_path, load_theme

# Suppress Qt Wayland warnings
os.environ['QT_LOGGING_RULES'] = 'qt.qpa.wayland=false'

# Add Deno to PATH if installed (required for YouTube PO tokens)
deno_path = os.path.expanduser('~/.deno/bin')
if os.path.exists(deno_path) and deno_path not in os.environ.get('PATH', ''):
    os.environ['PATH'] = f"{deno_path}:{os.environ.get('PATH', '')}"
    os.environ['DENO_INSTALL'] = os.path.expanduser('~/.deno')

from PyQt6.QtCore import Qt  # noqa: E402
from PyQt6.QtGui import QIcon  # noqa: E402
from PyQt6.QtWidgets import QApplication, QMainWindow  # noqa: E402

import single_instance  # noqa: E402
from app_mixins import (  # noqa: E402
    DownloadHandlersMixin,
    FetchAuthMixin,
    FilenameTagsMixin,
    FormatHandlersMixin,
    UILayoutMixin,
    UIOptionsMixin,
    VideosListMixin,
    WindowLifecycleMixin,
)
from themes import uq_diag  # noqa: E402
from themes.uq_wheel import guard_widgets  # noqa: E402


class MediaDownloaderApp(
    QMainWindow,
    UILayoutMixin,
    UIOptionsMixin,
    FilenameTagsMixin,
    FormatHandlersMixin,
    FetchAuthMixin,
    VideosListMixin,
    DownloadHandlersMixin,
    WindowLifecycleMixin,
):
    def __init__(self):
        super().__init__()
        self.videos_list = []
        self.checkboxes = []
        self.output_path = os.path.expanduser(load_output_path())
        self.mode = MODE_BASIC
        self.filename_template = DEFAULT_FILENAME_TAGS.copy()
        self.browser_preference = load_browser_preference()
        self._youtube_auth_handled = False
        self.current_theme = load_theme()

        self.init_ui()
        self.apply_theme(self.current_theme)


def _excepthook(exc_type, exc_value, exc_tb):
    """Log uncaught exceptions instead of letting PyQt6 abort the process.

    Without a custom hook, PyQt6 calls qFatal() on any exception raised in a
    slot, killing the whole app (and every in-flight download) with SIGABRT.
    """
    traceback.print_exception(exc_type, exc_value, exc_tb)
    app = QApplication.instance()
    if app is None:
        return
    from PyQt6.QtWidgets import QMessageBox
    box = QMessageBox(app.activeWindow())
    box.setWindowTitle("Unexpected Error")
    box.setIcon(QMessageBox.Icon.Critical)
    box.setTextFormat(Qt.TextFormat.PlainText)
    box.setText(f"An unexpected error occurred:\n\n{exc_type.__name__}: {exc_value}")
    box.exec()


_USAGE = """Usage: av-morning-star [OPTION]

AV Morning Star's window: download video and audio from links.

  -V, --version  print the version
  -h, --help     print this help
"""


def answer_version_or_help(argv):
    """`--version` and `--help` answer on the terminal, before anything needs a display."""
    for arg in argv[1:]:
        if arg in ('--version', '-V'):
            print(f"av-morning-star {APP_VERSION}")
            return True
        if arg in ('--help', '-h'):
            print(_USAGE, end='')
            return True
    return False


def main():
    if answer_version_or_help(sys.argv):
        return
    os.environ['RESOURCE_NAME'] = 'av-morning-star'
    sys.excepthook = _excepthook
    # uQ's log lines and crash records; an uncaught error is recorded, then _excepthook shows it.
    uq_diag.init('av-morning-star', APP_VERSION, logging.WARNING)

    app = QApplication(sys.argv)
    # The mouse wheel only scrolls: it never changes a combo box, number box, slider or tab the
    # pointer is over (uQ's uq-wheel kit).
    guard_widgets(app)
    app.setStyle("Fusion")
    app.setApplicationName("av-morning-star")
    app.setApplicationDisplayName(APP_FULL_TITLE)
    app.setDesktopFileName("com.github.asafelobotomy.avmorningstar.desktop")

    # A second start brings the open window forward instead of opening another.
    windows = []
    if single_instance.claim(app, lambda: windows[0] if windows else None):
        return

    icon_path = os.path.join(os.path.dirname(__file__), ICON_FILENAME)
    if os.path.exists(icon_path):
        app.setWindowIcon(QIcon(icon_path))

    # No splash screen: the window takes a tenth of a second to build, and Qt waits up to a second
    # for a splash to appear on Wayland.
    window = MediaDownloaderApp()
    windows.append(window)
    window.show()

    sys.exit(app.exec())


if __name__ == '__main__':
    main()
