"""Video fetch workflow and YouTube auth retry handling."""

from urllib.parse import urlparse

from PyQt6.QtCore import Qt
from PyQt6.QtWidgets import QMessageBox

from constants import drm_display_name, is_drm_host
from extractors import is_youtube_url, platform_name_for_url
from themes import uq_copy
from threads import CookieScanThread, URLScraperThread

from .cookie_errors import auth_help_message, parse_cookie_error


def _critical_plain(parent, title, message):
    """Show a QMessageBox.Icon.Critical with the message rendered as plain text.

    Qt's static QMessageBox methods use AutoText which silently promotes to
    RichText when the string contains HTML-like characters.  This helper
    forces PlainText so that raw yt-dlp error strings (which can contain
    angle brackets, ampersands, etc.) display verbatim.
    """
    box = QMessageBox(parent)
    box.setWindowTitle(title)
    box.setIcon(QMessageBox.Icon.Critical)
    box.setTextFormat(Qt.TextFormat.PlainText)
    box.setText(message)
    box.addButton(QMessageBox.StandardButton.Ok)
    uq_copy.qt_message_box(box)  # "Copy": the title and the whole error, the box stays open
    box.exec()


class FetchAuthMixin:
    """Fetch videos and handle authentication retries."""

    def fetch_videos(self, *, _auth_retry=False):
        url = self.url_input.text().strip()
        if not url:
            QMessageBox.warning(self, "Error", "Please enter a URL")
            return

        if not url.startswith(('http://', 'https://')):
            QMessageBox.warning(self, "Error", "Please enter a valid URL starting with http:// or https://")
            return

        # DRM pre-flight: block known DRM hosts before hitting yt-dlp.
        try:
            hostname = (urlparse(url).hostname or '').lower()
        except Exception:
            hostname = ''
        if hostname and is_drm_host(hostname):
            service = drm_display_name(hostname)
            QMessageBox.warning(
                self,
                "DRM-Protected Content",
                f"{service} uses DRM (Digital Rights Management) copy protection.\n\n"
                "DRM-protected content cannot be downloaded by this app.\n\n"
                "Affected services include: Netflix, Disney+, Prime Video, Hulu, Spotify,\n"
                "Apple TV+, HBO Max, Peacock, Crunchyroll, Rakuten TV, and others.\n\n"
                "This is a platform restriction, not a bug."
            )
            return

        if hasattr(self, 'scraper_thread') and self.scraper_thread is not None and self.scraper_thread.isRunning():
            return

        if not _auth_retry:
            self._youtube_auth_handled = False

        cookies_from_browser = None
        is_youtube = is_youtube_url(url)

        resolved_browser = None
        if self.browser_preference not in ('auto', 'none'):
            resolved_browser = self.browser_preference

        platform = platform_name_for_url(url)

        if is_youtube:
            if self.browser_preference not in ('auto', 'none') and resolved_browser:
                cookies_from_browser = resolved_browser
                self.status_label.setText(f"Fetching with {resolved_browser.title()} authentication...")
            else:
                self.status_label.setText("Fetching video information (no authentication)...")
        elif self.browser_preference not in ('auto', 'none') and resolved_browser:
            cookies_from_browser = resolved_browser
            self.status_label.setText(f"Fetching from {platform} with {resolved_browser.title()} authentication...")
        else:
            self.status_label.setText(f"Fetching from {platform}...")

        self.statusBar().showMessage(f"Connecting to {platform}...")
        self.fetch_btn.setEnabled(False)
        self.download_btn.setEnabled(False)
        self.clear_videos_list()

        self.scraper_thread = URLScraperThread(url, cookies_from_browser=cookies_from_browser)
        self._fetch_cookies_used = cookies_from_browser
        self.scraper_thread.finished.connect(self.on_videos_fetched)
        self.scraper_thread.error.connect(self.on_fetch_error)
        self.scraper_thread.start()

    def parse_cookie_error(self, error):
        return parse_cookie_error(error)

    def on_fetch_error(self, error):
        user_friendly_error = parse_cookie_error(error)
        error_lower = error.lower()
        is_bot_error = (
            'sign in to confirm' in error_lower
            or ('bot' in error_lower and 'youtube' in error_lower)
        )

        is_youtube = is_youtube_url(self.url_input.text().strip())

        if is_youtube and is_bot_error and not self._youtube_auth_handled:
            self._youtube_auth_handled = True

            # Ask *before* touching any browser cookie store — the documented
            # privacy model is that cookies are never read without consent.
            reply = QMessageBox.question(
                self,
                "YouTube Authentication Required",
                "YouTube is requesting authentication to prevent bot access.\n\n"
                "May AV Morning Star check your installed browsers for a YouTube "
                "login and retry with it?\n\n"
                "Cookies are read locally by yt-dlp and are never saved by this app.",
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                QMessageBox.StandardButton.Yes,
            )
            if reply != QMessageBox.StandardButton.Yes:
                self._youtube_auth_handled = False
                self.fetch_btn.setEnabled(True)
                self.status_label.setText("Authentication declined")
                self.statusBar().showMessage("YouTube authentication required")
                return

            # Scan cookie stores off the UI thread; the fetch button stays
            # disabled until _on_cookie_scan_done() retries or gives up.
            self.status_label.setText("Checking browsers for a YouTube login...")
            self._auth_error = error
            self.cookie_scan_thread = CookieScanThread()
            self.cookie_scan_thread.finished.connect(self._on_cookie_scan_done)
            self.cookie_scan_thread.start()
            return

        self._youtube_auth_handled = False
        self.fetch_btn.setEnabled(True)
        self.status_label.setText("Error fetching videos")
        self.statusBar().showMessage("Failed to fetch videos")

        if user_friendly_error:
            _critical_plain(self, "Error", user_friendly_error)
        else:
            _critical_plain(self, "Error", error)

    def _on_cookie_scan_done(self, browsers_with_youtube):
        """Retry with the first browser holding a YouTube login, or explain why not."""
        if browsers_with_youtube:
            browser = browsers_with_youtube[0]
            # The failed thread has emitted its error but may not have
            # returned from run() yet; fetch_videos() would silently bail.
            if self.scraper_thread is not None:
                self.scraper_thread.wait()
            original_preference = self.browser_preference
            self.browser_preference = browser
            self.status_label.setText(f"Retrying with {browser.title()} authentication...")
            self.fetch_videos(_auth_retry=True)
            self.browser_preference = original_preference
            return

        self.fetch_btn.setEnabled(True)
        self.status_label.setText("Authentication required")
        self.statusBar().showMessage("YouTube authentication required")
        box = QMessageBox(self)
        box.setWindowTitle("Authentication Required")
        box.setIcon(QMessageBox.Icon.Warning)
        box.setTextFormat(Qt.TextFormat.PlainText)
        box.setText(auth_help_message(self._auth_error))
        box.exec()

