#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""One-shot host notification only. Invoke the installed script with python -I -S -B."""

import os
import re
import sys
from pathlib import Path

# No workspace import path, Python startup hooks or project-local configuration.
if not sys.flags.isolated or not sys.flags.no_site:
    sys.exit("notice: use Python -I -S -B with the trusted installed notice.py")
SCRIPT = Path(__file__).resolve()
WORKSPACE = Path.cwd().resolve()
BASE = Path(os.environ.get("CODEX_HOME") or Path.home() / ".codex")
if not BASE.is_absolute() or BASE.resolve() / "skills/stopwatch/scripts/notice.py" != SCRIPT:
    sys.exit("notice: use the installed user skill")
if BASE.resolve() == WORKSPACE or WORKSPACE in BASE.resolve().parents:
    sys.exit("notice: Codex home must be outside the job workspace")
# Import only from the trusted install. A sandbox may read these files
# without having permission to make this directory its working directory.
# The CLI adapter explicitly sets a trusted cwd for each subprocess.
sys.path.insert(0, str(SCRIPT.parent))
from protocol import (  # noqa: E402
    edit,
    folder,
    home,
    job_id,
    now,
    read_state,
    report,
    setup,
    verify_completion,
    workspace_id,
)

from codex_cli import CodexCLI  # noqa: E402
from settings import runtime_settings  # noqa: E402

sys.path.pop(0)

SETTINGS, CLI_PIN = runtime_settings()
DIRECTORY = workspace_id(WORKSPACE)


def public(s):
    report(
        {
            k: s[k]
            for k in (
                "id",
                "delivery",
                "claimed_by",
                "withdrawal",
                "queue_exit",
                "queue_error",
                "resume_requested",
                "active_writer",
                "warning",
            )
            if k in s
        }
    )


def wait_and_send(thread, key):
    verify_completion(WORKSPACE, thread, key, SETTINGS)
    # A package can update during a long wait. Recheck the selected binary
    # (including any user pin) at dispatch time, after the proof is available.
    cli = CodexCLI(thread, SETTINGS, CLI_PIN)
    # Private state is created only after verification. Commit ownership before
    # invoking the CLI. A crash or timeout must never trigger an implicit retry.
    d = folder(home(), "stopwatch", "notices", thread, key, create=True)
    with edit(d) as s:
        if s:
            raise ValueError("Notification already attempted")
        s.update(
            id=key, thread_id=thread, directory=DIRECTORY, delivery="sending", verified_at=now()
        )
    details = cli.send(key)
    with edit(d) as s:
        s.update(delivery_at=now(), **details)
    public(s)
    return 0 if s["delivery"] == "queued" else 1


def eligible(s):
    return (
        s.get("directory") == DIRECTORY
        and s.get("verified_at")
        and s.get("delivery") == "queued"
        and not s.get("claimed_at")
        and not s.get("collect_skipped_at")
        and re.fullmatch(r"[a-f0-9-]{36}", s.get("queue_id") or "")
    )


def claim(thread, key):
    d = folder(home(), "stopwatch", "notices", thread, key)
    with edit(d) as s:
        if (
            s.get("directory") != DIRECTORY
            or not s.get("verified_at")
            or s.get("claimed_at")
            or s.get("delivery") not in ("sending", "queued", "uncertain")
        ):
            raise ValueError("Duplicate or ineligible callback")
        s.update(claimed_at=now(), claimed_by="callback")
    public(s)


def collect(thread, selected=None):
    try:
        root = folder(home(), "stopwatch", "notices", thread)
    except FileNotFoundError:
        return
    ready = []
    candidates = (
        (p.parent.name for p in root.glob("*/state.json")) if selected is None else selected
    )
    for key in candidates:
        try:
            d = folder(root, job_id(key))
            s = read_state(d)
            if eligible(s):
                ready.append((s["delivery_at"], d))
        except (OSError, ValueError, KeyError, TypeError):
            continue
    if not ready:
        return
    if selected is None:
        report({"pending": len(ready), "ids": [d.name for _, d in sorted(ready)]})
        return
    with CodexCLI(thread, SETTINGS, CLI_PIN).collection() as pending_queue:
        for _, d in sorted(ready):
            with edit(d) as s:
                if not eligible(s):
                    continue
                if not pending_queue.matches(s["queue_id"], d.name):
                    # A missing or edited callback stays unclaimed. Avoid asking
                    # for host queue access again at every Watch checkpoint.
                    s["collect_skipped_at"] = now()
                    continue
                s.update(claimed_at=now(), claimed_by="collect", withdrawal="uncertain")
            result = "uncertain"
            try:
                result = pending_queue.withdraw(s["queue_id"])
            finally:
                with edit(d) as s:
                    s.update(withdrawal=result)
                public(s)


def main(args):
    thread = setup()
    if len(args) == 2 and args[0] in ("wait", "claim"):
        key = job_id(args[1])
        if args[0] == "wait":
            return wait_and_send(thread, key)
        claim(thread, key)
    elif args == ["pending"]:
        collect(thread)
    elif len(args) >= 2 and args[0] == "collect":
        collect(thread, {job_id(key) for key in args[1:]})
    else:
        raise ValueError("Expected wait ID, claim ID, pending or collect ID [ID ...]")


if __name__ == "__main__":
    try:
        sys.exit(main(sys.argv[1:]))
    except (KeyError, OSError, ValueError, TypeError) as exc:
        sys.exit(f"notice: {exc}")
