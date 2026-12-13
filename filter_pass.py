"""Video clean-up filters (denoise, stabilize, sharpen) run in parallel across the CPU's cores.

FFmpeg's deshake filter uses one core, so one FFmpeg pass over a film ran at about half real
time while the other cores sat idle. Here the video is cut into time chunks that are filtered
and encoded side by side, then joined without another encode. Each chunk starts a few seconds
early ("pre-roll") so temporal filters settle before the frames that are kept, and the joins
match a single pass (tested frame by frame in tests/test_filter_pass.py).

Audio filters run once over the whole track (loudness normalisation needs all of it), at the
same time as the video chunks.
"""

from __future__ import annotations

import json
import math
import os
import shutil
import subprocess
import time
from typing import NamedTuple

from extractors.ffmpeg_filters import FILTER_PASS_KEY
from ffmpeg_progress import describe, parse_progress, probe_duration

SPEC_KEY = FILTER_PASS_KEY  # where build_video_opts() leaves the plan in the yt-dlp options
MIN_CHUNK_SECONDS = 60      # shorter chunks waste too much time on pre-roll
CHUNKS_PER_WORKER = 2       # more chunks than workers evens out slow scenes
MAX_WORKERS = 8             # each worker holds a decoder and an encoder in memory
MAX_WORKERS_4K = 4          # above 1440p each x264 instance needs far more memory
POLL_SECONDS = 1.0


class FilterPassCancelled(Exception):
    """Cancel was pressed while the filters ran; nothing was written."""


def cpu_count() -> int:
    try:
        return max(1, len(os.sched_getaffinity(0)))
    except (AttributeError, OSError):
        return max(1, os.cpu_count() or 1)


# Containers that FFmpeg can seek in accurately; FLV and AVI often have no index, so their
# chunks would start in the wrong place. Those run as one pass.
SEEKABLE = ('.mp4', '.m4v', '.mov', '.mkv', '.webm')


class Chunk(NamedTuple):
    first: int            # index of the first frame kept
    count: int | None     # frames kept; None for the last chunk (to the end)


def plan_chunks(duration: float, cores: int, fps: float) -> list[Chunk]:
    """Split the video into chunks of whole frames, a few per worker."""
    workers = min(cores, MAX_WORKERS)
    if workers < 2 or fps <= 0 or duration < 2 * MIN_CHUNK_SECONDS:
        return [Chunk(0, None)]
    n = max(2, min(workers * CHUNKS_PER_WORKER, int(duration // MIN_CHUNK_SECONDS)))
    cuts = [0, *(int(duration * fps * i / n) for i in range(1, n))]
    return [Chunk(f, (cuts[i + 1] - f) if i + 1 < n else None) for i, f in enumerate(cuts)]


def chunk_args(spec: dict, src: str, out: str, progress: str, chunk: Chunk,
               threads: int, fps: float = 0.0, offset: float = 0.0) -> list[str]:
    """FFmpeg arguments that filter and encode one chunk of the video.

    Decoding starts ``preroll`` seconds of whole frames early, seeking to half a frame before
    the first decoded frame (``offset`` is where the video starts in the file), so the frames
    are counted from a known one and ``trim`` keeps exactly the chunk's frames.
    """
    pre = 0
    if chunk.first and fps > 0:
        pre = min(chunk.first, math.ceil(float(spec.get('preroll') or 0) * fps))
    keep = f'trim=start_frame={pre}'
    if chunk.count is not None:
        keep += f':end_frame={pre + chunk.count}'
    vf = f"{spec['video_filters']},{keep},setpts=PTS-STARTPTS"
    seek = []
    if chunk.first:
        seek = ['-ss', f'{offset + (chunk.first - pre - 0.5) / fps:.6f}']
    return ['-nostdin', '-y', '-loglevel', 'error', '-progress', progress, '-nostats',
            *seek, '-i', 'file:' + src,
            '-map', '0:v:0', '-vf', vf, *spec['video_codec_args'],
            '-threads', str(threads), '-an', '-sn', '-dn', '-f', 'nut', 'file:' + out]


def audio_args(spec: dict, src: str, out: str) -> list[str]:
    return ['-nostdin', '-y', '-loglevel', 'error', '-i', 'file:' + src,
            '-map', '0:a', '-vn', '-sn', '-dn', '-af', spec['audio_filters'],
            *spec['audio_codec_args'], '-f', 'nut', 'file:' + out]


def join_args(list_file: str, src: str, audio: str | None, out: str) -> list[str]:
    """Join the chunks (no encode) and take everything else from the original file."""
    args = ['-nostdin', '-y', '-loglevel', 'error',
            '-f', 'concat', '-safe', '0', '-i', 'file:' + list_file, '-i', 'file:' + src]
    if audio:
        args += ['-i', 'file:' + audio]
    # The new video first, then the original's other streams except its video (a cover
    # picture is kept) and, when it was filtered, its audio.
    args += ['-map', '0:v:0', '-map', '1', '-map', '-1:V', '-map', '-1:d']
    if audio:
        args += ['-map', '-1:a', '-map', '2:a']
    args += ['-c', 'copy', '-map_metadata', '1', '-map_chapters', '1']
    ext = os.path.splitext(out)[1].lower()
    if ext in ('.mp4', '.m4v', '.mov'):
        args += ['-movflags', '+faststart']
    return [*args, 'file:' + out]


def concat_list(parts: list[str], chunks: list[Chunk], fps: float = 0.0) -> str:
    """ffconcat list; each part lasts exactly its frames, so frames stay evenly spaced.

    Without it the concat demuxer takes a part's length from its last frame and leaves a
    one-frame gap at every join.
    """
    lines = ['ffconcat version 1.0']
    for part, chunk in zip(parts, chunks):
        lines.append(f"file '{os.path.basename(part)}'")
        if chunk.count is not None and fps > 0:
            lines.append(f'duration {chunk.count / fps:.9f}')
    return '\n'.join(lines) + '\n'


def probe_video(probe: str | None, path: str) -> tuple[float, float, int]:
    """Frame rate and height of the first video stream, and how far into the file it starts."""
    if not probe:
        return 0.0, 0.0, 0
    try:
        out = subprocess.run(
            [probe, '-v', 'error', '-select_streams', 'v:0', '-show_entries',
             'stream=r_frame_rate,start_time,height:format=start_time', '-of', 'json',
             'file:' + path],
            capture_output=True, text=True, timeout=15, check=False).stdout
        data = json.loads(out or '{}')
        stream = (data.get('streams') or [{}])[0]
        num, _, den = str(stream.get('r_frame_rate', '0/1')).partition('/')
        fps = float(num) / float(den or 1)
        offset = float(stream.get('start_time') or 0) - float(
            (data.get('format') or {}).get('start_time') or 0)
        height = int(stream.get('height') or 0)
        return (fps if 0 < fps < 1000 else 0.0), max(0.0, offset), height
    except (OSError, ValueError, ZeroDivisionError, IndexError, subprocess.TimeoutExpired):
        return 0.0, 0.0, 0


def _done_seconds(paths: list[str]) -> float:
    total = 0.0
    for path in paths:
        try:
            with open(path, 'rb') as f:
                f.seek(0, os.SEEK_END)
                f.seek(max(0, f.tell() - 4096))
                done, _ = parse_progress(f.read().decode('utf-8', 'replace'))
        except OSError:
            continue
        total += done or 0.0
    return total


def _tail(path: str) -> str:
    try:
        with open(path, encoding='utf-8', errors='replace') as f:
            return f.read()[-600:].strip()
    except OSError:
        return ''


class ParallelFilterRunner:
    """Runs one file's filter pass. ``emit(text, percent)``; ``interrupted()`` means Cancel."""

    def __init__(self, ffmpeg: str, ffprobe: str | None, emit=lambda *_: None,
                 interrupted=lambda: False, cores: int | None = None):
        self.ffmpeg = ffmpeg
        self.ffprobe = ffprobe
        self.emit = emit
        self.interrupted = interrupted
        self.cores = cores or cpu_count()
        self.fps = 0.0
        self.offset = 0.0
        self.workers = self.threads = 1

    def run(self, spec: dict, path: str, duration: float = 0.0) -> None:
        """Filter ``path`` in place. Raises RuntimeError on failure, FilterPassCancelled."""
        duration = duration or probe_duration(path)
        self.fps, self.offset, height = probe_video(self.ffprobe, path)
        root, ext = os.path.splitext(path)
        cores = self.cores if ext.lower() in SEEKABLE else 1
        if height > 1440:
            cores = min(cores, MAX_WORKERS_4K)
        chunks = plan_chunks(duration, cores, self.fps)
        self.workers = min(len(chunks), cores, MAX_WORKERS)
        self.threads = max(2, self.cores // self.workers)
        work = root + '.avms-parts'
        shutil.rmtree(work, ignore_errors=True)
        os.makedirs(work)
        try:
            self._run_in(work, spec, path, ext, chunks, duration)
        finally:
            shutil.rmtree(work, ignore_errors=True)

    def _run_in(self, work, spec, path, ext, chunks, duration):
        jobs = []  # (args, log path) still to start, in order
        parts, progress = [], []
        for i, chunk in enumerate(chunks):
            part, prog = os.path.join(work, f'{i:03d}.nut'), os.path.join(work, f'{i:03d}.progress')
            parts.append(part)
            progress.append(prog)
            jobs.append((chunk_args(spec, path, part, prog, chunk, self.threads,
                                    self.fps, self.offset),
                         os.path.join(work, f'{i:03d}.log')))
        audio = None
        if spec.get('audio_filters'):
            audio = os.path.join(work, 'audio.nut')
            jobs.insert(0, (audio_args(spec, path, audio), os.path.join(work, 'audio.log')))
        self._run_jobs(jobs, self.workers + (1 if audio else 0), progress, duration)

        list_file = os.path.join(work, 'parts.ffconcat')
        with open(list_file, 'w', encoding='utf-8') as f:
            f.write(concat_list(parts, chunks, self.fps))
        self.emit('Joining the filtered parts...', 100)
        temp = f'{os.path.splitext(path)[0]}.temp{ext}'
        log = os.path.join(work, 'join.log')
        try:
            self._run_jobs([(join_args(list_file, path, audio, temp), log)], 1, [], 0)
            os.replace(temp, path)
        finally:
            if os.path.exists(temp):
                os.remove(temp)

    def _run_jobs(self, jobs, limit, progress, duration):
        running: list[tuple[subprocess.Popen, str, object]] = []
        started = time.monotonic()
        try:
            while jobs or running:
                while jobs and len(running) < limit:
                    args, log = jobs.pop(0)
                    out = open(log, 'wb')  # noqa: SIM115 — closed when the job ends
                    proc = subprocess.Popen([self.ffmpeg, *args], stdin=subprocess.DEVNULL,
                                            stdout=out, stderr=subprocess.STDOUT)
                    running.append((proc, log, out))
                time.sleep(POLL_SECONDS)
                if self.interrupted():
                    raise FilterPassCancelled()
                for item in list(running):
                    proc, log, out = item
                    if proc.poll() is None:
                        continue
                    out.close()
                    running.remove(item)
                    if proc.returncode != 0:
                        raise RuntimeError(f'FFmpeg failed: {_tail(log) or proc.returncode}')
                if progress:
                    self.emit(*describe(_done_seconds(progress), duration,
                                        time.monotonic() - started))
        finally:
            for proc, _log, out in running:
                if proc.poll() is None:
                    proc.terminate()
                    try:
                        proc.wait(timeout=5)
                    except subprocess.TimeoutExpired:
                        proc.kill()
                        proc.wait()
                out.close()


def make_postprocessor(spec: dict, emit, interrupted):
    """yt-dlp postprocessor that runs ``spec`` on the merged file (imports yt-dlp lazily)."""
    from yt_dlp.postprocessor.ffmpeg import FFmpegPostProcessor
    from yt_dlp.utils import PostProcessingError

    class ParallelFilterPP(FFmpegPostProcessor):
        def run(self, info):
            path = info['filepath']
            runner = ParallelFilterRunner(self.executable, self.probe_executable,
                                          emit, interrupted)
            emit('Applying filters...', 0)
            try:
                runner.run(spec, path, float(info.get('duration') or 0))
            except FilterPassCancelled as e:
                raise PostProcessingError('Cancelled while applying filters') from e
            except (RuntimeError, OSError) as e:
                raise PostProcessingError(str(e)) from e
            return [], info

    return ParallelFilterPP
