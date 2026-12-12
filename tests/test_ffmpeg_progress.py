"""ffmpeg_progress: parsing FFmpeg's -progress output, the time-left text, wiring into
yt-dlp's filter pass, and Cancel stopping a running FFmpeg (real FFmpeg when installed)."""

import os
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..'))

import ffmpeg_progress
from ffmpeg_progress import (
    FfmpegProgress,
    describe,
    format_left,
    parse_progress,
    probe_duration,
    stop_ffmpeg,
)

HAVE_FFMPEG = shutil.which('ffmpeg') is not None


class ParseTests(unittest.TestCase):
    def test_last_out_time_wins(self):
        text = ('frame=10\nout_time_us=1000000\nprogress=continue\n'
                'frame=20\nout_time_us=2500000\nprogress=continue\n')
        self.assertEqual(parse_progress(text), (2.5, False))

    def test_end_and_junk(self):
        text = 'out_time_us=N/A\nout_time_us=-5\nout_time_us=3000000\nprogress=end\n'
        self.assertEqual(parse_progress(text), (3.0, True))

    def test_nothing_yet(self):
        self.assertEqual(parse_progress(''), (None, False))
        # A tail read can start mid-line.
        self.assertEqual(parse_progress('_us=12\nout_time_us=4000000'), (4.0, False))


class DescribeTests(unittest.TestCase):
    def test_format_left(self):
        self.assertEqual(format_left(20), 'under a minute left')
        self.assertEqual(format_left(4 * 60), 'about 4 min left')
        self.assertEqual(format_left(115 * 60), 'about 1 h 55 min left')
        self.assertEqual(format_left(120 * 60), 'about 2 h left')

    def test_describe_with_estimate(self):
        # 660 s of a 4690 s film after 1242 s: the case that started this (about 2 h left).
        text, percent = describe(660, 4690, 1242)
        self.assertEqual(percent, 14)
        self.assertEqual(text, 'Applying filters: 14% · about 2 h 6 min left')

    def test_no_estimate_too_early_or_without_duration(self):
        self.assertEqual(describe(1, 100, 2), ('Applying filters: 1%', 1))
        self.assertEqual(describe(10, 0, 60), ('Applying filters: 0%', 0))


class WiringTests(unittest.TestCase):
    def setUp(self):
        self.calls = []
        self.fp = FfmpegProgress(lambda t, p: self.calls.append((t, p)))
        self.addCleanup(self.fp.close)

    def test_add_args_only_with_a_filter_pass(self):
        opts = {}
        self.fp.add_args(opts)
        self.assertEqual(opts, {})
        opts = {'postprocessor_args': {'copystream': ['-af', 'x']}}
        self.fp.add_args(opts)
        self.assertEqual(opts['postprocessor_args']['copystream'],
                         ['-af', 'x', '-progress', self.fp.path, '-nostats'])

    def test_hook_reports_while_running(self):
        info = {'duration': 100}
        self.fp.hook({'status': 'started', 'postprocessor': 'Metadata', 'info_dict': info})
        self.assertEqual(self.calls, [])
        old = ffmpeg_progress.POLL_SECONDS
        ffmpeg_progress.POLL_SECONDS = 0.05
        self.addCleanup(setattr, ffmpeg_progress, 'POLL_SECONDS', old)
        self.fp.hook({'status': 'started', 'postprocessor': 'CopyStream', 'info_dict': info})
        with open(self.fp.path, 'a') as f:
            f.write('out_time_us=25000000\nprogress=continue\n')
        deadline = time.monotonic() + 3
        while time.monotonic() < deadline and ('Applying filters: 25%', 25) not in self.calls:
            time.sleep(0.02)
        self.fp.hook({'status': 'finished', 'postprocessor': 'CopyStream', 'info_dict': info})
        self.assertEqual(self.calls[0], ('Applying filters...', 0))
        self.assertIn(('Applying filters: 25%', 25), self.calls)

    def test_close_removes_file(self):
        path = self.fp.path
        self.fp.close()
        self.assertFalse(os.path.exists(path))


@unittest.skipUnless(HAVE_FFMPEG, 'ffmpeg not installed')
class RealFfmpegTests(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.dir, True)
        self.src = os.path.join(self.dir, 'clip.mp4')
        subprocess.run(
            ['ffmpeg', '-v', 'error', '-y', '-f', 'lavfi', '-i', 'testsrc2=s=320x240:r=25:d=4',
             '-f', 'lavfi', '-i', 'sine=d=4', '-c:v', 'libx264', '-preset', 'ultrafast',
             '-c:a', 'aac', '-shortest', self.src], check=True)

    def test_yt_dlp_filter_pass_reports_progress(self):
        # Other tests put a stand-in yt_dlp in sys.modules; load the real one for this test.
        stubs = {k: v for k, v in sys.modules.items() if k == 'yt_dlp' or k.startswith('yt_dlp.')}
        if stubs and not hasattr(stubs.get('yt_dlp'), '__path__'):
            def restore():
                for k in [k for k in sys.modules if k == 'yt_dlp' or k.startswith('yt_dlp.')]:
                    del sys.modules[k]
                sys.modules.update(stubs)
            for k in stubs:
                del sys.modules[k]
            self.addCleanup(restore)
        try:
            import yt_dlp
            from yt_dlp.postprocessor import FFmpegCopyStreamPP
        except ImportError:
            self.skipTest('yt-dlp not installed')

        calls = []
        fp = FfmpegProgress(lambda t, p: calls.append((t, p)))
        self.addCleanup(fp.close)
        opts = {'quiet': True, 'postprocessor_args': {
            'copystream': ['-vf', 'hqdn3d', '-c:v', 'libx264', '-preset', 'ultrafast']}}
        fp.add_args(opts)
        opts['postprocessor_hooks'] = [fp.hook]
        with yt_dlp.YoutubeDL(opts) as ydl:
            pp = FFmpegCopyStreamPP(ydl)
            ydl.add_post_processor(pp)
            ydl.post_process(self.src, {'filepath': self.src, 'duration': 4, 'ext': 'mp4',
                                        'id': 'x', 'title': 'x', '__files_to_move': {}})
        with open(fp.path) as f:
            seconds, ended = parse_progress(f.read())
        self.assertTrue(ended)
        self.assertGreater(seconds, 3)
        self.assertEqual(calls[0], ('Applying filters...', 0))

    def test_probe_duration(self):
        self.assertAlmostEqual(probe_duration(self.src), 4.0, delta=0.2)
        self.assertEqual(probe_duration(os.path.join(self.dir, 'missing.mp4')), 0.0)
        self.assertEqual(probe_duration(None), 0.0)

    def test_stop_ffmpeg_kills_our_child_and_removes_temp(self):
        progress = os.path.join(self.dir, 'p.progress')
        out = os.path.join(self.dir, 'clip.temp.mp4')
        proc = subprocess.Popen(
            ['ffmpeg', '-v', 'error', '-y', '-re', '-stream_loop', '-1', '-i', self.src,
             '-progress', progress, '-c', 'copy', '-t', '600', 'file:' + out])
        self.addCleanup(lambda: proc.poll() is None and proc.kill())
        deadline = time.monotonic() + 10
        while time.monotonic() < deadline and not os.path.exists(out):
            time.sleep(0.05)
        reaper = threading.Thread(target=proc.wait)  # yt-dlp reaps it in real use
        reaper.start()
        self.assertTrue(stop_ffmpeg(progress))
        reaper.join(timeout=10)
        self.assertIsNotNone(proc.returncode)
        self.assertFalse(os.path.exists(out))
        self.assertFalse(stop_ffmpeg(progress))


if __name__ == '__main__':
    unittest.main()
