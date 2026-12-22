"""Application dialog windows."""

from PyQt6.QtGui import QFont
from PyQt6.QtWidgets import (
    QComboBox,
    QDialog,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from constants import (
    BTN_CANCEL,
    BTN_SAVE,
    DEFAULT_BROWSER_PREFERENCE,
    GROUP_AUTHENTICATION,
    PREFERENCES_WINDOW_MIN_HEIGHT,
    PREFERENCES_WINDOW_MIN_WIDTH,
    PREFERENCES_WINDOW_TITLE,
)
from settings import save_browser_preference
from themes import DARK, highlight_changed

# The Authentication choices, in the order the combo box lists them.
BROWSERS = ('auto', 'none', 'firefox', 'chrome', 'brave', 'edge', 'chromium', 'opera', 'vivaldi')


def _tint(colour):
    """A #rrggbb colour at 13%, as uQ Settings tints a changed row."""
    red, green, blue = (int(colour[i:i + 2], 16) for i in (1, 3, 5))
    return f"rgba({red}, {green}, {blue}, 33)"


class PreferencesDialog(QDialog):
    """Preferences dialog for application settings."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle(PREFERENCES_WINDOW_TITLE)
        self.setMinimumSize(PREFERENCES_WINDOW_MIN_WIDTH, PREFERENCES_WINDOW_MIN_HEIGHT)
        self.setModal(True)

        self.parent_app = parent

        layout = QVBoxLayout(self)

        title = QLabel("Preferences")
        title.setFont(QFont("Arial", 14, QFont.Weight.Bold))
        layout.addWidget(title)

        layout.addSpacing(20)

        auth_group = QGroupBox(GROUP_AUTHENTICATION)
        auth_layout = QVBoxLayout()

        main_desc = QLabel(
            "To download YouTube videos, AV Morning Star can use your browser's login session.\n"
            "Simply select the browser where you're logged into YouTube."
        )
        main_desc.setWordWrap(True)
        auth_layout.addWidget(main_desc)

        # Tinted while it isn't at its default, with a button that puts the default back.
        self.browser_row = QWidget()
        self.browser_row.setObjectName("setting_row")
        accent = getattr(parent, "_active_theme", DARK)["vars"]["accent"]
        self.browser_row.setStyleSheet(
            f'#setting_row[changed="true"] {{ background-color: {_tint(accent)};'
            f' border-left: 3px solid {accent}; border-radius: 4px; }}'
            '#setting_row QLabel { background: transparent; }'
        )
        browser_layout = QHBoxLayout(self.browser_row)
        browser_layout.addWidget(QLabel("Authentication:"))

        self.browser_combo = QComboBox()
        self.browser_combo.addItems([
            "Auto (Recommended)",
            "None (No authentication)",
            "Firefox",
            "Chrome",
            "Brave",
            "Edge",
            "Chromium",
            "Opera",
            "Vivaldi",
        ])
        self.browser_combo.setToolTip(
            "Auto mode tries without cookies first and asks before reading browser cookies"
        )
        browser_layout.addWidget(self.browser_combo)
        self.default_btn = QPushButton("Back to Auto")
        self.default_btn.setToolTip("Changed from the default (Auto)")
        default = BROWSERS.index(DEFAULT_BROWSER_PREFERENCE)
        self.default_btn.clicked.connect(lambda: self.browser_combo.setCurrentIndex(default))
        browser_layout.addWidget(self.default_btn)
        browser_layout.addStretch()

        auth_layout.addWidget(self.browser_row)

        instructions = QLabel(
            "<b>Important:</b> Make sure you're logged into YouTube in the selected browser before downloading."
        )
        instructions.setWordWrap(True)
        instructions.setObjectName("auth_instructions")
        auth_layout.addWidget(instructions)

        auth_group.setLayout(auth_layout)
        layout.addWidget(auth_group)

        layout.addStretch()

        button_layout = QHBoxLayout()
        button_layout.addStretch()

        cancel_btn = QPushButton(BTN_CANCEL)
        cancel_btn.clicked.connect(self.close)
        button_layout.addWidget(cancel_btn)

        save_btn = QPushButton(BTN_SAVE)
        save_btn.clicked.connect(self.save_preferences)
        save_btn.setDefault(True)
        button_layout.addWidget(save_btn)

        layout.addLayout(button_layout)

        if parent:
            current_browser = getattr(parent, 'browser_preference', 'auto')
            if current_browser in BROWSERS:
                self.browser_combo.setCurrentIndex(BROWSERS.index(current_browser))
        self.browser_combo.currentIndexChanged.connect(self.mark_changed)
        self.mark_changed()

    def mark_changed(self, *_args):
        """Tint the row while its choice isn't the default (uQ can switch this off)."""
        changed = (BROWSERS[self.browser_combo.currentIndex()] != DEFAULT_BROWSER_PREFERENCE
                   and highlight_changed())
        self.default_btn.setVisible(changed)
        self.browser_row.setProperty("changed", "true" if changed else "false")
        self.browser_row.style().polish(self.browser_row)

    def save_preferences(self):
        """Save preferences and close dialog."""
        if self.parent_app:
            preference = BROWSERS[self.browser_combo.currentIndex()]
            self.parent_app.browser_preference = preference
            save_browser_preference(preference)
        self.close()
