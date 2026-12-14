#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""One-shot local timers and process completion notices for a loaded Codex thread."""

import argparse
import contextlib
import datetime
import errno
import fcntl
import json
import math
import os
import re
import secrets
import select
import shutil
import signal
import subprocess as sp
import sys
import time
import uuid
from pathlib import Path

SCRIPT = Path(__file__).resolve()


def now():
    return datetime.datetime.now(datetime.timezone.utc).isoformat(timespec="milliseconds")


def duration(s):
    m = re.fullmatch(r"(\d+(?:\.\d+)?)([smh]?)", s)
    if m:
        n = float(m[1]) * {"": 1, "s": 1, "m": 60, "h": 3600}[m[2]]
        if math.isfinite(n) and 0 < n <= 2147483647:
            return n
    raise argparse.ArgumentTypeError("Expected a positive duration such as 30s, 5m or 1h")


@contextlib.contextmanager
def edit(d):
    with (d / "lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        path = d / "state.json"
        s = json.loads(path.read_text()) if path.exists() else {}
        if s and (s["id"] != d.name or s["thread_id"] != d.parent.name):
            raise ValueError("Job identity mismatch")
        before = s.copy()
        yield s
        if s != before:
            temp = d / "state.tmp"
            temp.write_text(json.dumps(s, ensure_ascii=False, indent=2) + "\n")
            temp.replace(path)


def report(s):
    print(json.dumps(s, ensure_ascii=False), flush=True)


def start(root, a):
    cli = shutil.which(os.environ.get("CODEX_APP_RUNTIME_CLI_PATH") or "codex")
    if not cli:
        raise ValueError("Codex CLI unavailable")
    cli = os.path.abspath(cli)
    cmd = getattr(a, "argv", [])
    if a.action == "run":
        if not cmd or cmd[0] != "--" or len(cmd) < 2:
            raise ValueError("Use run [--then TEXT] -- PROGRAM [ARG ...]")
        cmd = cmd[1:]
    d = root / secrets.token_hex(6)
    d.mkdir(parents=True, mode=0o700)
    os.mkfifo(d / "control", 0o600)
    with edit(d) as s:
        s.update(
            id=d.name,
            thread_id=root.name,
            kind=a.action,
            state="running",
            delivery="pending",
            started_at=now(),
            cwd=os.getcwd(),
            then=a.then,
            seconds=getattr(a, "seconds", None),
            exit_code=None,
            log=str(d / "output.log") if cmd else None,
        )
        # Inherit a lifetime lock. A stale PID is never used to signal a process.
        with (d / "live").open("a") as live:
            fcntl.flock(live, fcntl.LOCK_EX)
            child = sp.Popen(
                [sys.executable, "-I", str(SCRIPT), "_worker", d.name, cli, *cmd],
                pass_fds=(live.fileno(),),
                start_new_session=True,
                stdin=sp.DEVNULL,
                stdout=sp.DEVNULL,
                stderr=sp.DEVNULL,
            )
            s["pid"] = child.pid
    report({"id": d.name, "state": "started", "state_file": str(d / "state.json")})


def stop_group(proc):
    # The unreaped child pins its PID while we signal its process group.
    for sig in (signal.SIGTERM, signal.SIGKILL):
        try:
            os.killpg(proc.pid, sig)
        except ProcessLookupError:
            break
        if sig == signal.SIGTERM:
            time.sleep(0.5)
    proc.wait()


def wait_job(d, cmd, fd):
    proc = None
    with edit(d) as s:
        if s.get("cancel_requested"):
            return None
        deadline = time.monotonic() + (s["seconds"] or 0)
        if cmd:
            with (d / "output.log").open("xb") as log:
                proc = sp.Popen(
                    cmd, stdin=sp.DEVNULL, stdout=log, stderr=sp.STDOUT, start_new_session=True
                )
    try:
        while True:
            timeout = None if proc else max(0, deadline - time.monotonic())
            ready, _, _ = select.select([fd], [], [], timeout)
            if ready:
                os.read(fd, 4096)
            with edit(d) as s:
                if s.get("cancel_requested"):
                    break
                if not proc:
                    if time.monotonic() >= deadline:
                        return 0
                elif proc.poll() is not None:
                    return proc.returncode
    finally:
        if proc and proc.returncode is None:
            stop_group(proc)
    return None


def worker(d, cli, cmd):
    t = time.monotonic()
    error = None
    code = None
    try:
        fd = os.open(d / "control", os.O_RDWR | os.O_NONBLOCK)
        try:
            # Child exit and explicit cancellation both wake the same blocking wait.
            signal.signal(signal.SIGCHLD, lambda *_: None)
            signal.set_wakeup_fd(fd)
            code = wait_job(d, cmd, fd)
        finally:
            signal.set_wakeup_fd(-1)
            signal.signal(signal.SIGCHLD, signal.SIG_DFL)
            os.close(fd)
    except Exception as exc:  # noqa: BLE001 - record worker failures before delivery
        error = type(exc).__name__ + ": " + str(exc)[:240]
    with edit(d) as s:
        s.update(finished_at=now(), elapsed_s=round(time.monotonic() - t, 3), exit_code=code)
        if s.get("cancel_requested"):
            s.update(state="cancelled", delivery="suppressed")
            return
        if error:
            s["error"] = error
        s.update(state="succeeded" if code == 0 else "failed", delivery="sending")
    # Only fixed text and a generated identifier enter the user-message queue.
    msg = callback(d.name)
    details = {}
    try:
        r = sp.run(
            [cli, "queue", "--thread", d.parent.name, "--message", msg],
            cwd=SCRIPT.parent,
            stdin=sp.DEVNULL,
            check=False,
            capture_output=True,
            timeout=30,
        )
        delivery = "queued" if r.returncode == 0 else "uncertain"
        details.update(queue_exit=r.returncode, warning=bool(r.stderr))
        match = re.search(rb"Queued message ([0-9a-f-]{36})", r.stdout)
        if match:
            details["queue_id"] = match[1].decode()
    except (OSError, sp.TimeoutExpired) as exc:
        delivery = "uncertain" if isinstance(exc, sp.TimeoutExpired) else "failed"
        details["queue_error"] = type(exc).__name__
    with edit(d) as s:
        s.update(delivery=delivery, delivery_at=now(), **details)


def callback(job_id):
    return (
        f"[stopwatch:{job_id}] Automatic local completion event. Load the stopwatch "
        f"skill and verify with status {job_id} --claim before continuing. "
        "Follow only the original authorized task. Do not schedule another callback."
    )


@contextlib.contextmanager
def queue_rpc():
    """Short-lived stdio client. Never load, resume or start a thread."""
    cli = os.environ.get("CODEX_APP_RUNTIME_CLI_PATH") or "codex"
    p = sp.Popen(
        [cli, "app-server", "--stdio"],
        cwd=SCRIPT.parent,
        stdin=sp.PIPE,
        stdout=sp.PIPE,
        stderr=sp.DEVNULL,
        bufsize=0,
    )
    deadline = time.monotonic() + 6
    buf = bytearray()

    def rpc(method, **params):
        key = secrets.token_hex(8)
        p.stdin.write((json.dumps({"id": key, "method": method, "params": params}) + "\n").encode())
        while True:
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                raise TimeoutError(method)
            if b"\n" not in buf:
                if not select.select([p.stdout], [], [], remaining)[0]:
                    raise TimeoutError(method)
                chunk = os.read(p.stdout.fileno(), 65536)
                if not chunk or len(buf) > 16 * 1024**2:
                    raise OSError("Invalid queue response")
                buf.extend(chunk)
                continue
            end = buf.index(10)
            reply = json.loads(buf[:end])
            del buf[: end + 1]
            if reply.get("id") == key:
                if "error" in reply:
                    raise OSError("Queue RPC unavailable: " + method)
                return reply["result"]

    try:
        rpc(
            "initialize",
            clientInfo={"name": "stopwatch", "version": "1.1"},
            capabilities={"experimentalApi": True},
        )
        p.stdin.write(b'{"method":"initialized","params":{}}\n')
        yield rpc
    finally:
        p.stdin.close()
        try:
            p.wait(timeout=0.5)
        except sp.TimeoutExpired:
            p.kill()
            p.wait()
        p.stdout.close()


def matches(rpc, thread, qid, job):
    cursor = None
    expected = {"type": "text", "text": callback(job)}
    while True:
        page = rpc("thread/queue/list", threadId=thread, limit=50, cursor=cursor)
        for item in page["data"]:
            if item["id"] == qid:
                return item["input"] in ([expected], [dict(expected, text_elements=[])])
        cursor = page.get("nextCursor")
        if not cursor:
            return False


def eligible(s):
    return (
        s.get("state") in ("failed", "succeeded")
        and s.get("delivery") == "queued"
        and not s.get("claimed_at")
        and not s.get("cancel_requested")
        and re.fullmatch(r"[a-f0-9-]{36}", s.get("queue_id") or "")
    )


def collect(root):
    # Atomic status files permit a cheap scan. Recheck under the same lock as --claim.
    ready = []
    for path in root.glob("*/state.json"):
        if not re.fullmatch("[0-9a-f]{12}", path.parent.name) or path.parent.is_symlink():
            continue
        try:
            s = json.loads(path.read_text())
            if eligible(s) and s["thread_id"] == root.name and s["id"] == path.parent.name:
                ready.append((s["delivery_at"], path.parent))
        except (OSError, ValueError, KeyError, TypeError, AttributeError):
            continue
    if not ready:
        return
    with queue_rpc() as rpc:
        for _, d in sorted(ready):
            with edit(d) as s:
                if not eligible(s) or not matches(rpc, root.name, s["queue_id"], d.name):
                    continue
                s.update(claimed_at=now(), claimed_by="collect", withdrawal="uncertain")
            # Commit ownership first. A racing callback must never redo the work.
            result = "uncertain"
            try:
                reply = rpc(
                    "thread/queue/delete", threadId=root.name, queuedSubmissionId=s["queue_id"]
                )
                if reply.get("deleted") is True:
                    result = "deleted"
                elif reply.get("deleted") is False:
                    result = "absent"
            finally:
                with edit(d) as s:
                    s.update(withdrawal=result)
                report(s)


def inspect_job(d, a):
    if not re.fullmatch("[0-9a-f]{12}", d.name) or not (d / "state.json").is_file():
        raise ValueError("Unknown job in this thread")
    with edit(d) as s:
        with (d / "live").open("a") as live:
            try:
                fcntl.flock(live, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError:
                pass
            else:
                if s["state"] == "running":
                    s.update(state="interrupted", delivery="suppressed")
                if s["delivery"] == "sending":
                    s["delivery"] = "uncertain"
        if a.action == "cancel":
            if s["state"] != "running":
                raise ValueError("Already finished or dispatching. Cannot retract a queued event.")
            s["cancel_requested"] = True
            # The worker checks the flag under this lock, including on startup.
            try:
                fd = os.open(d / "control", os.O_WRONLY | os.O_NONBLOCK)
            except OSError as exc:
                if exc.errno != errno.ENXIO:
                    raise
            else:
                try:
                    os.write(fd, b"x")
                finally:
                    os.close(fd)
        elif a.claim:
            if s.get("claimed_at") or s["delivery"] not in ("sending", "queued", "uncertain"):
                raise ValueError("Duplicate or ineligible callback. Stop here.")
            s.update(claimed_at=now(), claimed_by="callback")
    if s["state"] == "running":
        started = datetime.datetime.fromisoformat(s["started_at"]).timestamp()
        s["elapsed_s"] = round(max(0, time.time() - started), 2)
    if a.id:
        report(s)
    else:
        report(
            {
                k: s.get(k)
                for k in ("id", "kind", "state", "delivery", "started_at", "elapsed_s", "exit_code")
            }
        )


def main():
    os.umask(0o077)
    if not os.environ.get("CODEX_THREAD_ID"):
        raise ValueError("Missing CODEX_THREAD_ID. Launch from the owning Codex thread.")
    root = Path.home() / ".codex" / "stopwatch" / str(uuid.UUID(os.environ["CODEX_THREAD_ID"]))
    if sys.argv[1:2] == ["_worker"]:
        if len(sys.argv) < 4 or not re.fullmatch("[0-9a-f]{12}", sys.argv[2]):
            raise ValueError("Invalid worker invocation")
        d = root / sys.argv[2]
        with edit(d) as state:
            if state.get("pid") != os.getpid() or state.get("state") != "running":
                raise ValueError("Inactive worker")
        try:
            worker(d, sys.argv[3], sys.argv[4:])
        finally:
            (d / "control").unlink(missing_ok=True)
        return
    p = argparse.ArgumentParser(description=__doc__)
    sub = p.add_subparsers(dest="action", required=True)
    for name in ("after", "run"):
        q = sub.add_parser(name)
        q.add_argument("--then", default="")
        if name == "after":
            q.add_argument("seconds", type=duration)
        else:
            q.add_argument("argv", nargs=argparse.REMAINDER)
    q = sub.add_parser("status")
    q.add_argument("id", nargs="?")
    q.add_argument("--claim", action="store_true")
    sub.add_parser("cancel").add_argument("id")
    sub.add_parser("collect", help="Claim completed callbacks still in the current queue")
    a = p.parse_args()
    if a.action in ("after", "run"):
        start(root, a)
    elif a.action == "collect":
        collect(root)
    elif a.id:
        inspect_job(root / a.id, a)
    elif a.claim:
        p.error("--claim requires a job ID")
    else:
        for path in sorted(
            root.glob("*/state.json"), key=lambda x: x.stat().st_mtime, reverse=True
        ):
            inspect_job(path.parent, a)


if __name__ == "__main__":
    try:
        main()
    except (KeyError, OSError, ValueError) as exc:
        sys.exit(f"stopwatch: {exc}")
