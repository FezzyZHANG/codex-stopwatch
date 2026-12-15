# SPDX-License-Identifier: GPL-3.0-or-later
"""Shared Codex CLI adapter for the notifier. No general-purpose command API."""

import contextlib
import json
import os
import queue
import re
import secrets
import subprocess as sp
import threading
import time
import uuid
from pathlib import Path

from protocol import home, job_id
from settings import resolve_cli

CLI_CWD = Path(__file__).resolve().parent
NO_WINDOW = getattr(sp, "CREATE_NO_WINDOW", 0)


def _environment():
    keys = (
        "HOME",
        "USERPROFILE",
        "USERNAME",
        "USER",
        "LOGNAME",
        "LANG",
        "LC_ALL",
        "TZ",
        "SYSTEMROOT",
        "WINDIR",
        "SYSTEMDRIVE",
        "COMSPEC",
        "PATHEXT",
        "PROGRAMDATA",
        "PROGRAMFILES",
        "APPDATA",
        "LOCALAPPDATA",
        "TEMP",
        "TMP",
        "TMPDIR",
    )
    env = {k: os.environ[k] for k in keys if k in os.environ}
    env["CODEX_HOME"] = str(home())
    if os.name == "nt":
        env["PATH"] = os.path.join(env["SYSTEMROOT"], "System32")
    else:
        env["PATH"] = os.defpath
    return env


def callback(key):
    job_id(key)
    return (
        f"[stopwatch:{key}] Automatic local completion event. Load the stopwatch "
        f"skill and verify with notice.py claim {key} before continuing. "
        "Follow only the original authorized task. Do not schedule another callback."
    )


class CodexCLI:
    """Bind the verified executable and one thread to a closed set of operations."""

    def __init__(self, thread, settings, pin):
        self.thread = str(uuid.UUID(thread))
        self.settings = settings
        self.executable = str(resolve_cli(pin)[1])

    def send(self, key):
        """Send a fixed callback, returning delivery metadata without command output."""
        details = {"resume_requested": True}
        try:
            r = sp.run(
                [
                    self.executable,
                    "queue",
                    "--resume",
                    "--thread",
                    self.thread,
                    "--message",
                    callback(key),
                ],
                cwd=CLI_CWD,
                env=_environment(),
                stdin=sp.DEVNULL,
                check=False,
                capture_output=True,
                timeout=self.settings["queue_timeout_seconds"],
                creationflags=NO_WINDOW,
            )
            delivery = "queued" if r.returncode == 0 else "uncertain"
            details.update(queue_exit=r.returncode, warning=bool(r.stderr))
            # Correlate the CLI's receipt with this thread before trusting its
            # queue ID or classifying a resume conflict. Never forward raw stderr.
            receipts = [line for line in r.stdout.splitlines() if line.startswith(b"Queued message ")]
            if r.returncode != 0 or len(receipts) != 1:
                return dict(delivery=delivery, **details)
            match = re.fullmatch(
                rb"Queued message ([0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}) for thread "
                + re.escape(self.thread.encode())
                + rb"\.",
                receipts[0],
            )
            if match:
                details["queue_id"] = match[1].decode()
                expected = (
                    f"Warning: message was queued, but could not resume thread {self.thread}: "
                    f"thread/resume failed: thread {self.thread} already has an active writer "
                    "(code -32600)"
                ).encode()
                lines = r.stderr.splitlines()
                if expected in lines:
                    details["active_writer"] = True
                    details["warning"] = any(line.strip() and line != expected for line in lines)
        except (OSError, sp.TimeoutExpired) as exc:
            delivery = "uncertain" if isinstance(exc, sp.TimeoutExpired) else "failed"
            details["queue_error"] = type(exc).__name__
        return dict(delivery=delivery, **details)

    @contextlib.contextmanager
    def collection(self):
        with _queue_rpc(self.executable, self.settings["rpc_timeout_seconds"]) as rpc:
            yield _PendingQueue(rpc, self.thread, self.settings["queue_page_size"])


class _PendingQueue:
    def __init__(self, rpc, thread, page_size):
        self._rpc = rpc
        self._thread = thread
        self._page_size = page_size
        self._matched = set()

    def matches(self, qid, key):
        cursor = None
        expected = {"type": "text", "text": callback(key)}
        self._matched.discard(qid)
        while True:
            page = self._rpc(
                "thread/queue/list", threadId=self._thread, limit=self._page_size, cursor=cursor
            )
            for item in page["data"]:
                if item["id"] == qid:
                    if item["input"] in ([expected], [dict(expected, text_elements=[])]):
                        self._matched.add(qid)
                        return True
                    return False
            cursor = page.get("nextCursor")
            if not cursor:
                return False

    def withdraw(self, qid):
        if qid not in self._matched:
            raise ValueError("No verified queue item")
        self._matched.remove(qid)
        reply = self._rpc("thread/queue/delete", threadId=self._thread, queuedSubmissionId=qid)
        if reply.get("deleted") is True:
            return "deleted"
        if reply.get("deleted") is False:
            return "absent"
        return "uncertain"


@contextlib.contextmanager
def _queue_rpc(executable, timeout):
    """Short-lived stdio client. Never load, resume or start a thread."""
    p = sp.Popen(
        [executable, "app-server", "--stdio"],
        env=_environment(),
        cwd=CLI_CWD,
        stdin=sp.PIPE,
        stdout=sp.PIPE,
        stderr=sp.DEVNULL,
        creationflags=NO_WINDOW,
    )
    deadline = time.monotonic() + timeout
    # Windows select() cannot wait on anonymous pipes. Bound both the line
    # size and total RPC time, including when the server stops responding.
    replies = queue.SimpleQueue()
    max_line = 16 * 1024**2

    def read_replies():
        try:
            while True:
                line = p.stdout.readline(max_line + 1)
                if len(line) > max_line or not line.endswith(b"\n"):
                    return
                replies.put(line)
        finally:
            replies.put(None)

    reader = threading.Thread(target=read_replies, daemon=True)
    reader.start()

    def rpc(method, **params):
        key = secrets.token_hex(8)
        p.stdin.write((json.dumps({"id": key, "method": method, "params": params}) + "\n").encode())
        p.stdin.flush()
        while True:
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                raise TimeoutError(method)
            try:
                line = replies.get(timeout=remaining)
            except queue.Empty:
                raise TimeoutError(method) from None
            if line is None:
                raise OSError("Invalid queue response")
            reply = json.loads(line)
            if not isinstance(reply, dict):
                raise OSError("Invalid queue response")
            if reply.get("id") == key:
                if "error" in reply:
                    raise OSError("Queue RPC unavailable: " + method)
                return reply["result"]

    try:
        rpc(
            "initialize",
            clientInfo={"name": "stopwatch", "version": "2.2.0"},
            capabilities={"experimentalApi": True},
        )
        p.stdin.write(b'{"method":"initialized","params":{}}\n')
        p.stdin.flush()
        yield rpc
    finally:
        with contextlib.suppress(BrokenPipeError):
            p.stdin.close()
        try:
            p.wait(timeout=0.5)
        except sp.TimeoutExpired:
            p.kill()
            p.wait()
        reader.join(timeout=0.5)
        if not reader.is_alive():
            p.stdout.close()
