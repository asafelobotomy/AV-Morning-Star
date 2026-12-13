"""Run downloads and their FFmpeg passes at background priority.

The download thread lowers itself to nice 10 and best-effort IO level 7 before it starts. Linux
keeps priority per thread, and every process a thread starts inherits it, so yt-dlp's FFmpeg
merges and re-encodes and our own filter pass (filter_pass.py) run at that priority too, while the
window's thread stays as it is. An unprivileged thread can't raise itself again, which is why only
the download thread (which ends with the downloads) is lowered.

scdr, uQ's priority daemon, keeps a priority a process lowered on purpose. AVMS_LOW_PRIORITY=0
turns this off.
"""

import ctypes
import os
import platform
import threading

NICE = 10
IO_LEVEL = 7  # best effort, lowest level (only bfq and iocost honour IO priority)

_IOPRIO_WHO_PROCESS = 1
_IOPRIO_CLASS_BE = 2
_IOPRIO_CLASS_SHIFT = 13
# ioprio_get / ioprio_set syscall numbers (no libc wrapper exists).
_IOPRIO_SYSCALLS = {'x86_64': (252, 251), 'aarch64': (31, 30)}


def wanted() -> bool:
    return os.environ.get('AVMS_LOW_PRIORITY') != '0'


def _ioprio(tid: int) -> None:
    numbers = _IOPRIO_SYSCALLS.get(platform.machine())
    if numbers is None:
        return
    get, set_ = numbers
    libc = ctypes.CDLL(None, use_errno=True)
    # 0: no class of its own (follows nice); leave a class someone chose alone.
    if libc.syscall(get, _IOPRIO_WHO_PROCESS, tid) == 0:
        libc.syscall(set_, _IOPRIO_WHO_PROCESS, tid,
                     (_IOPRIO_CLASS_BE << _IOPRIO_CLASS_SHIFT) | IO_LEVEL)


def lower_this_thread() -> None:
    """Lower the calling thread, never raising it. Best effort; errors are ignored."""
    if not wanted() or not hasattr(os, 'setpriority'):
        return
    tid = threading.get_native_id()
    try:
        if os.getpriority(os.PRIO_PROCESS, tid) < NICE:
            os.setpriority(os.PRIO_PROCESS, tid, NICE)
    except OSError:
        pass
    try:
        _ioprio(tid)
    except (OSError, AttributeError):
        pass
