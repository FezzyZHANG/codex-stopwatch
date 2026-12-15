#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Run one job in the current Codex sandbox. This process never calls the Codex CLI."""

import argparse
import contextlib
import datetime
import math
import os
import re
import secrets
import subprocess as sp
import sys
import threading
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from protocol import (
    PROOF_SIZE,
    acquire,
    commitment,
    edit,
    folder,
    home,
    job_id,
    now,
    plain,
    read_file,
    read_state,
    report,
    setup,
    workspace_id,
)

from settings import COMMAND_ENV, runtime_settings

if os.name == "nt":
    import windows_runtime as runtime
else:
    import posix_runtime as runtime

sys.path.pop(0)

SETTINGS, _ = runtime_settings()


def duration(s):
    m = re.fullmatch(r"(\d+(?:\.\d+)?)([smh]?)", s)
    if m:
        n = float(m[1]) * {"": 1, "s": 1, "m": 60, "h": 3600}[m[2]]
        if math.isfinite(n) and 0 < n <= 2147483647:
            return n
    raise argparse.ArgumentTypeError("Expected a positive duration such as 30s, 5m or 1h")


def workspace(thread, create=False):
    base = folder(Path.cwd().resolve(), SETTINGS["workspace_directory"], create=create)
    if create:
        ignore = base / ".gitignore"
        try:
            with ignore.open("x", encoding="ascii") as f:
                f.write("*\n")
        except FileExistsError:
            with read_file(ignore) as f:
                if f.read(8) not in (b"*", b"*\n", b"*\r\n"):
                    raise ValueError("Unexpected existing job directory ignore rules") from None
    return folder(base, thread, create=create)


def execute(d, cmd, result):
    env = {
        k: os.environ[k]
        for k in COMMAND_ENV
        if k in os.environ and k not in SETTINGS["omit_environment"]
    }
    reader = None

    def drain(fd, log):
        left = SETTINGS["log_limit_bytes"]
        with os.fdopen(fd, "rb", buffering=0) as source, log:
            while True:
                chunk = source.read(65536)
                if not chunk:
                    break
                if len(chunk) > left:
                    result["log_truncated"] = True
                if left:
                    try:
                        written = log.write(chunk[:left])
                        left -= written
                    except OSError:
                        result["log_error"] = True
                        left = 0

    try:
        with contextlib.ExitStack() as stack:
            if result["logging"]:
                log = (d / "output.log").open("xb", buffering=0)
                r, w = os.pipe()
                reader = threading.Thread(target=drain, args=(r, log), daemon=True)
                reader.start()
                output = os.fdopen(w, "wb", buffering=0)
            else:
                output = stack.enter_context(open(os.devnull, "wb"))
            with output:
                if (d / "cancel").exists():
                    return None
                poll = stack.enter_context(runtime.command(cmd, output.fileno(), env))
            while not (d / "cancel").exists():
                code = poll()
                if code is not None:
                    return code
                time.sleep(SETTINGS["command_poll_ms"] / 1000)
            return None
    finally:
        if reader:
            reader.join(timeout=2)
            if reader.is_alive():
                result["log_truncated"] = True


def wait_timer(d, seconds):
    deadline = time.monotonic() + seconds
    while not (d / "cancel").exists():
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            return 0
        time.sleep(min(remaining, SETTINGS["timer_poll_ms"] / 1000))
    return None


def start(thread, a):
    cmd = getattr(a, "argv", [])
    if a.action == "run":
        if len(cmd) < 2 or cmd[0] != "--" or not cmd[1]:
            raise ValueError("Use run [--then TEXT] [--no-log] -- PROGRAM [ARG ...]")
        cmd = cmd[1:]
    if len(a.then.encode("utf-8")) > SETTINGS["followup_limit_bytes"]:
        raise ValueError(f"Follow-up exceeds {SETTINGS['followup_limit_bytes']} UTF-8 bytes")

    proof = secrets.token_bytes(PROOF_SIZE)
    key = commitment(Path.cwd().resolve(), thread, proof)
    d = workspace(thread, create=True) / key
    d.mkdir(mode=0o700)
    started = time.monotonic()
    state = dict(
        id=key,
        thread_id=thread,
        kind=a.action,
        state="running",
        delivery="pending",
        started_at=now(),
        then=a.then,
        seconds=getattr(a, "seconds", None),
        exit_code=None,
        logging=bool(cmd) and not a.no_log and SETTINGS["log_limit_bytes"] > 0,
    )
    # No detach. A Codex background terminal keeps this foreground process
    # and its sandbox alive after exec_command returns a session ID.
    with (d / "signal").open("x+b", buffering=0) as live:
        acquire(live)
        with edit(d) as s:
            s.update(state)
        report({"id": key, "state": "started", "state_file": str(d / "state.json")})
        try:
            code = execute(d, cmd, state) if cmd else wait_timer(d, a.seconds)
            state["exit_code"] = code
            state["state"] = "succeeded" if code == 0 else "failed"
        except (KeyboardInterrupt, InterruptedError):
            state["state"] = "interrupted"
        except (OSError, ValueError, sp.SubprocessError) as exc:
            state.update(state="failed", error=type(exc).__name__)
        state.update(finished_at=now(), elapsed_s=round(time.monotonic() - started, 3))
        with edit(d) as s:
            if (d / "cancel").exists():
                state.update(state="cancelled", cancel_requested=True)
            state["delivery"] = (
                "local" if state["state"] in ("succeeded", "failed") else "suppressed"
            )
            # Never reuse arbitrary fields a child may have put in the file.
            s.clear()
            s.update(state)
        if state["delivery"] == "local":
            live.write(proof)
    report({k: state[k] for k in ("id", "state", "exit_code", "delivery")})


def receipt(thread, key):
    try:
        d = folder(home(), "stopwatch", "notices", thread, key)
        record = read_state(d)
        return record if record.get("directory") == workspace_id(Path.cwd().resolve()) else {}
    except (OSError, ValueError):
        return {}


def inspect_job(thread, key, cancel=False, detail=False, show_then=False):
    d = folder(workspace(thread), job_id(key))
    with edit(d) as s:
        if not s:
            raise ValueError("Unknown job in this thread")
        if s["state"] == "running":
            with read_file(d / "signal") as live:
                if acquire(live, timeout=0):
                    s.update(state="interrupted", delivery="suppressed")
                elif cancel and not (d / "cancel").exists():
                    (d / "cancel").touch(exist_ok=False)
                    s["cancel_requested"] = True
    if cancel and s["state"] != "running":
        raise ValueError("Already finished. Cannot retract a queued event.")
    # A workspace file cannot attest to a queue operation or a claim.
    sent = receipt(thread, key)
    if s["state"] == "running":
        started = datetime.datetime.fromisoformat(s["started_at"]).timestamp()
        s["elapsed_s"] = round(max(0, time.time() - started), 2)
        delivery = "pending"
    elif s["state"] in ("succeeded", "failed"):
        delivery = "local"
    else:
        delivery = "suppressed"
    fields = ["id", "kind", "state", "started_at", "elapsed_s", "exit_code"]
    out = {"delivery": sent.get("delivery", delivery)}
    if detail:
        fields += [
            "seconds",
            "finished_at",
            "cancel_requested",
            "error",
            "log_error",
            "log_truncated",
        ]
        for k in (
            "delivery_at",
            "queue_id",
            "queue_exit",
            "resume_requested",
            "active_writer",
            "warning",
            "queue_error",
            "claimed_at",
            "claimed_by",
            "withdrawal",
        ):
            if k in sent:
                out[k] = sent[k]
        if s.get("logging") and (d / "output.log").exists():
            plain(d / "output.log")
            s["log"] = str(d / "output.log")
            fields.append("log")
        if show_then:
            fields.append("then")
    out.update({k: s[k] for k in fields if k in s})
    report(out)


def main():
    thread = setup()
    runtime.prepare()
    p = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    sub = p.add_subparsers(dest="action", required=True)
    for name in ("after", "run"):
        q = sub.add_parser(name, allow_abbrev=False)
        q.add_argument("--then", default="")
        if name == "after":
            q.add_argument("seconds", type=duration)
        else:
            q.add_argument("--no-log", action="store_true")
            q.add_argument("argv", nargs=argparse.REMAINDER)
    q = sub.add_parser("status", allow_abbrev=False)
    q.add_argument("id", nargs="?")
    q.add_argument("--show-then", action="store_true")
    sub.add_parser("cancel").add_argument("id")
    a = p.parse_args()
    if a.action in ("after", "run"):
        start(thread, a)
    elif a.id:
        inspect_job(thread, a.id, a.action == "cancel", True, getattr(a, "show_then", False))
    elif a.show_then:
        p.error("--show-then requires a job ID")
    else:
        try:
            root = workspace(thread)
        except FileNotFoundError:
            return
        for path in sorted(
            root.glob("*/state.json"), key=lambda x: x.stat().st_mtime, reverse=True
        ):
            if re.fullmatch("[0-9a-f]{32}", path.parent.name):
                inspect_job(thread, path.parent.name)


if __name__ == "__main__":
    try:
        main()
    except (KeyError, OSError, ValueError) as exc:
        sys.exit(f"stopwatch: {exc}")
