# SPDX-License-Identifier: GPL-3.0-or-later
import contextlib
import http.server
import json
import os
import queue
import shutil
import subprocess as sp
import sys
import tempfile
import threading
import time
import uuid
from pathlib import Path

bin = shutil.which(os.environ.get("CODEX_APP_RUNTIME_CLI_PATH") or "codex")
assert bin, "Codex CLI required"
tmp = tempfile.TemporaryDirectory(prefix="sw-queue-")
home = Path(tmp.name)
env = {
    "PATH": os.environ["PATH"],
    "HOME": str(home),
    "CODEX_HOME": str(home),
    "RUST_LOG": "warn",
    "NO_PROXY": "127.0.0.1,localhost",
}
release = threading.Event()
seen = threading.Event()
calls = []


class HTTP(http.server.BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def do_POST(self):
        data = self.rfile.read(int(self.headers.get("Content-Length", 0)))
        calls.append(
            [x for x in ["baseline", "target", "control"] if ("proof_" + x).encode() in data]
        )
        print("inference", calls, flush=True)
        seen.set()
        if len(calls) == 1:
            release.wait(40)
        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream")
        self.end_headers()
        for t in ["response.created", "response.completed"]:
            self.wfile.write(
                (
                    "data: "
                    + json.dumps(
                        {
                            "type": t,
                            "response": {
                                "id": "r" + str(len(calls)),
                                "output": [],
                                "status": "completed",
                            },
                        }
                    )
                    + "\n\n"
                ).encode()
            )


server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), HTTP)
threading.Thread(target=server.serve_forever, daemon=True).start()
(home / "config.toml").write_text(f"""model = "gpt-5.4"
model_provider = "stub"
[model_providers.stub]
name = "local-test"
base_url = "http://127.0.0.1:{server.server_port}/v1"
wire_api = "responses"
""")


class Client:
    def __init__(self, tag):
        self.p = sp.Popen(
            [bin, "app-server", "--stdio"],
            env=env,
            stdin=sp.PIPE,
            stdout=sp.PIPE,
            stderr=stack.enter_context((home / (tag + ".log")).open("w")),
            text=True,
        )
        stack.callback(self.p.wait, timeout=3)
        stack.callback(self.p.terminate)
        self.q = queue.Queue()
        self.events = []

        def reader():
            for line in self.p.stdout:
                x = json.loads(line)
                if "id" in x:
                    self.q.put(x)
                elif x["method"] in [
                    "thread/queue/changed",
                    "turn/started",
                    "turn/completed",
                ]:
                    self.events.append(x["method"])

        threading.Thread(target=reader, daemon=True).start()
        self.rpc(
            "initialize",
            {
                "clientInfo": {"name": "queue_test", "version": "1"},
                "capabilities": {"experimentalApi": True},
            },
        )
        print('{"method":"initialized"}', file=self.p.stdin, flush=True)

    def rpc(self, m, a):
        print(
            json.dumps({"id": str(uuid.uuid4()), "method": m, "params": a}),
            file=self.p.stdin,
            flush=True,
        )
        r = self.q.get(timeout=6)
        if "error" in r:
            raise RuntimeError(m, r["error"])
        return r["result"]

    def ids(self):
        return [d["id"] for d in self.rpc("thread/queue/list", {"threadId": t})["data"]]


def inp(s):
    return [{"type": "text", "text": "proof_" + s}]


def remove(i):
    return b.rpc("thread/queue/delete", {"threadId": t, "queuedSubmissionId": i})["deleted"]


print(home)
with contextlib.ExitStack() as stack:
    a = Client("owner")
    b = Client("other")
    t = a.rpc(
        "thread/start", {"cwd": str(home), "approvalPolicy": "never", "sandbox": "read-only"}
    )["thread"]["id"]
    print("created", t)
    a.rpc("turn/start", {"threadId": t, "input": inp("baseline")})
    assert seen.wait(5)
    sw = Path(__file__).resolve().parents[1] / "skills/stopwatch/scripts/stopwatch.py"
    env.update(CODEX_THREAD_ID=t, CODEX_APP_RUNTIME_CLI_PATH=bin)

    def run(*args, fail=False, **extra):
        out = sp.run(
            [sys.executable, str(sw), *args],
            env={**env, **extra},
            cwd=home,
            check=False,
            capture_output=True,
            text=True,
            timeout=10,
        )
        assert bool(out.returncode) == fail, (out.returncode, out.stderr)
        return [json.loads(line) for line in out.stdout.splitlines()]

    assert run("collect", CODEX_APP_RUNTIME_CLI_PATH="/no/codex") == []
    ids = [run("after", "0.1s")[0]["id"] for i in range(4)]
    control = sp.check_output(
        [bin, "queue", "--thread", t, "--message", "proof_control"],
        env=env,
        cwd=home,
        text=True,
    ).split()[2]
    for _ in range(50):
        data = [run("status", i)[0] for i in ids]
        if all(s["delivery"] == "queued" for s in data):
            break
        time.sleep(0.1)
    assert all(s["delivery"] == "queued" for s in data), data
    qids = [s["queue_id"] for s in data]
    assert set(a.ids()) == set(qids + [control])
    b.rpc(
        "thread/queue/update",
        {"threadId": t, "queuedSubmissionId": qids[2], "input": inp("edited")},
    )
    assert remove(qids[3])
    assert not run("collect", CODEX_APP_RUNTIME_CLI_PATH="/no/codex", fail=True)
    assert not any("claimed_at" in run("status", i)[0] for i in ids)
    import concurrent.futures

    with concurrent.futures.ThreadPoolExecutor(2) as pool:
        chunks = list(pool.map(lambda _: run("collect"), range(2)))
    collected = [item for chunk in chunks for item in chunk]
    print("collected", [(s["id"], s["withdrawal"]) for s in collected])
    assert sorted(s["id"] for s in collected) == sorted(ids[:2]) and all(
        s["withdrawal"] == "deleted" for s in collected
    )
    assert set(a.ids()) == {control, qids[2]}
    assert not run("collect")
    for i in ids[:2]:
        run("status", i, "--claim", fail=True)
    for i in ids[2:]:
        assert not run("status", i)[0].get("claimed_at")
    assert remove(qids[2])
    release.set()
    for n in range(50):
        if a.events.count("turn/completed") >= 2:
            break
        time.sleep(0.1)
    print("owner", a.events, calls)
    assert len(calls) == 2 and "control" in calls[-1] and not a.ids()
    print(
        "PASS: no-op, no RPC fallback, batch, concurrency, duplicate claim, edits, absent, unrelated control"
    )

server.shutdown()
server.server_close()

tmp.cleanup()
