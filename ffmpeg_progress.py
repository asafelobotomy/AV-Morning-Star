"""Progress and time left for the long FFmpeg clean-up pass (filters that re-encode).

yt-dlp runs FFmpeg's in-place pass (its ``CopyStream`` postprocessor) without reporting any
progress, so a re-encode of a long video used to sit at "Post-processing... 100%" for hours.
We add ``-progress FILE`` to that pass and, while it runs, read FFmpeg's ``out_time_us`` from
the file once a second and turn it into a percentage and an estimate of the time left.
"""

from __future__ import annotations

import os
import shutil
import signal
import subprocess
import tempfile
import threading
import time

# yt-dlp's pp_key() for FFmpegCopyStreamPP, and its key in ``postprocessor_args``.
PP_KEY = 'CopyStream'
ARGS_KEY = 'copystream'
POLL_SECONDS = 1.0
TAIL_BYTES = 4096


def parse_progress(text: str) -> tuple[float | None, bool]:
    """Last ``out_time_us`` in seconds (None when not known yet) and whether FFmpeg ended."""
    seconds = None
    ended = False
    for line in text.splitlines():
        key, _, value = line.partition('=')
        if key == 'out_time_us':
            try:
                us = int(value)
            except ValueError:
                continue
            if us >= 0:
                seconds = us / 1_000_000
        elif key == 'progress':
            ended = value.strip() == 'end'
    return seconds, ended


def probe_duration(path: str | None) -> float:
    """Length of a media file in seconds via ffprobe (0 when unknown).

    Sites without a duration in their metadata (a direct link to a file) still get a percentage.
    """
    probe = shutil.which('ffprobe')
    if not path or not probe:
        return 0.0
    try:
        out = subprocess.run(
            [probe, '-v', 'error', '-show_entries', 'format=duration', '-of', 'csv=p=0',
             'file:' + path], capture_output=True, text=True, timeout=15, check=False).stdout
        return max(0.0, float(out.strip()))
    except (OSError, ValueError, subprocess.TimeoutExpired):
        return 0.0


def format_left(seconds: float) -> str:
    """'about 1 h 55 min left', 'about 4 min left', 'under a minute left'."""
    minutes = int(round(seconds / 60))
    if minutes < 1:
        return 'under a minute left'
    hours, minutes = divmod(minutes, 60)
    if hours:
        return f'about {hours} h {minutes} min left' if minutes else f'about {hours} h left'
    return f'about {minutes} min left'


def describe(done: float, duration: float, elapsed: float) -> tuple[str, int]:
    """Status text and percent for ``done`` of ``duration`` seconds after ``elapsed`` seconds."""
    percent = max(0, min(100, int(done * 100 / duration))) if duration > 0 else 0
    text = f'Applying filters: {percent}%'
    # Wait for some real progress before guessing; early guesses swing wildly.
    if duration > 0 and done > 0 and elapsed >= 5:
        rate = done / elapsed  # seconds of video per second of wall time
        text += f' · {format_left((duration - done) / rate)}'
    return text, percent


class FfmpegProgress:
    """Watches one download's FFmpeg filter pass; ``hook`` goes in ``postprocessor_hooks``.

    ``emit(text, percent)`` is called from a helper thread about once a second. When
    ``interrupted()`` turns true mid-pass, FFmpeg is stopped and its half-written file removed,
    so Cancel works during a long re-encode instead of waiting for it to end.
    """

    def __init__(self, emit, interrupted=lambda: False):
        self._emit = emit
        self._interrupted = interrupted
        fd, self.path = tempfile.mkstemp(prefix='avms-ffmpeg-', suffix='.progress')
        os.close(fd)
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None

    def add_args(self, ydl_opts: dict) -> None:
        """Make the filter pass (when there is one) write progress to our file."""
        pp_args = ydl_opts.get('postprocessor_args')
        if isinstance(pp_args, dict) and ARGS_KEY in pp_args:
            pp_args[ARGS_KEY] = [*pp_args[ARGS_KEY], '-progress', self.path, '-nostats']

    def hook(self, d: dict) -> None:
        if d.get('postprocessor') != PP_KEY:
            return
        if d.get('status') == 'started':
            info = d.get('info_dict') or {}
            duration = info.get('duration') or probe_duration(info.get('filepath'))
            self._start(float(duration or 0))
        elif d.get('status') == 'finished':
            self._finish()

    def _start(self, duration: float) -> None:
        self._finish()
        try:
            with open(self.path, 'w'):
                pass  # FFmpeg appends to it; start from empty for each pass
        except OSError:
            return
        self._stop.clear()
        self._emit('Applying filters...', 0)
        self._thread = threading.Thread(
            target=self._watch, args=(duration, time.monotonic()), daemon=True)
        self._thread.start()

    def _read_tail(self) -> str:
        try:
            with open(self.path, 'rb') as f:
                f.seek(0, os.SEEK_END)
                f.seek(max(0, f.tell() - TAIL_BYTES))
                return f.read().decode('utf-8', 'replace')
        except OSError:
            return ''

    def _watch(self, duration: float, started: float) -> None:
        while not self._stop.wait(POLL_SECONDS):
            if self._interrupted():
                stop_ffmpeg(self.path)
                return
            done, ended = parse_progress(self._read_tail())
            if done is not None:
                self._emit(*describe(done, duration, time.monotonic() - started))
            if ended:
                return

    def _finish(self) -> None:
        self._stop.set()
        if self._thread is not None:
            self._thread.join(timeout=2)
            self._thread = None

    def close(self) -> None:
        self._finish()
        try:
            os.remove(self.path)
        except OSError:
            pass


def _ffmpeg_using(progress_path: str) -> tuple[int, list[str]] | None:
    """Our FFmpeg child that writes to ``progress_path``: its pid and arguments."""
    me = str(os.getpid())
    try:
        pids = [p for p in os.listdir('/proc') if p.isdigit()]
    except OSError:
        return None
    for pid in pids:
        try:
            with open(f'/proc/{pid}/stat', 'rb') as f:
                ppid = f.read().rsplit(b')', 1)[1].split()[1].decode()
            if ppid != me:
                continue
            with open(f'/proc/{pid}/cmdline', 'rb') as f:
                args = [a.decode('utf-8', 'surrogateescape') for a in f.read().split(b'\0') if a]
        except (OSError, IndexError):
            continue
        if progress_path in args:
            return int(pid), args
    return None


def stop_ffmpeg(progress_path: str) -> bool:
    """Stop the FFmpeg pass writing to ``progress_path`` and remove its unfinished output."""
    found = _ffmpeg_using(progress_path)
    if found is None:
        return False
    pid, args = found
    try:
        os.kill(pid, signal.SIGTERM)
    except OSError:
        return False
    out = args[-1].removeprefix('file:') if args else ''
    # yt-dlp writes the pass to "<name>.temp.<ext>" and only then replaces the original.
    if '.temp.' in os.path.basename(out):
        for _ in range(50):  # let FFmpeg exit before removing what it wrote
            if not os.path.exists(f'/proc/{pid}'):
                break
            time.sleep(0.1)
        try:
            os.remove(out)
        except OSError:
            pass
    return True
