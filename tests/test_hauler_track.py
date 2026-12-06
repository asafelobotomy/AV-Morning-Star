"""hauler_track against a fake haulerd: registration, throttled progress, pause/resume/cancel
from hauler, untrack of an unfinished download, and silence when hauler isn't there."""

import json
import os
import socket
import sys
import tempfile
import threading
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..'))

import hauler_track
from hauler_track import HaulerTrack, RemovedInHauler, follow


class FakeHauler:
    def __init__(self, path, handoff_off=False):
        self.calls = []
        self.actions = []  # answered to successive track_update calls
        self.handoff_off = handoff_off
        self.srv = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        self.srv.bind(path)
        self.srv.listen(1)
        threading.Thread(target=self._serve, daemon=True).start()

    def _serve(self):
        conn, _ = self.srv.accept()
        f = conn.makefile('rb')
        for line in f:
            req = json.loads(line)
            self.calls.append(req)
            m = req['method']
            if m == 'track' and self.handoff_off:
                rep = {'jsonrpc': '2.0', 'id': req['id'], 'error': {'code': 3, 'message': 'off'}}
            else:
                result = {'id': -1} if m == 'track' else {}
                if m == 'track_update' and self.actions:
                    a = self.actions.pop(0)
                    if a:
                        result = {'action': a}
                rep = {'jsonrpc': '2.0', 'id': req['id'], 'result': result}
            conn.sendall(json.dumps(rep).encode() + b'\n')

    def methods(self):
        return [c['method'] for c in self.calls]


def hook(received, name='/v/Clip.webm'):
    return {'status': 'downloading', 'downloaded_bytes': received, 'total_bytes': 1000,
            'speed': 10, 'filename': name}


class TestHaulerTrack(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp()
        self.path = os.path.join(self.dir, 'h.sock')

    def test_listed_and_reported(self):
        fake = FakeHauler(self.path)
        t = HaulerTrack('https://example.org/watch?v=1', self.dir, path=self.path)
        self.assertEqual(t.id, -1)
        params = fake.calls[0]['params']
        self.assertEqual((params['source'], params['via']), ('av-morning-star', 'yt-dlp'))
        self.assertEqual(params['dir'], self.dir)
        follow(t, hook(100), lambda: False, lambda: None)
        follow(t, hook(200), lambda: False, lambda: None)  # within a second: not sent
        self.assertEqual(fake.methods(), ['track', 'track_update'])
        u = fake.calls[1]['params']
        self.assertEqual((u['state'], u['received'], u['size'], u['name']), ('running', 100, 1000, 'Clip.webm'))
        t.report('completed', force=True)
        t.close()  # finished: stays in hauler's list
        self.assertNotIn('untrack', fake.methods())

    def test_pause_then_resume_blocks_the_hook(self):
        fake = FakeHauler(self.path)
        fake.actions = ['pause', None, 'resume']
        t = HaulerTrack('u', self.dir, path=self.path)
        notes = []
        hauler_track.time.sleep = lambda s: None  # don't wait a real second
        try:
            follow(t, hook(100), lambda: False, lambda: notes.append('paused'))
        finally:
            import time as real_time
            hauler_track.time.sleep = real_time.sleep
        self.assertEqual(notes, ['paused'])
        states = [c['params']['state'] for c in fake.calls if c['method'] == 'track_update']
        self.assertEqual(states, ['running', 'paused', 'paused', 'running'])

    def test_removed_in_hauler(self):
        fake = FakeHauler(self.path)
        fake.actions = ['cancel']
        t = HaulerTrack('u', self.dir, path=self.path)
        with self.assertRaises(RemovedInHauler):
            follow(t, hook(100), lambda: False, lambda: None)

    def test_unfinished_is_untracked(self):
        fake = FakeHauler(self.path)
        t = HaulerTrack('u', self.dir, path=self.path)
        t.close()
        self.assertEqual(fake.methods(), ['track', 'untrack'])

    def test_handoff_off_and_no_hauler(self):
        FakeHauler(self.path, handoff_off=True)
        t = HaulerTrack('u', self.dir, path=self.path)
        self.assertIsNone(t.id)
        self.assertIsNone(t.report('running', 1, force=True))
        follow(t, hook(1), lambda: False, lambda: None)
        t2 = HaulerTrack('u', self.dir, path=os.path.join(self.dir, 'missing.sock'))
        self.assertIsNone(t2.id)
        t2.close()


if __name__ == '__main__':
    unittest.main()
