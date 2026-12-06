"""Show AV Morning Star's downloads in hauler's list ("AV Morning Star via yt-dlp").

hauler can't fetch what yt-dlp fetches, but it lists every download on the system. Each
download registers with haulerd over its Unix socket (JSON-RPC, one JSON object per line:
``track``, ``track_update``, ``untrack``) and reports progress; the reply to an update says
what someone asked for in hauler: ``pause``, ``resume`` or ``cancel``. With no hauler running,
or hauler's "downloads from other apps" setting off, every method does nothing.
"""

from __future__ import annotations

import json
import os
import socket
import time

SOURCE = 'av-morning-star'
VIA = 'yt-dlp'
NOT_FOUND = 1


def socket_path() -> str | None:
    """``$HAULER_SOCKET``, else ``$XDG_RUNTIME_DIR/hauler/hauler.sock``."""
    env = os.environ.get('HAULER_SOCKET')
    if env:
        return env
    run = os.environ.get('XDG_RUNTIME_DIR')
    return os.path.join(run, 'hauler', 'hauler.sock') if run else None


class HaulerTrack:
    """One download as hauler lists it. ``id`` is None when hauler didn't take it."""

    def __init__(self, url: str, folder: str, name: str | None = None, path: str | None = None):
        self.id: int | None = None
        self._sock: socket.socket | None = None
        self._buf = b''
        self._next = 1
        self._finished = False
        self._last = 0.0
        self._params = {
            'source': SOURCE, 'via': VIA, 'url': url,
            'dir': os.path.abspath(folder), 'name': name,
        }
        path = path or socket_path()
        if not path:
            return
        try:
            s = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
            s.settimeout(2)
            s.connect(path)
            self._sock = s
            self._register()
        except OSError:
            self._drop()

    def _drop(self) -> None:
        if self._sock is not None:
            try:
                self._sock.close()
            except OSError:
                pass
        self._sock = None
        self.id = None

    def _call(self, method: str, params: dict):
        """The reply's result, or raises ``RuntimeError(code)`` for an error reply."""
        rid = self._next
        self._next += 1
        req = {'jsonrpc': '2.0', 'id': rid, 'method': method, 'params': params}
        self._sock.sendall(json.dumps(req).encode() + b'\n')
        while True:
            while b'\n' not in self._buf:
                chunk = self._sock.recv(65536)
                if not chunk:
                    raise OSError('haulerd closed the connection')
                self._buf += chunk
            line, self._buf = self._buf.split(b'\n', 1)
            msg = json.loads(line)
            if msg.get('id') != rid:
                continue  # an event, or an older answer
            if 'error' in msg:
                raise RuntimeError(msg['error'].get('code'))
            return msg.get('result')

    def _register(self) -> None:
        try:
            self.id = self._call('track', self._params)['id']
        except (RuntimeError, KeyError, TypeError):
            self._drop()  # hand-off off for apps, or a hauler without `track`

    def report(self, state: str, received=None, size=None, speed=None, name=None, error=None,
               force: bool = False) -> str | None:
        """Send progress (at most once a second unless ``force``); returns the action asked."""
        if self._sock is None or self.id is None:
            return None
        now = time.monotonic()
        finished = state in ('completed', 'failed')
        if not force and not finished and now - self._last < 1.0:
            return None
        self._last = now
        if name:
            self._params['name'] = name
        update = {'id': self.id, 'state': state}
        for key, value in (('received', received), ('size', size), ('speed', speed),
                           ('name', name), ('error', error)):
            if value is not None:
                update[key] = int(value) if key in ('received', 'size', 'speed') else value
        try:
            try:
                result = self._call('track_update', update)
            except RuntimeError as e:
                if e.args[0] != NOT_FOUND:
                    return None
                # haulerd restarted (or this one was removed there and the cancel already went).
                self._register()
                if self.id is None:
                    return None
                update['id'] = self.id
                result = self._call('track_update', update)
        except (OSError, ValueError, RuntimeError):
            self._drop()
            return None
        if finished:
            self._finished = True
        return (result or {}).get('action')

    def close(self) -> None:
        """Done with it: a download that never finished leaves hauler's list."""
        if self._sock is not None and self.id is not None and not self._finished:
            try:
                self._call('untrack', {'id': self.id})
            except (OSError, ValueError, RuntimeError):
                pass
        self._drop()


class RemovedInHauler(Exception):
    """Someone removed this download in hauler: skip it, carry on with the rest."""


def follow(track: HaulerTrack | None, d: dict, interrupted, paused_note) -> None:
    """From yt-dlp's progress hook: report progress, and do what hauler asks.

    A pause blocks here (so yt-dlp stops reading) until hauler says resume, the download is
    removed there (raises ``RemovedInHauler``) or ``interrupted()`` turns true.
    ``paused_note()`` is called once when the pause starts, to tell the window.
    """
    if track is None or track.id is None or d.get('status') != 'downloading':
        return
    filename = d.get('filename') or d.get('_filename')
    name = os.path.basename(filename) if filename else None
    received = d.get('downloaded_bytes')
    size = d.get('total_bytes') or d.get('total_bytes_estimate')
    action = track.report('running', received, size, d.get('speed') or 0, name)
    if action == 'cancel':
        raise RemovedInHauler()
    if action != 'pause':
        return
    paused_note()
    action = track.report('paused', received, size, 0, force=True)
    while not interrupted():
        if action == 'resume':
            track.report('running', received, size, 0, force=True)
            return
        if action == 'cancel':
            raise RemovedInHauler()
        time.sleep(1)
        action = track.report('paused', received, size, 0, force=True)
