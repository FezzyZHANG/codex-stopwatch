# SPDX-License-Identifier: GPL-3.0-or-later
"""Shared data formats and file locks. No command or queue execution."""

import contextlib
import datetime
import errno
import hashlib
import hmac
import json
import os
import re
import stat
import sys
import tempfile
import time
import uuid
from pathlib import Path

WINDOWS = os.name == "nt"
if WINDOWS:
    import msvcrt
else:
    import fcntl

PROOF_SIZE = 32
MAX_STATE = 32 * 1024


def setup():
    os.umask(0o077)
    if WINDOWS:
        sys.stdout.reconfigure(encoding="utf-8")
        sys.stderr.reconfigure(encoding="utf-8")
    raw = os.environ.get("CODEX_THREAD_ID")
    if not raw:
        raise ValueError("Use the original Codex thread. Missing CODEX_THREAD_ID.")
    return str(uuid.UUID(raw))


def now():
    return datetime.datetime.now(datetime.timezone.utc).isoformat(timespec="milliseconds")


def home():
    base = Path(os.environ.get("CODEX_HOME") or Path.home() / ".codex")
    if not base.is_absolute():
        raise ValueError("CODEX_HOME must be absolute")
    return base.resolve()


def job_id(value):
    if not re.fullmatch("[0-9a-f]{32}", value):
        raise ValueError("Expected a 32-character lowercase hexadecimal job ID")
    return value


def workspace_id(workspace):
    """Scope notification records without storing or returning a workspace path."""
    directory = os.fsencode(os.path.normcase(str(workspace)))
    return hashlib.sha256(b"stopwatch-directory-v2\0" + directory).hexdigest()


def commitment(workspace, thread, proof):
    # The runner prints this ID before it starts the command. Only the runner
    # holds the random preimage until the final state has been committed.
    directory = os.fsencode(os.path.normcase(str(workspace)))
    context = b"stopwatch-v2\0" + uuid.UUID(thread).bytes + directory + b"\0"
    return hashlib.sha256(context + proof).hexdigest()[:32]


def plain(path, *, directory=False):
    info = path.lstat()
    kind = stat.S_ISDIR if directory else stat.S_ISREG
    if (
        not kind(info.st_mode)
        or getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT
        or (not directory and info.st_nlink != 1)
    ):
        raise ValueError("Unexpected link or file type in Stopwatch storage")
    return info


def folder(base, *parts, create=False):
    for part in parts:
        base = base / part
        if create:
            base.mkdir(mode=0o700, exist_ok=True)
        plain(base, directory=True)
    return base


def acquire(handle, *, timeout=10, interval=0.01):
    """Lock byte zero on Windows, or the whole file on POSIX. Close releases it."""
    handle.seek(0)
    deadline = time.monotonic() + timeout if timeout is not None else None
    while True:
        try:
            if WINDOWS:
                msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                fcntl.flock(handle.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
            return True
        except OSError as exc:
            if exc.errno not in (errno.EAGAIN, errno.EACCES, errno.EDEADLK):
                raise
            if timeout == 0:
                return False
            if deadline is not None and time.monotonic() >= deadline:
                raise TimeoutError("Stopwatch lock unavailable") from None
            time.sleep(interval)


@contextlib.contextmanager
def read_file(path):
    """Reject links, devices and substitutions before reading untrusted bytes."""
    before = plain(path)
    flags = os.O_RDONLY | getattr(os, "O_BINARY", 0)
    flags |= getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_NONBLOCK", 0)
    with os.fdopen(os.open(path, flags), "rb", buffering=0) as f:
        info = os.fstat(f.fileno())
        if (
            not stat.S_ISREG(info.st_mode)
            or info.st_nlink != 1
            or not os.path.samestat(before, info)
        ):
            raise ValueError("Stopwatch file changed during open")
        yield f


def verify_completion(workspace, thread, key, settings):
    # This is the notifier's entire workspace input. No JSON, filenames, exit
    # statuses, command lines or instructions are accepted from the runner.
    d = folder(workspace, settings["workspace_directory"], thread, job_id(key))
    if d.resolve(strict=True) != d:
        raise ValueError("Unexpected signal directory")
    with read_file(d / "signal") as signal:
        acquire(signal, timeout=None, interval=settings["notice_poll_ms"] / 1000)
        proof = signal.read(PROOF_SIZE + 1)
        if len(proof) != PROOF_SIZE or not hmac.compare_digest(
            commitment(workspace, thread, proof), key
        ):
            raise ValueError("No valid completion proof. Notification suppressed.")


def read_state(d):
    with read_file(d / "state.json") as f:
        data = f.read(MAX_STATE + 1)
    if len(data) > MAX_STATE:
        raise ValueError("State too large")
    s = json.loads(data.decode("utf-8"))
    if not isinstance(s, dict) or s.get("id") != d.name or s.get("thread_id") != d.parent.name:
        raise ValueError("Job identity mismatch")
    return s


def write_state(d, state):
    data = (json.dumps(state, ensure_ascii=False, indent=2) + "\n").encode("utf-8")
    if len(data) > MAX_STATE:
        raise ValueError("State too large")
    tmp = None
    try:
        with tempfile.NamedTemporaryFile(dir=d, prefix=".state-", delete=False) as tmp:
            tmp.write(data)
        deadline = time.monotonic() + 1
        while True:
            try:
                os.replace(tmp.name, d / "state.json")
                return
            except PermissionError:
                if not WINDOWS or time.monotonic() >= deadline:
                    raise
                time.sleep(0.01)
    finally:
        if tmp is not None:
            Path(tmp.name).unlink(missing_ok=True)


@contextlib.contextmanager
def edit(d):
    plain(d, directory=True)
    path = d / "lock"
    try:
        handle = path.open("x+b")
    except FileExistsError:
        plain(path)
        handle = path.open("r+b")
    with handle:
        acquire(handle)
        try:
            state = read_state(d)
        except FileNotFoundError:
            state = {}
        before = state.copy()
        yield state
        if state != before:
            write_state(d, state)


def report(s):
    print(json.dumps(s, ensure_ascii=False), flush=True)
