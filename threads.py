"""Background worker threads for metadata fetching and downloads."""

import logging
import os
from pathlib import Path

import yt_dlp
from PyQt6.QtCore import QThread, pyqtSignal

from background_priority import lower_this_thread
from browser_utils import get_browsers_with_youtube_cookies
from extractors import get_extractor
from extractors.extract_errors import private_reason
from extractors.ffmpeg_filters import FILTER_PASS_KEY
from ffmpeg_progress import FfmpegProgress
from filter_pass import make_postprocessor
from hauler_track import HaulerTrack, RemovedInHauler, follow
from lyrics import embed_lyrics, fetch_lyrics, is_music_track, save_lrc_file

logger = logging.getLogger(__name__)


class URLScraperThread(QThread):
    """Thread for scraping video URLs from a page using platform-specific extractors."""

    finished = pyqtSignal(list)
    error = pyqtSignal(str)

    def __init__(self, url, cookies_from_browser=None):
        super().__init__()
        self.url = url
        self.cookies_from_browser = cookies_from_browser

    def run(self):
        try:
            if self.isInterruptionRequested():
                return

            extractor = get_extractor(
                self.url,
                cookies_from_browser=self.cookies_from_browser,
            )

            if self.isInterruptionRequested():
                return

            videos = extractor.extract_info()

            if not self.isInterruptionRequested():
                self.finished.emit(videos)

        except Exception as e:
            if not self.isInterruptionRequested():
                logger.warning("[AVMS-003] couldn't read a link: %s", private_reason(e))
                self.error.emit(f"Error scraping URL: {str(e)}")


class CookieScanThread(QThread):
    """Thread that checks browser cookie stores for a YouTube login.

    Decrypting cookie databases can take seconds (and may wait on a keyring
    prompt), so it must not run on the UI thread.  Only start this after the
    user has consented to cookie access.
    """

    finished = pyqtSignal(list)

    def run(self):
        try:
            browsers = get_browsers_with_youtube_cookies()
        except Exception:  # noqa: BLE001 — treat any failure as "none found"
            browsers = []
        if not self.isInterruptionRequested():
            self.finished.emit(browsers)


class DownloadThread(QThread):
    """Thread for downloading videos/audio using platform-specific extractors."""

    progress = pyqtSignal(str, int)
    finished = pyqtSignal(str)
    error = pyqtSignal(str)

    def __init__(
        self,
        urls,
        output_path,
        format_type,
        video_quality=None,
        audio_codec='mp3',
        audio_quality='192',
        download_subs=False,
        embed_thumbnail=False,
        normalize_audio=False,
        denoise_audio=False,
        dynamic_normalization=False,
        filename_template=None,
        cookies_from_browser=None,
        video_container='mp4',
        denoise_video=False,
        stabilize_video=False,
        sharpen_video=False,
        normalize_video_audio=False,
        denoise_video_audio=False,
        fetch_lyrics_flag=False,
        save_lrc=False,
    ):
        super().__init__()
        self.urls = urls
        self.output_path = output_path
        self.format_type = format_type
        self.video_quality = video_quality
        self.video_container = video_container
        self.audio_codec = audio_codec
        self.audio_quality = audio_quality
        self.download_subs = download_subs
        self.embed_thumbnail = embed_thumbnail
        self.normalize_audio = normalize_audio
        self.denoise_audio = denoise_audio
        self.dynamic_normalization = dynamic_normalization
        self.filename_template = filename_template or '%(title)s.%(ext)s'
        self.cookies_from_browser = cookies_from_browser
        self.denoise_video = denoise_video
        self.stabilize_video = stabilize_video
        self.sharpen_video = sharpen_video
        self.normalize_video_audio = normalize_video_audio
        self.denoise_video_audio = denoise_video_audio
        self.fetch_lyrics_flag = fetch_lyrics_flag
        self.save_lrc = save_lrc
        # This download as hauler lists it (None when hauler isn't there).
        self._hauler = None

    def progress_hook(self, d):
        if self.isInterruptionRequested():
            raise Exception("Download cancelled")
        follow(self._hauler, d, self.isInterruptionRequested,
               lambda: self.progress.emit('Paused in hauler', 0))

        if d['status'] == 'downloading':
            percent = 0

            if '_percent_str' in d:
                try:
                    percent_str = d['_percent_str'].strip().replace('%', '')
                    percent = float(percent_str)
                except (ValueError, AttributeError):
                    pass

            if percent == 0 and 'downloaded_bytes' in d and 'total_bytes' in d and d['total_bytes']:
                try:
                    percent = (d['downloaded_bytes'] / d['total_bytes']) * 100
                except (ZeroDivisionError, TypeError):
                    pass

            if percent == 0 and 'downloaded_bytes' in d and 'total_bytes_estimate' in d and d['total_bytes_estimate']:
                try:
                    percent = (d['downloaded_bytes'] / d['total_bytes_estimate']) * 100
                except (ZeroDivisionError, TypeError):
                    pass

            filename = d.get('filename', d.get('_filename', 'Downloading...'))
            if filename and len(filename) > 50:
                filename = '...' + filename[-47:]

            self.progress.emit(filename, max(0, min(100, int(percent))))

        elif d['status'] == 'finished':
            self.progress.emit('Post-processing...', 100)

    def _close_hauler(self) -> None:
        if self._hauler is not None:
            self._hauler.close()
            self._hauler = None

    def _get_filepath(self, info: dict) -> str | None:
        """Return the final post-processed file path from a yt-dlp info dict."""
        requested = info.get('requested_downloads') or []
        if requested:
            return requested[0].get('filepath')
        return info.get('filepath') or info.get('_filename')

    def _find_lrc_sidecar(self, audio_filepath: str) -> str | None:
        """Return the path of a .lrc file written alongside *audio_filepath*, if any.

        yt-dlp names subtitle files as ``{stem}.{lang}.lrc``; we scan the
        parent directory for any ``.lrc`` file whose stem starts with the
        audio file stem to handle language-code suffixes robustly.
        """
        audio_path = Path(audio_filepath)
        stem = audio_path.stem
        parent = audio_path.parent
        try:
            for candidate in parent.iterdir():
                # Exact stem or stem + '.lang' — a bare prefix match would let
                # "Song.mp3" pick up "Song 2.en.lrc".
                if candidate.suffix == '.lrc' and (
                    candidate.stem == stem or candidate.stem.startswith(stem + '.')
                ):
                    return str(candidate)
        except OSError:
            pass
        return None

    def _handle_lyrics(self, url: str, info: dict, audio_filepath: str) -> None:
        """Fetch and embed lyrics for a completed audio download."""
        if not self.fetch_lyrics_flag:
            return
        if not is_music_track(info):
            return

        synced: str | None = None
        plain: str | None = None

        # Phase 1 — use the .lrc sidecar that yt-dlp wrote for YouTube Music.
        lrc_path = self._find_lrc_sidecar(audio_filepath)
        if lrc_path:
            try:
                synced = Path(lrc_path).read_text(encoding='utf-8')
                if not self.save_lrc:
                    os.remove(lrc_path)
            except (OSError, UnicodeDecodeError):
                synced = None

        # Phase 2 — LRCLIB API for all other platforms (or as a fallback).
        if not synced and not plain:
            track = info.get('track') or info.get('title') or ''
            artist = (
                info.get('artist')
                or info.get('creator')
                or info.get('uploader')
                or ''
            )
            album = info.get('album') or ''
            duration = info.get('duration')
            synced, plain = fetch_lyrics(track, artist, album, duration)

        if not synced and not plain:
            return

        embed_lyrics(audio_filepath, synced_lrc=synced, plain_text=plain)

        if self.save_lrc and synced and not lrc_path:
            save_lrc_file(audio_filepath, synced)

    def run(self):
        # This thread and every FFmpeg it starts run at background priority; the window doesn't.
        lower_this_thread()
        # Progress and time left for the FFmpeg filter pass, which can take hours.
        filter_pass = FfmpegProgress(self.progress.emit, self.isInterruptionRequested)
        try:
            self._download_all(filter_pass)
        finally:
            filter_pass.close()

    def _download_all(self, filter_pass):
        successful = 0
        failed = 0
        removed = 0
        failed_urls = []

        for idx, url in enumerate(self.urls, 1):
            self._close_hauler()
            if self.isInterruptionRequested():
                break
            try:
                extractor = get_extractor(url, cookies_from_browser=self.cookies_from_browser)

                ydl_opts = extractor.get_download_opts(
                    self.output_path,
                    self.filename_template,
                    self.format_type,
                    self.video_quality,
                    self.audio_codec,
                    self.audio_quality,
                    self.download_subs,
                    self.embed_thumbnail,
                    self.normalize_audio,
                    self.denoise_audio,
                    self.dynamic_normalization,
                    self.video_container,
                    self.denoise_video,
                    self.stabilize_video,
                    self.sharpen_video,
                    self.normalize_video_audio,
                    self.denoise_video_audio,
                    fetch_lyrics=self.fetch_lyrics_flag,
                )

                ydl_opts['progress_hooks'] = [self.progress_hook]
                video_filters = ydl_opts.pop(FILTER_PASS_KEY, None)
                filter_pass.add_args(ydl_opts)
                ydl_opts['postprocessor_hooks'] = [filter_pass.hook]

                self.progress.emit(f'Downloading {idx}/{len(self.urls)}...', 0)

                self._hauler = HaulerTrack(url, self.output_path)
                try:
                    with yt_dlp.YoutubeDL(ydl_opts) as ydl:
                        if video_filters:
                            pp = make_postprocessor(
                                video_filters, self.progress.emit, self.isInterruptionRequested)
                            ydl.add_post_processor(pp(ydl), when='post_process')
                        info = ydl.extract_info(url, download=True)
                except yt_dlp.utils.DownloadError as e:
                    # yt-dlp wraps what the hook raised.
                    if isinstance(getattr(e, 'exc_info', [None, None])[1], RemovedInHauler):
                        raise RemovedInHauler() from e
                    raise
                self._hauler.report('completed', force=True)

                if self.format_type == 'audio' and info:
                    filepath = self._get_filepath(info)
                    if filepath:
                        self.progress.emit('Fetching lyrics...', 100)
                        try:
                            self._handle_lyrics(url, info, filepath)
                        except Exception as e:  # noqa: BLE001 — lyrics are best-effort
                            # The audio file is already complete; a lyrics
                            # failure must not count the download as failed.
                            logger.warning("[AVMS-005] couldn't add lyrics: %s", private_reason(e))

                successful += 1

            except RemovedInHauler:
                removed += 1
                self.progress.emit(f'Removed in hauler {idx}/{len(self.urls)}, continuing...', 0)
                continue
            except Exception as e:
                if self.isInterruptionRequested():
                    break
                if self._hauler is not None:
                    self._hauler.report('failed', error=str(e)[:300], force=True)
                logger.warning("[AVMS-004] a download failed: %s", private_reason(e))
                failed += 1
                failed_urls.append((url, str(e)))
                self.progress.emit(f'Failed {idx}/{len(self.urls)}, continuing...', 0)
                continue

        self._close_hauler()
        if self.isInterruptionRequested():
            self.finished.emit(
                f"Download cancelled. "
                f"{successful} completed before cancellation."
                if successful else "Download cancelled."
            )
            return

        if removed and failed == 0:
            self.finished.emit(
                f"{successful} downloaded, {removed} removed in hauler." if successful
                else "Removed in hauler."
            )
        elif failed == 0:
            self.finished.emit(f"All {successful} downloads completed successfully!")
        elif successful == 0:
            error_msg = f"All {failed} downloads failed.\n\nErrors:\n"
            for url, err in failed_urls[:3]:
                error_msg += f"- {err[:100]}...\n"
            self.error.emit(error_msg)
        else:
            message = f"Completed with mixed results:\n✓ {successful} succeeded\n✗ {failed} failed"
            if failed_urls:
                message += f"\n\nFirst error: {failed_urls[0][1][:150]}"
            self.finished.emit(message)
