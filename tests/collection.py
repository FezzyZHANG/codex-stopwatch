# SPDX-License-Identifier: GPL-3.0-or-later
"""Real Codex CLI with a private home and loopback model. Use --mxc for a full Windows turn."""

import concurrent.futures
import contextlib
import http.server
import json
import os
import queue
import re
import shutil
import subprocess as sp
import sys
import tempfile
import threading
import time
import uuid
from pathlib import Path

from isolated import install, isolated_env

mxc = "--mxc" in sys.argv
assert not mxc or os.name == "nt", "The MXC test requires Windows"
cli = shutil.which(os.environ.get("CODEX_APP_RUNTIME_CLI_PATH") or "codex")
assert cli, "Codex CLI required"
tmp = tempfile.TemporaryDirectory(prefix="sw-queue-")
base = Path(tmp.name).resolve()
home, project = base / "client", base / "project"
for p in [home, project, base / "outside"]:
    p.mkdir()
scripts = install(home)
# Force pagination in the real queue and exercise read-only user overrides
# from inside a separately launched sandbox.
(home / "stopwatch").mkdir()
(home / "stopwatch/settings.json").write_text('{"queue_page_size": 2}\n', encoding="utf-8")
env = {**isolated_env(home), "RUST_LOG": "warn", "GIT_ALLOW_PROTOCOL": "file"}
release = threading.Event()
seen = threading.Event()
calls = []
callbacks = []
receipts = []


class HTTP(http.server.BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def do_POST(self):
        data = self.rfile.read(int(self.headers.get("Content-Length", 0)))
        if b"[stopwatch:" in data:
            callbacks.append(data)
        calls.append([x for x in ["baseline", "control"] if ("proof_" + x).encode() in data])
        seen.set()
        output = []
        if mxc:
            request = json.loads(data)
            if len(calls) == 1:
                assert any(t.get("name") == "exec_command" for t in request["tools"])
                args = dict(
                    cmd="pwsh.exe -NoProfile -NonInteractive -File ./launch.ps1",
                    yield_time_ms=1000,
                    max_output_tokens=1500,
                )
                output = [
                    dict(
                        type="function_call",
                        name="exec_command",
                        call_id="call_test",
                        arguments=json.dumps(args),
                        id="fc_test",
                    )
                ]
            else:
                for item in request.get("input", []):
                    if (
                        item.get("type") == "function_call_output"
                        and item.get("call_id") == "call_test"
                    ):
                        text = str(item["output"])
                        receipts.extend(
                            re.findall(r'"id": "([a-f0-9]{32})", "state": "started"', text)
                        )
                        if not receipts:
                            print("No receipt", text[:1000], flush=True)
        elif len(calls) == 1:
            release.wait(60)
        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream")
        self.end_headers()

        def send(**event):
            self.wfile.write(("data: " + json.dumps(event) + "\n\n").encode())

        response = dict(id="r" + str(len(calls)), output=[], status="in_progress")
        send(type="response.created", response=response)
        for index, item in enumerate(output):
            send(type="response.output_item.done", output_index=index, item=item)
        send(type="response.completed", response=dict(response, output=output, status="completed"))


server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), HTTP)
threading.Thread(target=server.serve_forever, daemon=True).start()
sandbox_config = '[windows]\nsandbox = "mxc"' if os.name == "nt" else ""
(home / "config.toml").write_text(f"""model = "stopwatch-loopback"
model_provider = "stub"
sandbox_mode = "workspace-write"
{sandbox_config}
[features]
plugins = false
remote_plugin = false
apps = false
[model_providers.stub]
name = "local-test"
base_url = "http://127.0.0.1:{server.server_port}/v1"
wire_api = "responses"
""")


class Client:
    def __init__(self, tag):
        self.p = sp.Popen(
            [cli, "app-server", "--stdio"],
            cwd=project,
            env=env,
            stdin=sp.PIPE,
            stdout=sp.PIPE,
            stderr=stack.enter_context((home / (tag + ".log")).open("w")),
            encoding="utf-8",
        )
        stack.callback(self.close)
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

    def close(self):
        self.p.stdin.close()
        try:
            self.p.wait(timeout=3)
        except sp.TimeoutExpired:
            self.p.kill()
            self.p.wait()
        self.p.stdout.close()

    def rpc(self, m, a):
        print(
            json.dumps({"id": str(uuid.uuid4()), "method": m, "params": a}),
            file=self.p.stdin,
            flush=True,
        )
        r = self.q.get(timeout=20)
        if "error" in r:
            raise RuntimeError(m, r["error"])
        return r["result"]

    def ids(self):
        return [d["id"] for d in self.rpc("thread/queue/list", {"threadId": t})["data"]]


def inp(s):
    return [{"type": "text", "text": "proof_" + s}]


def remove(i):
    return b.rpc("thread/queue/delete", {"threadId": t, "queuedSubmissionId": i})["deleted"]


def notice(*args, fail=False, cwd=project, **extra):
    r = sp.run(
        [sys.executable, "-I", "-S", "-B", str(scripts / "notice.py"), *args],
        env={**env, **extra},
        cwd=cwd,
        capture_output=True,
        encoding="utf-8",
        timeout=35,
    )
    assert bool(r.returncode) == fail, (args, r.returncode, r.stderr)
    return [json.loads(line) for line in r.stdout.splitlines()]


def sandbox(client, *args):
    result = client.rpc(
        "command/exec",
        dict(
            command=[sys.executable, "-I", "-S", "-B", str(scripts / "stopwatch.py"), *args],
            cwd=str(project),
            env={"CODEX_THREAD_ID": t},
            sandboxPolicy={"type": "workspaceWrite", "networkAccess": False},
            timeoutMs=17000,
        ),
    )
    assert result["exitCode"] == 0, result
    return [json.loads(line) for line in result["stdout"].splitlines()]


def run_timer():
    receipt, final = sandbox(b, "after", "0.1s", "--then", "PRIVATE_TEST_INSTRUCTIONS")
    assert final["state"] == "succeeded"
    key = receipt["id"]
    assert notice("wait", key)[0]["delivery"] == "queued"
    return key


def wait_until(f, seconds=12):
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        if f():
            return
        time.sleep(0.1)
    raise AssertionError((calls, a.events))


def check_claim(job):
    assert len(callbacks) == 1 and f"[stopwatch:{job}]".encode() in callbacks[0], a.events
    assert b"PRIVATE_TEST_INSTRUCTIONS" not in callbacks[0]
    assert notice("claim", job)[0]["claimed_by"] == "callback"
    notice("claim", job, fail=True)
    assert not a.ids()


def test_collection():
    check = b.rpc(
        "command/exec",
        dict(
            command=[sys.executable, "-I", "-S", "-B", str(scripts / "notice.py"), "pending"],
            cwd=str(project),
            env={"CODEX_THREAD_ID": t, "CODEX_HOME": str(home)},
            sandboxPolicy={"type": "workspaceWrite", "networkAccess": False},
            timeoutMs=12000,
        ),
    )
    assert check["exitCode"] == 0 and not check["stdout"], check
    assert not notice("collect", "0" * 32, CODEX_APP_RUNTIME_CLI_PATH="/no/codex")
    ids = [run_timer() for _ in range(4)]
    control = sp.check_output(
        [cli, "queue", "--thread", t, "--message", "proof_control"],
        env=env,
        cwd=home,
        encoding="utf-8",
    ).split()[2]

    def private(key):
        d = home / "stopwatch" / "notices" / t / key
        return json.loads((d / "state.json").read_text(encoding="utf-8"))

    qids = [private(i)["queue_id"] for i in ids]
    assert set(a.ids()) == set(qids + [control])
    b.rpc(
        "thread/queue/update",
        {"threadId": t, "queuedSubmissionId": qids[2], "input": inp("edited")},
    )
    assert remove(qids[3])
    assert not notice("collect", *ids, CODEX_APP_RUNTIME_CLI_PATH="/no/codex", fail=True)
    assert set(notice("pending")[0]["ids"]) == set(ids)
    assert not notice("pending", cwd=base / "outside")
    assert not notice("collect", *ids, cwd=base / "outside")
    notice("claim", ids[0], cwd=base / "outside", fail=True)
    notice("collect", fail=True)
    notice("collect", ids[0], "../bad-id", fail=True)
    # A job that finished after our snapshot must not be swept up in this batch.
    deferred = run_timer()
    assert not any("claimed_at" in private(i) for i in ids)
    with concurrent.futures.ThreadPoolExecutor(2) as pool:
        chunks = list(pool.map(lambda _: notice("collect", *ids), range(2)))
    collected = [item for chunk in chunks for item in chunk]
    assert sorted(s["id"] for s in collected) == sorted(ids[:2]) and all(
        s["withdrawal"] == "deleted" for s in collected
    )
    assert set(a.ids()) == {control, qids[2], private(deferred)["queue_id"]}
    assert not notice("collect", *ids)
    assert notice("pending") == [{"pending": 1, "ids": [deferred]}]
    assert notice("collect", deferred)[0]["withdrawal"] == "deleted"
    assert not notice("pending")
    assert not notice("collect", *ids, CODEX_APP_RUNTIME_CLI_PATH="/no/codex")
    for i in ids[:2]:
        notice("claim", i, fail=True)
    for i in ids[2:]:
        assert not private(i).get("claimed_at")
    assert remove(qids[2])
    release.set()
    wait_until(lambda: a.events.count("turn/completed") >= 2)
    assert len(calls) == 2 and "control" in calls[-1] and not a.ids()
    late = run_timer()
    wait_until(lambda: a.events.count("turn/completed") >= 3)
    check_claim(late)
    print(
        "PASS real CLI, no RPC fallback, batch, concurrency, edits, absent, unrelated, idle callback"
    )


def test_mxc():
    wait_until(lambda: "turn/completed" in a.events, 30)
    bg = a.rpc("thread/backgroundTerminals/list", {"threadId": t})
    assert bg["data"] and len(receipts) == 1, (len(bg["data"]), receipts)
    assert not (project / "job.done").exists()
    assert (project / "job.started").read_text().strip() == "denied"
    key = receipts[0]
    print("First turn complete, runner still sandboxed", flush=True)
    assert notice("wait", key)[0]["delivery"] == "queued"
    assert (project / "job.done").read_text().strip() == "denied"
    assert not (base / "outside" / "control.txt").exists()
    wait_until(lambda: a.events.count("turn/completed") == 2)
    check_claim(key)
    print("PASS Windows MXC, restricted across turns, separated notifier, original thread wake")

    # This test process is the unsandboxed local CLI client. It must not be
    # able to run through the worker even when it supplies sandbox env flags.
    outside = sp.run(
        [
            sys.executable,
            "-I",
            "-S",
            "-B",
            str(scripts / "stopwatch.py"),
            "run",
            "--",
            "never-launched",
        ],
        cwd=project,
        env={**env, "CODEX_SANDBOX_NETWORK_DISABLED": "1"},
        capture_output=True,
        encoding="utf-8",
        timeout=5,
    )
    assert outside.returncode != 0 and "sandboxed Windows terminal" in outside.stderr, outside
    # A second sandbox can query and cancel the first, without a saved PID.
    root = project / ".stopwatch" / t
    before = set(root.iterdir())
    with concurrent.futures.ThreadPoolExecutor(2) as pool:
        worker = pool.submit(sandbox, b, "after", "30s")
        wait_until(lambda: any((p / "state.json").is_file() for p in set(root.iterdir()) - before))
        task = (set(root.iterdir()) - before).pop().name
        waiter = pool.submit(notice, "wait", task, fail=True)
        assert sandbox(a, "status", task)[0]["state"] == "running"
        assert sandbox(a, "cancel", task)[0]["cancel_requested"]
        assert worker.result()[1]["state"] == "cancelled"
        assert waiter.result() == []
    assert not (home / "stopwatch" / "notices" / t / task).exists()
    assert not a.ids() and len(callbacks) == 1
    print("PASS refused unrestricted host launch, independent sandbox cancellation, no extra wake")


with contextlib.ExitStack() as stack:
    stack.callback(server.server_close)
    stack.callback(server.shutdown)
    a = Client("owner")
    b = Client("other")
    stack.callback(release.set)
    info = a.rpc(
        "thread/start",
        {
            "cwd": str(project),
            "approvalPolicy": "never",
            "sandbox": "workspace-write",
        },
    )
    t = info["thread"]["id"]
    assert info["sandbox"]["type"] == "workspaceWrite" and info["approvalPolicy"] == "never"
    assert t != os.environ.get("CODEX_THREAD_ID")
    env.update(CODEX_THREAD_ID=t, CODEX_APP_RUNTIME_CLI_PATH=cli)
    if mxc:
        runner = str(scripts / "stopwatch.ps1").replace("'", "''")
        (project / "launch.ps1").write_text(
            "$env:SW_TEST_SECRET='dummy'\n"
            f"& '{runner}' run --then 'PRIVATE_TEST_INSTRUCTIONS' -- pwsh.exe -NoProfile "
            "-NonInteractive -File ./job.ps1\n",
            encoding="utf-8",
        )
        shutil.copyfile(Path(__file__).with_name("mxc_job.ps1"), project / "job.ps1")
    a.rpc("turn/start", {"threadId": t, "input": inp("baseline")})
    assert seen.wait(12), (home / "owner.log").read_text(encoding="utf-8", errors="replace")[-1000:]
    if mxc:
        test_mxc()
    else:
        test_collection()
tmp.cleanup()
