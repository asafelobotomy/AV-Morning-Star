"""filter_pass: chunk planning, FFmpeg arguments, and real parallel runs that must match a
single FFmpeg pass frame for frame (real FFmpeg when installed)."""

import os
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..'))

import filter_pass
from extractors.ffmpeg_filters import FILTER_PASS_KEY
from extractors.ytdlp_format_opts import build_video_opts
from filter_pass import (
    Chunk,
    FilterPassCancelled,
    ParallelFilterRunner,
    chunk_args,
    concat_list,
    join_args,
    plan_chunks,
)

FFMPEG = shutil.which('ffmpeg')
FFPROBE = shutil.which('ffprobe')


class PlanTests(unittest.TestCase):
    def test_one_chunk_when_short_single_core_or_unknown_rate(self):
        self.assertEqual(plan_chunks(100, 8, 30), [Chunk(0, None)])
        self.assertEqual(plan_chunks(4690, 1, 30), [Chunk(0, None)])
        self.assertEqual(plan_chunks(4690, 8, 0), [Chunk(0, None)])

    def test_film_on_eight_cores(self):
        chunks = plan_chunks(4690, 8, 24)
        self.assertEqual(len(chunks), 16)  # two per worker
        self.assertEqual(chunks[0].first, 0)
        self.assertIsNone(chunks[-1].count)
        for a, b in zip(chunks, chunks[1:]):
            self.assertEqual(a.first + a.count, b.first)  # no frame lost or kept twice

    def test_chunks_never_shorter_than_the_minimum(self):
        chunks = plan_chunks(300, 16, 30)
        self.assertEqual(len(chunks), 5)
        self.assertTrue(all(c.count >= 60 * 30 for c in chunks[:-1]))


class ArgsTests(unittest.TestCase):
    spec = {'video_filters': 'hqdn3d,deshake', 'audio_filters': 'loudnorm',
            'video_codec_args': ['-c:v', 'libx264'], 'audio_codec_args': ['-c:a', 'aac'],
            'preroll': 8.0}

    def test_first_chunk_does_not_seek(self):
        args = chunk_args(self.spec, '/v.mp4', '/0.nut', '/0.p', Chunk(0, 900), 2, 30)
        self.assertNotIn('-ss', args)
        self.assertEqual(args[args.index('-vf') + 1],
                         'hqdn3d,deshake,trim=start_frame=0:end_frame=900,setpts=PTS-STARTPTS')

    def test_later_chunk_seeks_half_a_frame_before_its_preroll(self):
        args = chunk_args(self.spec, '/v.mp4', '/1.nut', '/1.p', Chunk(900, None), 2, 30, 0.1)
        # 8 s at 30 fps = 240 frames early; half a frame before frame 660, plus the offset.
        self.assertEqual(args[args.index('-ss') + 1], f'{0.1 + 659.5 / 30:.6f}')
        self.assertIn('trim=start_frame=240,', args[args.index('-vf') + 1])
        self.assertNotIn('end_frame', args[args.index('-vf') + 1])
        self.assertEqual(args[-1], 'file:/1.nut')

    def test_preroll_stops_at_the_start(self):
        args = chunk_args(self.spec, '/v.mp4', '/1.nut', '/1.p', Chunk(30, 30), 2, 30)
        self.assertEqual(args[args.index('-ss') + 1], f'{-0.5 / 30:.6f}')
        self.assertIn('trim=start_frame=30:end_frame=60,', args[args.index('-vf') + 1])

    def test_concat_list_gives_exact_lengths(self):
        text = concat_list(['/w/000.nut', '/w/001.nut'], [Chunk(0, 900), Chunk(900, None)], 30)
        self.assertEqual(text, "ffconcat version 1.0\nfile '000.nut'\nduration 30.000000000\n"
                               "file '001.nut'\n")

    def test_join_keeps_other_streams_and_replaces_filtered_audio(self):
        args = join_args('/w/l', '/v.mp4', '/w/a.nut', '/v.temp.mp4')
        self.assertEqual(args[args.index('-map'):args.index('-c')],
                         ['-map', '0:v:0', '-map', '1', '-map', '-1:V', '-map', '-1:d',
                          '-map', '-1:a', '-map', '2:a'])
        self.assertIn('+faststart', args)
        args = join_args('/w/l', '/v.mkv', None, '/v.temp.mkv')
        self.assertNotIn('2:a', args)
        self.assertNotIn('-movflags', args)


class OptsTests(unittest.TestCase):
    def test_video_filters_hand_a_plan_to_the_download_thread(self):
        opts = build_video_opts('1080p', stabilize_video=True, normalize_video_audio=True)
        spec = opts[FILTER_PASS_KEY]
        self.assertEqual(spec['video_filters'], 'deshake')
        self.assertIn('loudnorm', spec['audio_filters'])
        self.assertEqual(spec['preroll'], 8.0)
        self.assertNotIn('postprocessor_args', opts)
        self.assertFalse(opts['postprocessors'])

    def test_audio_only_filters_keep_the_copystream_pass(self):
        opts = build_video_opts('1080p', normalize_video_audio=True)
        self.assertNotIn(FILTER_PASS_KEY, opts)
        self.assertEqual([p['key'] for p in opts['postprocessors']], ['FFmpegCopyStream'])


def _make_clip(path, seconds, extra=()):
    subprocess.run(
        [FFMPEG, '-v', 'error', '-y', '-f', 'lavfi', '-i',
         f'testsrc2=s=320x180:r=25:d={seconds},noise=alls=6:allf=t',
         '-f', 'lavfi', '-i', f'sine=d={seconds}', *extra, '-c:v', 'libx264',
         '-preset', 'ultrafast', '-pix_fmt', 'yuv420p', '-c:a', 'aac', '-t', str(seconds), path],
        check=True)


def _frame_times(path):
    out = subprocess.run([FFPROBE, '-v', 'error', '-select_streams', 'v', '-show_entries',
                          'frame=pts_time', '-of', 'csv=p=0', path],
                         capture_output=True, text=True, check=True).stdout
    return [float(x.strip(',')) for x in out.split()]


def _frame_hashes(path):
    out = subprocess.run([FFMPEG, '-v', 'error', '-i', path, '-map', '0:v', '-f', 'framemd5',
                          '-'], capture_output=True, text=True, check=True).stdout
    return [line.rsplit(',', 1)[1].strip() for line in out.splitlines()
            if line and not line.startswith('#')]


@unittest.skipUnless(FFMPEG and FFPROBE, 'ffmpeg not installed')
class RealRunTests(unittest.TestCase):
    # unsharp looks at one frame only, so a parallel run must give the very same frames as one
    # pass. (hqdn3d and deshake carry state from frame to frame; their joins are close, not
    # bit-exact: 40+ dB PSNR against one pass with an 8 s pre-roll in the 2026-12-13 tests.)
    spec = {'video_filters': 'unsharp=5:5:0.8:5:5:0.4',
            'audio_filters': 'volume=0.5',
            'video_codec_args': ['-c:v', 'libx264', '-preset', 'ultrafast', '-qp', '0'],
            'audio_codec_args': ['-c:a', 'aac'], 'preroll': 1.0}

    def setUp(self):
        self.dir = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.dir, True)
        old = filter_pass.MIN_CHUNK_SECONDS
        filter_pass.MIN_CHUNK_SECONDS = 2
        self.addCleanup(setattr, filter_pass, 'MIN_CHUNK_SECONDS', old)

    def test_parallel_matches_one_pass_frame_for_frame(self):
        src = os.path.join(self.dir, 'clip.mp4')
        _make_clip(src, 8)
        one = os.path.join(self.dir, 'one.mp4')
        subprocess.run([FFMPEG, '-v', 'error', '-i', src, '-vf', self.spec['video_filters'],
                        *self.spec['video_codec_args'], '-an', one], check=True)
        calls = []
        ParallelFilterRunner(FFMPEG, FFPROBE, lambda t, p: calls.append(t), cores=4).run(
            self.spec, src)
        self.assertEqual(len(_frame_hashes(src)), 200)
        self.assertEqual(_frame_hashes(src), _frame_hashes(one))
        times = _frame_times(src)
        self.assertTrue(all(abs(b - a - 0.04) < 0.002 for a, b in zip(times, times[1:])))
        self.assertIn('Joining the filtered parts...', calls)
        self.assertFalse(os.path.exists(os.path.join(self.dir, 'clip.avms-parts')))

    def test_subtitles_and_title_survive(self):
        srt = os.path.join(self.dir, 's.srt')
        with open(srt, 'w') as f:
            f.write('1\n00:00:01,000 --> 00:00:02,000\nhello\n')
        src = os.path.join(self.dir, 'clip.mkv')
        _make_clip(src, 5, ['-i', srt, '-map', '0', '-map', '1', '-map', '2',
                            '-c:s', 'srt', '-metadata', 'title=T'])
        ParallelFilterRunner(FFMPEG, FFPROBE, cores=2).run(self.spec, src)
        out = subprocess.run([FFPROBE, '-v', 'error', '-show_entries',
                              'stream=codec_type:format_tags=title', '-of', 'csv=p=0', src],
                             capture_output=True, text=True, check=True).stdout.split()
        self.assertEqual(out, ['video', 'subtitle', 'audio', 'T'])
        self.assertEqual(len(_frame_times(src)), 125)

    def test_cancel_stops_ffmpeg_and_leaves_the_file(self):
        src = os.path.join(self.dir, 'clip.mp4')
        _make_clip(src, 60)
        size = os.path.getsize(src)
        spec = dict(self.spec, video_filters='deshake,' + self.spec['video_filters'])
        # Cancel at the first check, a tenth of a second after the chunks start: a timer raced
        # fast CI runners, which finished the whole clip before it fired.
        stop = threading.Event()
        stop.set()
        old = filter_pass.POLL_SECONDS
        filter_pass.POLL_SECONDS = 0.1
        self.addCleanup(setattr, filter_pass, 'POLL_SECONDS', old)
        started = time.monotonic()
        with self.assertRaises(FilterPassCancelled):
            ParallelFilterRunner(FFMPEG, FFPROBE, interrupted=stop.is_set, cores=2).run(spec, src)
        self.assertLess(time.monotonic() - started, 10)
        self.assertEqual(os.path.getsize(src), size)
        self.assertEqual(sorted(os.listdir(self.dir)), ['clip.mp4'])


if __name__ == '__main__':
    unittest.main()
