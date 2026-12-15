# SPDX-License-Identifier: GPL-3.0-or-later
"""Mock the final CLI call in an isolated test process. Never contact a real chat."""

import json
import os
import subprocess
import sys
from pathlib import Path

home = Path(os.environ["CODEX_HOME"])
sys.path.insert(0, str(home / "skills/stopwatch/scripts"))
import notice  # noqa: E402
import codex_cli  # noqa: E402


def queue_call(argv, **kwargs):
    thread = os.environ["CODEX_THREAD_ID"]
    assert argv[:6] == ["mock-cli", "queue", "--resume", "--thread", thread, "--message"]
    assert len(argv) == 7 and argv[6] == codex_cli.callback(sys.argv[2])
    assert kwargs["cwd"] == home / "skills/stopwatch/scripts"
    assert kwargs["env"]["CODEX_HOME"] == str(home)
    for k in ("TEST_PRIVATE", "OPENAI_API_KEY", "CODEX_THREAD_ID", "PYTHONPATH", "NODE_OPTIONS"):
        assert k not in kwargs["env"]
    with (home / "events").open("a", encoding="utf-8") as f:
        print(json.dumps(argv), file=f)
    if os.environ.get("QUEUE_ERROR") == "timeout":
        raise subprocess.TimeoutExpired(argv, kwargs["timeout"])
    if os.environ.get("QUEUE_ERROR") == "spawn":
        raise FileNotFoundError("mock-cli")
    receipt = f"Queued message 00000000-0000-0000-0000-000000000000 for thread {thread}."
    return subprocess.CompletedProcess(
        argv,
        int(os.environ.get("FAIL", 0)),
        os.environ.get("QUEUE_STDOUT", receipt).encode(),
        os.environ.get("QUEUE_STDERR", "").encode(),
    )


codex_cli.resolve_cli = lambda pin: ("test-only", "mock-cli")
codex_cli.sp.run = queue_call
try:
    sys.exit(notice.main(sys.argv[1:]))
except (ValueError, OSError) as exc:
    sys.exit(f"notice: {exc}")
