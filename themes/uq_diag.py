# uq-diag 1.1.2
"""uQ's log format and crash records for a Python app. Vendor this file unchanged (see uQ's
native/uq-diag/README.md); it needs only the standard library.

    uq_diag.init("oysterav", VERSION)      # first thing in main()

- Python's logging goes to stderr the way every uQ program logs: under systemd each line starts
  with its syslog priority (`<4>oysterav: [OYSTERAV-003] ...`), so journald files it at the right
  level; in a terminal it reads ` WARN oysterav: [OYSTERAV-003] ...`.
- An exception nothing caught (in any thread), or a crash in a library (SIGSEGV, SIGABRT ...),
  leaves crash.json in uQ's crash folder, $XDG_STATE_HOME/uq/crashes/<program>-<time>-<pid>/. uQ
  notices it, says so in a notification and lists it on Settings > Problems with a report people
  can copy. A library's crash is written up when the app next starts, with Python's own stack.

A command-line tool whose stderr is for people calls install_crash_hooks(program, version) and
problem(program, "[OYSTERAV-003] ...") instead of init().

Start every warning and error with your app's code in brackets, and list the codes in
uq/diag/<app>.toml.
"""

from __future__ import annotations

import contextlib
import faulthandler
import json
import logging
import os
import re
import sys
import threading
import time
import traceback
from pathlib import Path
from types import TracebackType
from typing import Any

# The version of this file; check-uq-native.sh compares it with the one a repo pins.
VERSION = "1.1.2"

_CODE = re.compile(r"\[([A-Z][A-Z0-9]{0,11}-[0-9]{3})\]")
_WORDS = {3: "ERROR", 4: "WARN", 6: "INFO", 7: "DEBUG"}
# Kept open for the life of the program: faulthandler writes to it as the program dies.
_fault_file: Any = None
_installed: tuple[str, str] | None = None
# What was recorded already: an error in a timer or a paint event comes back many times a second.
_recorded: set[tuple[str, str]] = set()


def is_journal() -> bool:
    """Whether stderr is the journal stream JOURNAL_STREAM names ("device:inode"). A program whose
    stderr another one reads inherits the variable too, but not the stream: it writes for people."""
    try:
        stderr = os.fstat(2)
    except OSError:  # a closed one
        return False
    return os.environ.get("JOURNAL_STREAM") == f"{stderr.st_dev}:{stderr.st_ino}"


def code_in(message: str) -> str:
    """The first [AREA-NNN] in a message, or ""."""
    found = _CODE.search(message)
    return found.group(1) if found else ""


def priority(level: int) -> int:
    """The syslog priority journald stores for a logging level."""
    if level >= logging.ERROR:
        return 3
    if level >= logging.WARNING:
        return 4
    return 6 if level >= logging.INFO else 7


def format_line(level: int, program: str, message: str, journal: bool) -> str:
    """The line for one message: later lines are indented and keep the message's priority."""
    number = priority(level)
    head = f"<{number}>" if journal else f"{_WORDS[number]:>5} "
    follow = f"\n<{number}>  " if journal else "\n  "
    return f"{head}{program}: " + message.rstrip("\n").replace("\n", follow)


class Formatter(logging.Formatter):
    """format_line() for the logging module, with the traceback after the message."""

    def __init__(self, program: str, journal: bool | None = None) -> None:
        super().__init__("%(message)s")
        self.program = program
        self.journal = is_journal() if journal is None else journal

    def format(self, record: logging.LogRecord) -> str:
        return format_line(record.levelno, self.program, super().format(record), self.journal)


def problem(program: str, message: str, level: int = logging.WARNING) -> None:
    """Write one problem to stderr, without the logging module. A closed stderr drops it."""
    with contextlib.suppress(OSError, ValueError, AttributeError):
        sys.stderr.write(format_line(level, program, message, is_journal()) + "\n")
        sys.stderr.flush()


def crash_dir(env: dict[str, str] | None = None) -> Path:
    """$XDG_STATE_HOME/uq/crashes (only an absolute one counts), else ~/.local/state/uq/crashes."""
    get = (os.environ if env is None else env).get
    state = get("XDG_STATE_HOME") or ""
    home = Path(get("HOME") or os.path.expanduser("~"))
    base = Path(state) if os.path.isabs(state) else home / ".local/state"
    return base / "uq" / "crashes"


def _private(path: str, flags: int) -> int:
    return os.open(path, flags, 0o600)


def save_crash(record: dict[str, Any], folder: Path | None = None) -> Path:
    """Write crash.json (through a temporary file, so uQ never reads half of one)."""
    name = f"{record['program']}-{record['time']}-{record['pid']}"
    target = (folder or crash_dir()) / name
    # Only for their owner: a message or a path may say more than others should read.
    target.mkdir(mode=0o700, parents=True, exist_ok=True)
    tmp = target / ".crash.json.tmp"
    with open(tmp, "w", encoding="utf-8", errors="replace", opener=_private) as out:
        json.dump(record, out, indent=2)
        out.flush()
        os.fsync(out.fileno())
    os.replace(tmp, target / "crash.json")
    return target


def record_exception(
    program: str,
    version: str,
    error: BaseException,
    thread: str = "",
    trace: TracebackType | None = None,
) -> Path | None:
    """Save `error` as a crash and log it as [CRASH-004], uQ's code for "a program stopped on an
    internal error". For a main loop that catches everything itself; the hooks call it too. The same
    error at the same place is recorded once per run."""
    frames = traceback.extract_tb(trace or error.__traceback__)
    location = f"{frames[-1].filename}:{frames[-1].lineno}" if frames else ""
    if (type(error).__name__, location) in _recorded:
        return None
    _recorded.add((type(error).__name__, location))
    message = "".join(traceback.format_exception_only(type(error), error)).strip()
    record = {
        "program": program,
        "version": version,
        "time": int(time.time()),
        "pid": os.getpid(),
        "thread": thread or threading.current_thread().name,
        "message": message,
        "location": location,
        "backtrace": "".join(
            traceback.format_exception(type(error), error, trace or error.__traceback__)
        ),
    }
    what = f"{program} stopped on an internal error"
    try:
        saved = save_crash(record)
    except OSError as e:
        said = f"[CRASH-005] {what} ({message}); its crash record couldn't be saved: {e}"
        problem(program, said, logging.ERROR)
        return None
    problem(
        program, f"[CRASH-004] {what} at {location}: {message}; report in {saved}", logging.ERROR
    )
    return saved


def _alive(pid: int) -> bool:
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except OSError:
        return True
    return True


def _collect_faults(program: str, folder: Path) -> None:
    """Turn what faulthandler wrote as an earlier run died into a crash record."""
    for path in folder.glob(f".{program}-*.fault"):
        try:
            pid = int(path.stem.rsplit("-", 1)[1])
            if _alive(pid):
                continue
            died = int(path.stat().st_mtime)
            head, _, text = path.read_text(encoding="utf-8", errors="replace").partition("\n")
            if text.strip():
                first = text.strip().splitlines()[0]
                where = re.search(r'File "([^"]+)", line (\d+)', text)
                save_crash(
                    {
                        "program": program,
                        "version": head,
                        "time": died,
                        "pid": pid,
                        "thread": "",
                        "message": first.removeprefix("Fatal Python error: "),
                        "location": f"{where.group(1)}:{where.group(2)}" if where else "",
                        "backtrace": text,
                    },
                    folder,
                )
            path.unlink()
        except (OSError, ValueError, IndexError):
            continue


def _watch_faults(program: str, version: str) -> None:
    global _fault_file
    try:
        folder = crash_dir()
        folder.mkdir(parents=True, exist_ok=True)
        _collect_faults(program, folder)
        path = folder / f".{program}-{os.getpid()}.fault"
        # Open until the end.
        _fault_file = open(path, "w", encoding="utf-8", opener=_private)  # noqa: SIM115
        _fault_file.write(version + "\n")
        _fault_file.flush()
        faulthandler.enable(_fault_file)
    except (OSError, RuntimeError, ValueError):
        return
    import atexit

    owner = os.getpid()

    def done() -> None:
        # A forked child that exits doesn't end its parent's watch.
        if os.getpid() == owner:
            faulthandler.disable()
            with contextlib.suppress(OSError):
                path.unlink()

    atexit.register(done)


def install_crash_hooks(program: str, version: str, *, native: bool = True) -> None:
    """Record exceptions nothing caught and, with `native`, crashes in a library. Python still
    prints the traceback and exits as before. A hook that was already set still runs."""
    global _installed
    if _installed:
        return
    _installed = (program, version)
    before, before_thread = sys.excepthook, threading.excepthook

    def on_exception(
        kind: type[BaseException], error: BaseException, trace: TracebackType | None
    ) -> None:
        if issubclass(kind, Exception):  # not Ctrl+C or sys.exit()
            record_exception(program, version, error, trace=trace)
        before(kind, error, trace)

    def on_thread(args: Any) -> None:
        if args.exc_value is not None and issubclass(args.exc_type, Exception):
            name = args.thread.name if args.thread else ""
            record_exception(program, version, args.exc_value, name, args.exc_traceback)
        before_thread(args)

    sys.excepthook = on_exception
    threading.excepthook = on_thread
    if native:
        _watch_faults(program, version)


def init(program: str, version: str, level: int = logging.INFO) -> None:
    """Send logging to stderr in uQ's format and install the crash hooks. Call once, early."""
    root = logging.getLogger()
    if not any(isinstance(h.formatter, Formatter) for h in root.handlers):
        handler = logging.StreamHandler()
        handler.setFormatter(Formatter(program))
        root.addHandler(handler)
        root.setLevel(level)
    install_crash_hooks(program, version)
