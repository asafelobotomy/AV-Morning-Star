# Changelog

All notable changes to AV Morning Star will be documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.0.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [Unreleased]

## [0.10.3] - 2026-12-26

### Changed

- The files that build and check AV Morning Star are updated. Nothing changes in how it looks or works.

## [0.10.2] - 2026-12-22

### Changed

- **Scroll bars are thin and stay where you can see them.** Every list shows a thin scroll bar while there is more than fits, in uQ's colours and with room of its own, so it never covers a row. Settings › Look and layouts › Windows in uQ sets how wide it is and whether it hides until you scroll (uQ 0.3.112 or newer).

## [0.10.1] - 2026-12-22

### Changed

- Every problem this app can report has a way out in uQ's Settings › Problems: a button that fixes it, a page to open or a command to copy. A crash record can be read only by you.

## [0.10.0] - 2026-12-22

### Added

- Problems have a code, and uQ knows them: Settings › Problems says what a failed download, an unreadable link or a browser sign-in means and what to do, and `uqctl report --app av-morning-star` makes a report to share. The log never names the video or its address.
- If the app crashes or hits an unexpected error, it leaves a crash record that uQ lists with a report to copy.
- **A changed setting stands out.** In Preferences, the Authentication row is tinted while it isn't at its default (Auto), with a button that puts it back. On uQ, its Highlight changed settings switch turns this off.

## [0.9.2] - 2026-12-21

### Changed

- The window opens in about half a second instead of three. The splash screen is gone: it took longer to show than the window takes to build, then hid it for another second and a half.

## [0.9.1] - 2026-12-13

### Changed

- Downloads and every FFmpeg pass they start (merges, re-encodes, the filter pass) run at background priority: nice 10 and the lowest best-effort IO level. A long Stabilize pass no longer competes with the desktop or a game, and the window itself keeps its normal priority. scdr, uQ's priority daemon, keeps it that way. `AVMS_LOW_PRIORITY=0` turns it off.

## [0.9.0] - 2026-12-13

### Changed

- Video filters (Denoise, Stabilize, Sharpen) run on all CPU cores. The video is split into chunks of whole frames that are filtered and encoded side by side, then joined without another encode. FFmpeg's deshake uses one core, so before this a 1080p film with Stabilize took about twice its length while the other cores sat idle. On a 4-core test machine a 150 s clip with all filters went from 160 s to 93 s; the gain grows with the number of cores (up to 8 chunks at once).
- Each chunk starts a few seconds early (8 s with Stabilize, 1 s with Denoise) so the filters settle before the frames that are kept. The joins match a single pass: every frame is kept once, frame timing stays even, and frames at the joins differ from a single pass no more than any two encodes do (40+ dB PSNR).
- Audio filters (Normalize, audio Denoise) run once over the whole track, at the same time as the video chunks. Audio-only filters on a video keep the old single pass, which is already fast.
- FLV and AVI files, videos under two minutes, and one-core machines run as one pass, as before.
- The Stabilize Video tooltip says how long it takes now.

## [0.8.0] - 2026-12-12

### Added

- The filter pass after a download (denoise, stabilize, sharpen, normalize) shows its progress and the time left, such as "Applying filters: 14% · about 1 h 55 min left", instead of sitting at "Post-processing... 100%" until it ends. A long film with these filters can take hours.
- Cancel works during the filter pass: it stops FFmpeg and removes the half-written file. The downloaded video stays as it was.

### Changed

- Video filters re-encode about twice as fast: x264 uses the "faster" preset instead of "medium" (similar size at CRF 22), and WebM's VP9 uses row multithreading with cpu-used 4.
- The Stabilize Video and Denoise Video tooltips say how slow they are. Stabilize uses FFmpeg's deshake, which runs on one CPU core: a 1080p video takes about twice its own length.
- CI installs FFmpeg so the filter pass tests run against a real FFmpeg and yt-dlp.
- Contributor files: CONTRIBUTING, a code of conduct, CODEOWNERS, pull request and bug report templates, .editorconfig and .gitattributes. CI jobs have time limits, and a new push to a pull request cancels its older runs.

## [0.7.0] - 2026-12-06

### Added

- Downloads show in hauler's list ("AV Morning Star via yt-dlp") with their progress, when hauler 0.6.0 or newer is running and its "downloads from other apps" setting is on. Pause in hauler pauses the download here until Resume; Remove in hauler skips that video and the rest of the batch carries on. yt-dlp still does the downloading. Without hauler nothing changes.

## [0.6.0] - 2026-12-05

### Added

- An AppImage for any distribution: each release also gets `av-morning-star-x86_64.AppImage`, built on Arch with Python, PyQt6, yt-dlp and FFmpeg inside (the C library and loader too), so the one file runs on old and new distributions. CI builds it on every pull request, then launches it on Ubuntu and checks that it opens a window and follows a uQ theme change.
- A Flatpak for other distributions: each release gets `av-morning-star.flatpak`, built on Flathub's KDE runtime with PyQt6, yt-dlp and FFmpeg inside. CI builds it on every pull request, installs it and checks that it opens a window and follows a uQ theme change. The AUR package stays the way to install on Arch.
- uq-theme 1.2.0: inside a Flatpak the app reads uQ's theme from the host's `~/.local/state/uq`.

## [0.5.3] - 2026-12-05

### Added

- Errors, codes and ids have a Copy to clipboard icon beside them that copies exactly what they say (uQ's uq-copy kit).

## [0.5.2] - 2026-12-04

### Fixed

- `av-morning-star --version` and `--help` answer on the terminal. Without a display they used
  to abort before printing anything.

## [0.5.1] - 2026-12-04

### Fixed

- **The mouse wheel only scrolls.** Scrolling with the pointer passing over a combo box, number
  box or slider changed that setting, and over a row of tabs it switched tab. The wheel now
  scrolls the page and never changes a control (uQ's `uq-wheel` kit, pinned in `uq/native.toml`).

## [0.5.0] - 2026-12-03

### Changed

- **Qt 6.** The app runs on PyQt6 instead of PyQt5 (Qt 5 is end of life). The AUR package now
  depends on `python-pyqt6`. No visible change.

### Removed

- The AppImage build (`scripts/build-appimage.sh`): the AUR is the only install route.

## [0.4.6] - 2026-11-22

### Changed

- The uQ theme is found, size-checked and validated by uQ's shared uq-theme 1.1.0 module (`themes/uq_theme.py`, vendored unchanged and pinned in `uq/native.toml`), so it is read exactly as uQ's other apps do; like uQ, a relative `XDG_STATE_HOME` is ignored. CI checks the vendored copy with uQ's `scripts/check-uq-native.sh`.

## [0.4.5] - 2026-11-20

### Changed
- **One window per session.** Opening AV Morning Star while it is already open
  brings the open window forward instead of starting a second copy (a local
  socket in `$XDG_RUNTIME_DIR`; a socket left by a crash is taken over).

## [0.4.4] - 2026-11-20

### Changed
- Updates yt-dlp to 2026.10.26 (newer site extractors), and certifi, pyqt5-sip and soupsieve.

## [0.4.3] - 2026-11-17

### Added
- **uQ theme**: the app now reads uQ's `tokens.json` (colours and UI font) and
  follows it live when the uQ theme changes. It is the new default; View > Theme
  also offers Dark and Light, and falls back to Dark when uQ is not installed.

### Security
- Pillow 12.3.0 → 13.0.0 (critical advisories; fixes require 13.0.0). Pillow 13
  requires Python 3.11+, so 3.10 is dropped from CI and the project requirement.
  See #15.
- certifi 2026.7.22 → 2026.10.18 (critical advisory GHSA-6q48-6c7w-9gw2).

### Fixed
- **UI freeze during YouTube sign-in**: The browser cookie check now runs on a
  background thread instead of blocking the window (it can take seconds or wait
  on a keyring prompt). Closing the app waits for it like other workers.
- **RSS feeds**: Entries without an http(s) link are skipped instead of being
  listed with their id as the URL, which could only fail at download time.

## [0.4.2] - 2026-10-02

### Added
- **Lyrics**: Detect music tracks, fetch synced/plain lyrics from LRCLIB with a
  syncedlyrics fallback (Musixmatch, NetEase, Megalobiz, Genius), embed them via
  mutagen, and optionally save a `.lrc` sidecar. YouTube Music uses native subtitle tracks.
- **Source coverage**: RSS/Atom podcast feed extractor, DRM pre-flight check for
  known DRM services, and friendlier platform names in status messages.
- **Regression tests** for every bug fixed in this release (317 tests total).

### Fixed
- **Crash on fetch**: The app aborted (SIGABRT) when yt-dlp reported a fractional
  duration. Uncaught exceptions in Qt slots now show an error dialog instead of
  killing the app.
- **Non-YouTube downloads**: Every download from Odysee, RSS feeds and other
  generic sites failed with a `TypeError` (`fetch_lyrics` keyword not accepted).
- **Video enhancements** (denoise, stabilize, sharpen, audio normalize/denoise)
  never ran: yt-dlp's video convertor skips files already in the target container.
- **Audio filters** (normalize, dynamic normalization, denoise) failed the download
  when the source already used the target codec, or were silently skipped.
- **Subtitle embedding** never happened (`embedsubtitles` is a CLI-only flag).
- **Dynamic Normalization** had no effect unless EBU R128 was also ticked.
- **Lyrics embedding** always failed silently: `mutagen` was not installed.
- **Privacy**: The YouTube sign-in retry read browser cookie stores before asking
  for consent; it now asks first, as documented.
- Lyrics errors no longer mark a finished download as failed; `.lrc` sidecar lookup
  no longer matches other tracks sharing a filename prefix; LRC files with many
  header tags are detected as synced.
- Error classification: bare `429` and case-sensitive "Sign in" matching.
- Status bar no longer reports success after a cancelled or partly failed run.
- **AppImage build**: version check read the removed `constants.py`; theme
  stylesheets and the app icon were not bundled (the app crashed on launch).

### Security
- Pillow 12.2.0 → 12.3.0 (13 advisories) and yt-dlp 2026.6.9 → 2026.8.19
  (PYSEC-2026-3622).

## [0.4.1] - 2026-06-17

### Added
- **GitHub Actions CI**: Unit tests, `pip-audit`, and `ruff` on Python 3.10–3.12.
- **Dependabot**: Weekly pip and GitHub Actions update checks.
- **Persistent preferences**: Auth mode, theme, and output directory via QSettings.
- **SECURITY.md**: Responsible disclosure policy.
- **Module split**: `threads.py`, `dialogs.py`, `settings.py`, and `ui_widgets.py`.
- **124 unit tests** including settings and browser profile detection.

### Changed
- **Privacy fix**: Auto mode no longer probes cookie stores on every fetch.
- **Auth retry logic**: Replaced `cookieless_failed` with `_youtube_auth_handled` and `_auth_retry` flag.
- **Browser detection**: Firefox profiles, Chromium `Profile *`, and Opera flat `Cookies` path.
- **Odysee routing**: Uses `GenericExtractor` (removed no-op `OdyseeExtractor`).
- **Explicit constants import** in `main.py` (no wildcard).
- **Node.js requirement**: Aligned to 22+ LTS across docs and `start.sh`.
- **Workspace cleanup**: Removed `archive/`, stale meta-docs, MCP dev deps.

### Fixed
- **Opera detection regression** from profile-only Chromium scan.
- **closeEvent**: Cooperative `requestInterruption()` (never `terminate()`).
- **yt-dlp security**: Bumped to 2026.6.9 (CVE-2026-50019/50023/50574, GHSA-69qj-pvh9-c5wg).

### Removed
- **`archive/`**, stale docs, `requirements-dev.txt`, dead `get_default_browser()`, `extractors/odysee.py`.

## [0.4.0] - 2026-06-03

### Added
- Light and dark theme switching.
- Theme consistency fixes across UI components.

## [0.3.0] - 2026-02-03

### Added
- **Smart Browser Detection**: Auto-detects browsers with YouTube authentication cookies
- **Auto Mode (Default)**: Automatically selects the best browser for YouTube authentication
- **Cookieless-First Strategy**: Tries unauthenticated access first for privacy, prompts only when needed
- **User-Friendly Error Messages**: Plain-English explanations for cookie/authentication failures
- **Browser Utilities Module**: New `browser_utils.py` for browser detection and cookie management
- **Centered Banner**: Logo and title now centered in the UI for better aesthetics
- **Documentation Organization**: All guides moved to `docs/` folder with comprehensive index
- Comprehensive documentation:
  - `docs/SMART_BROWSER_DETECTION.md`: Feature guide with flowcharts and scenarios
  - `docs/SECURITY_AUDIT.md`: 8000+ word technical security review
  - `docs/SECURITY_AND_PRIVACY.md`: User-friendly security guide
  - `docs/README.md`: Complete documentation index

### Changed
- **Default Authentication**: Changed from hardcoded 'Brave' to 'Auto (Recommended)'
- **Preferences Menu**: Reorganized with Auto mode as first option
- **YouTube Extraction**: Now uses yt-dlp backend instead of InnerTube library
- **PO Token Support**: yt-dlp handles Proof of Origin token generation natively; no remote component configuration required.
- **Error Handling**: Enhanced with specific messages for browser detection failures
- **Documentation Structure**: Moved 8 documentation files to `docs/` folder
- Version number updated to 0.3.0 across all build files
- Help dialog now references `docs/` folder

### Fixed
- YouTube bot detection bypass using browser cookies
- Download thread now properly receives browser cookie parameter
- Syntax errors in error handling methods
- Banner alignment in main UI

### Technical
- Replaced InnerTube API with yt-dlp backend for YouTube
- Deno 2.6.8 JavaScript runtime support for PO token generation
- Cookie extraction from 7 major browsers (Firefox, Chrome, Brave, Edge, Chromium, Opera, Vivaldi)
- Priority-based browser selection (YouTube cookies > Available > None)
- Memory-only cookie handling (no disk storage)
- OS keyring integration for encrypted browser database access

### Security
- Comprehensive security audit completed (no vulnerabilities found)
- Read-only browser access
- User consent required before cookie usage
- HTTPS-only connections enforced
- Automatic cookie cleanup after use

### Deprecated
- OAuth2 authentication system (removed - too complex)
- Direct InnerTube API (replaced with yt-dlp)
- Hardcoded browser defaults (replaced with auto-detection)

### Documentation
- Archived old development docs to `archive/docs/`
- Archived deprecated scripts to `archive/deprecated/`
- Updated README with current feature set
- Added comprehensive security and privacy documentation

---

## [0.2.0] - 2026-02-02

### Added
- Menu bar with Tools > Preferences, About, Help
- Preferences dialog for browser authentication settings
- YouTube browser cookie authentication
- Support for multiple browsers (Firefox, Chrome, Brave, Edge, etc.)

### Changed
- Moved YouTube authentication from main UI to Preferences menu
- Improved UI organization and clarity

---

## [0.1.0] - 2026-02-01

### Added
- Initial release of AV Morning Star
- Single video download support
- Playlist/channel multi-video download with checkbox selection
- Video quality options (Best, 4K, 1440p, 1080p, 720p, 480p, 360p)
- Audio-only download in multiple formats (MP3, AAC, FLAC, Opus, M4A)
- Audio quality selection (320/256/192/128/96 kbps)
- Advanced audio processing:
  - EBU R128 loudness normalization
  - Dynamic audio normalization
  - FFT-based audio denoising
  - Thumbnail embedding for audio files
- Real-time download progress tracking
- Support for 1000+ sites via yt-dlp
- PyQt5 GUI with intuitive interface
- Modular extractor architecture:
  - `BaseExtractor`: Common interface for all platforms
  - `YouTubeExtractor`: YouTube-specific handling
  - `OdyseeExtractor`: Odysee/LBRY support
  - `GenericExtractor`: Fallback for all other sites
- Filename template builder with interactive tag selection
- Subtitle download and embedding
- AppImage packaging for portable distribution
- Virtual environment setup scripts (`start.sh`, `test.sh`)
- Comprehensive documentation

### Features
- **URL Scraping**: Automatically detects single videos vs playlists/channels
- **Multi-selection**: Select/deselect individual videos or use Select All/None
- **Progress Tracking**: Real-time progress bar with status updates
- **Format Options**: Choose between video formats or audio extraction
- **Quality Selection**: Multiple video quality presets
- **Custom Output Path**: Choose where to save downloads
- **Error Handling**: User-friendly error messages and validation
- **Keyboard Shortcuts**: Press Enter to fetch videos
- **Dual Mode**: Basic (auto-detect) and Advanced (manual settings)

### Technical
- Threading for non-blocking UI operations (QThread)
- PyQt signals/slots for thread-safe communication
- yt-dlp integration with progress hooks
- FFmpeg for media processing and audio filters
- Modular platform-specific extractors
- Icon support for better desktop integration
- Status bar updates for all operations
- FlowLayout for wrapping filename template tags

### Dependencies
- Python 3.7+
- PyQt5 == 5.15.11
- yt-dlp == 2026.3.17
- Pillow == 12.2.0
- FFmpeg (system dependency)
- Deno/Node.js 25+/QuickJS/Bun (optional, for YouTube PO tokens)
