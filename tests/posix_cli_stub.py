#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Local-only queue fixture, copied into an isolated test package."""

import json
import os
import sys
import uuid
from pathlib import Path

home = Path(os.environ["CODEX_HOME"])
assert Path(__file__).resolve() == home / "packages/standalone/current/bin/codex"
assert Path.cwd() == home / "skills/stopwatch/scripts"
assert not any(k in os.environ for k in ("TEST_PRIVATE", "OPENAI_API_KEY", "CODEX_THREAD_ID"))
entry = home / "stub-event.json"

if sys.argv[1] == "queue":
    assert len(sys.argv) == 7 and sys.argv[2:4] == ["--resume", "--thread"]
    assert sys.argv[5] == "--message"
    key = str(uuid.uuid4())
    entry.write_text(json.dumps([key, sys.argv[4], sys.argv[6]]))
    print(f"Queued message {key} for thread {sys.argv[4]}.")
else:
    assert sys.argv[1:] == ["app-server", "--stdio"]
    key, thread, message = json.loads(entry.read_text())
    for line in sys.stdin:
        request = json.loads(line)
        method = request["method"]
        params = request["params"]
        if method == "initialized":
            continue
        if method == "initialize":
            result = {}
        else:
            assert params["threadId"] == thread
            if method == "thread/queue/list":
                result = {"data": [{"id": key, "input": [{"type": "text", "text": message}]}]}
            else:
                assert method == "thread/queue/delete" and params["queuedSubmissionId"] == key
                result = {"deleted": True}
        print(json.dumps({"id": request["id"], "result": result}), flush=True)
