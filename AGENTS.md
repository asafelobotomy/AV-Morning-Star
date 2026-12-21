# Agent notes for AV Morning Star

PyQt6 desktop app around yt-dlp: downloads video and audio, with FFmpeg post-processing. Python 3.11+, Linux only, MIT.

## Commands

- Run from source: `./start.sh` (makes `.venv`, installs the dependencies, starts the app).
- Checks, as CI runs them:
  - `ruff check .`
  - `python scripts/check_loc.py --warn 200 --fail 400` and `scripts/check-loc.sh`
  - `scripts/check-uq-native.sh`
  - `python -m unittest discover -s tests -p "test_*.py"`
- `scripts/test.sh` checks the imports, file sizes and unit tests in one go; it doesn't run ruff or the uQ kit check.

## Layout

| Path | What |
|---|---|
| `main.py` | entry point; `MediaDownloaderApp` is put together from the mixins in `app_mixins/` |
| `threads.py` | Qt threads for fetching, cookie scans and downloads |
| `extractors/` | one class per kind of source; `get_extractor()` in `__init__.py` picks it |
| `constants/` | shared strings and defaults (docs/CONSTANTS.md) |
| `lyrics/`, `themes/` | lyrics lookup and embedding; themes |
| `packaging/` | AUR, AppImage and Flatpak |

How the parts work together: docs/ARCHITECTURE.md.

## Rules

- Every source file stays at 400 lines or fewer; aim for 200.
- Browser cookies are read only with the user's consent, and the app never writes them to disk (docs/SECURITY_AND_PRIVACY.md).
- Files listed in `uq/native.toml` are copied unchanged from uQ. Never edit them here; update them from uQ.
- Tests run without a display; most replace PyQt6 and yt-dlp with stubs. Keep new tests that way.
- A new top-level `.py` file must be added to the file lists in `packaging/appimage/app.conf`, the AUR `PKGBUILD` and the Flatpak manifest, or the packages ship without it.
- Anything users will notice gets a line under `## [Unreleased]` in `CHANGELOG.md`.

## Release

1. In a pull request, set the version in `VERSION`, `pyproject.toml` and `constants/identity.py`, add a `<release>` line to `packaging/com.github.asafelobotomy.avmorningstar.appdata.xml`, and move the `[Unreleased]` notes under `## [X.Y.Z]` in `CHANGELOG.md`.
2. Merging it to `main` is the release: `tag-release.yml` tags `vX.Y.Z`, publishes the GitHub release, and builds the AppImage and Flatpak. Don't push a tag by hand.
3. Once that run succeeds, push the files from its `aur` artifact to the `av-morning-star` AUR package.
