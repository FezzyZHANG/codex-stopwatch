# SPDX-License-Identifier: GPL-3.0-or-later
"""Test the real runner and one-shot commitment protocol using a fake queue."""

import concurrent.futures
import json
import os
import re
import shutil
import subprocess as sp
import sys
import tempfile
import time
import uuid
from pathlib import Path

from isolated import install, isolated_env

tmp = tempfile.TemporaryDirectory(prefix="sw-")
root = Path(tmp.name).resolve()
home, project = root / "client", root / "project"
project.mkdir()
scripts = install(home)
env = {
    **isolated_env(home),
    "CODEX_THREAD_ID": str(uuid.uuid4()),
    "TEST_PRIVATE": "DUMMY",
    "OPENAI_API_KEY": "DUMMY",
    "NODE_OPTIONS": "DUMMY",
    "PYTHONPATH": "DUMMY",
    "CODEX_APP_RUNTIME_CLI_PATH": str(project / "codex.exe"),
}
python = [sys.executable, "-I", "-S", "-B"]
runner = python + [str(scripts / "stopwatch.py")]
host = python + [str(Path(__file__).resolve().with_name("fake_notice.py"))]
real_host = python + [str(scripts / "notice.py")]


def call(entry, *args, fail=False, **extra):
    result = sp.run(
        [*entry, *args],
        cwd=project,
        env={**env, **extra},
        capture_output=True,
        encoding="utf-8",
        timeout=12,
    )
    assert bool(result.returncode) == fail, (args, result)
    if fail:
        assert "Traceback" not in result.stderr, result.stderr
    return [json.loads(x) for x in result.stdout.splitlines()]


def status(key, *extra):
    return call(runner, "status", key, *extra)[0]


def start(*args):
    p = sp.Popen(
        [*runner, *args], cwd=project, env=env, stdout=sp.PIPE, stderr=sp.PIPE, encoding="utf-8"
    )
    first = p.stdout.readline()
    assert first, p.stderr.read()
    receipt = json.loads(first)
    assert re.fullmatch("[0-9a-f]{32}", receipt["id"])
    return p, receipt["id"], Path(receipt["state_file"]).parent


def finish(p):
    out, err = p.communicate(timeout=12)
    assert p.returncode == 0, (out, err)
    return json.loads(out)


def race(*args):
    def submit(_):
        return sp.run([*host, *args], cwd=project, env=env, capture_output=True, timeout=12)

    with concurrent.futures.ThreadPoolExecutor(3) as pool:
        results = list(pool.map(submit, range(3)))
    assert sorted(r.returncode for r in results) == [0, 1, 1], results
    assert all(b"Traceback" not in r.stderr for r in results), results


def events():
    return (home / "events").read_text(encoding="utf-8").splitlines()


p, key, d = start("after", "1.4s", "--then", 'PRIVATE 测试 "引号" 🍵')
assert status(key)["state"] == "running"
assert "then" not in status(key)
assert (d / "signal").stat().st_size == 0
assert not (home / "events").exists()
race("wait", key)
assert finish(p)["state"] == "succeeded"
assert status(key, "--show-then")["then"] == 'PRIVATE 测试 "引号" 🍵'
assert status(key)["delivery"] == "queued"
assert len(events()) == 1 and "PRIVATE" not in events()[0]
race("claim", key)
call(host, "wait", key, fail=True)
call(host, "claim", key, fail=True)
call(runner, "cancel", key, fail=True)
call(runner, "status", key, "--claim", fail=True)
call(runner, "status", key, CODEX_THREAD_ID=str(uuid.uuid4()), fail=True)
call(runner, "status", "../" + env["CODEX_THREAD_ID"] + "/" + key, fail=True)
call(runner, "after", "0", fail=True)
call(runner, "after", "1s", "--then", "a" * 1025, fail=True)
call(runner, "run", "--", fail=True)
call(runner, "after", "1s", CODEX_THREAD_ID="", fail=True)
print("PASS foreground timer, private follow-up, concurrent wait/claim, thread isolation")

check_env = """import os,sys
for key in ('TEST_PRIVATE', 'OPENAI_API_KEY', 'NODE_OPTIONS', 'PYTHONPATH',
            'CODEX_APP_RUNTIME_CLI_PATH', 'CODEX_THREAD_ID', 'CODEX_HOME'):
    assert key not in os.environ, key
print('PRIVATE OUTPUT')
sys.exit(7)
"""
p, failed, _ = start("run", "--", sys.executable, "-c", check_env)
assert finish(p)["exit_code"] == 7
assert Path(status(failed)["log"]).read_text().strip() == "PRIVATE OUTPUT"
assert status(failed)["delivery"] == "local" and len(events()) == 1
call(host, "wait", failed)
assert len(events()) == 2 and "PRIVATE" not in events()[1]
p, missing, _ = start("run", "--", "/nonexistent/stopwatch-test")
assert finish(p)["state"] == "failed"
assert status(missing)["exit_code"] is None
call(host, "wait", missing, FAIL="1", fail=True)
assert status(missing)["delivery"] == "uncertain"
call(host, "wait", missing, fail=True)
assert len(events()) == 3
p, capped, _ = start("run", "--", sys.executable, "-c", "import sys;sys.stderr.write('x'*2200000)")
assert finish(p)["exit_code"] == 0
s = status(capped)
assert s["log_truncated"] and Path(s["log"]).stat().st_size == 1024**2
p, quiet, qdir = start("run", "--no-log", "--", sys.executable, "-c", "print('PRIVATE')")
assert finish(p)["exit_code"] == 0
assert "log" not in status(quiet) and not (qdir / "output.log").exists()
print("PASS environment allowlist, no auto-send, exit 7, uncertain send, bounded and disabled logs")

p, cancel_id, cd = start("after", "1h")
watcher = sp.Popen([*host, "wait", cancel_id], cwd=project, env=env, stdout=sp.PIPE, stderr=sp.PIPE)
call(runner, "cancel", cancel_id)
assert finish(p)["state"] == "cancelled"
watcher.communicate(timeout=5)
assert watcher.returncode == 1 and (cd / "signal").stat().st_size == 0
p, crashed, _ = start("after", "5m")
p.kill()
p.communicate(timeout=5)
assert status(crashed)["state"] == "interrupted"
call(host, "wait", crashed, fail=True)
p, tree, td = start(
    "run",
    "--",
    sys.executable,
    "-c",
    """import subprocess,time,sys
subprocess.Popen([sys.executable, "-c", "import time,pathlib;time.sleep(1.6);pathlib.Path('marker').touch()"])
print("ready",flush=True)
time.sleep(12)""",
)
for _ in range(80):
    if (td / "output.log").exists() and "ready" in (td / "output.log").read_text():
        break
    time.sleep(0.05)
assert "ready" in (td / "output.log").read_text()
call(runner, "cancel", tree)
assert finish(p)["state"] == "cancelled"
time.sleep(1.8)
assert not (project / "marker").exists()
assert len(events()) == 3
print("PASS early cancel, interrupted runner, kill descendants, no cancelled notifications")

if os.name == "posix":
    # Losing the terminal should unwind the POSIX process group, even if
    # the job never received a separate cancellation request.
    p, stopped, sd = start(
        "run",
        "--",
        sys.executable,
        "-c",
        "import pathlib,time;print('ready',flush=True);time.sleep(1.4);pathlib.Path('late').touch()",
    )
    for _ in range(80):
        if (sd / "output.log").exists() and "ready" in (sd / "output.log").read_text():
            break
        time.sleep(0.05)
    assert "ready" in (sd / "output.log").read_text()
    p.terminate()
    assert finish(p)["state"] == "interrupted"
    call(host, "wait", stopped, fail=True)
    time.sleep(1.5)
    assert not (project / "late").exists()
    print("PASS POSIX terminal shutdown, child cleanup and suppression")

# A hostile workspace cannot substitute another job's completion or program,
# pass extra instructions, or create a trusted receipt by editing local state.
other = str(uuid.uuid4())
copy = project / ".stopwatch" / other / quiet
shutil.copytree(qdir, copy)
call(host, "wait", quiet, CODEX_THREAD_ID=other, fail=True)
second_project = root / "another-project"
shutil.copytree(qdir, second_project / ".stopwatch" / env["CODEX_THREAD_ID"] / quiet)
assert (
    sp.run(
        [*host, "wait", quiet], cwd=second_project, env=env, capture_output=True, timeout=5
    ).returncode
    == 1
)
call(host, "wait", quiet, "--then", "unexpected", fail=True)
call(host, "wait", "../" + quiet, fail=True)
call(host, "run", quiet, fail=True)
call(host, "wait", quiet, "--", sys.executable, fail=True)
call(host, "claim", quiet, fail=True)
call(real_host, "wait", quiet, fail=True)
# A user-supplied executable outside the working directory is not a trusted CLI.
fake_cli = root / ("codex.exe" if os.name == "nt" else "codex")
fake_cli.write_text("untrusted placeholder")
fake_cli.chmod(0o700)
call(real_host, "wait", quiet, CODEX_APP_RUNTIME_CLI_PATH=str(fake_cli), fail=True)
assert not (home / "stopwatch" / "notices" / env["CODEX_THREAD_ID"] / quiet).exists()
proof = qdir / "signal"
original = proof.read_bytes()
for invalid in [b"", b"x" * 32, original + b"x", (d / "signal").read_bytes()]:
    proof.write_bytes(invalid)
    call(host, "wait", quiet, fail=True)
proof.unlink()
(qdir / "copy").write_bytes(original)
try:
    os.link(qdir / "copy", proof)
except OSError:
    pass
else:
    call(host, "wait", quiet, fail=True)
    proof.unlink()
if os.name != "nt":
    proof.symlink_to(qdir / "copy")
    call(host, "wait", quiet, fail=True)
    proof.unlink()
assert not (home / "stopwatch" / "notices" / env["CODEX_THREAD_ID"] / quiet).exists()
assert len(events()) == 3
proof.write_bytes(original)
local = json.loads((qdir / "state.json").read_text(encoding="utf-8"))
local.update(delivery="queued", claimed_by="forged", queue_id="forged")
(qdir / "state.json").write_text(json.dumps(local), encoding="utf-8")
observed = status(quiet)
assert (
    observed["delivery"] == "local" and "claimed_by" not in observed and "queue_id" not in observed
)
(qdir / "state.json").write_text("not json")
call(host, "wait", quiet)
assert len(events()) == 4 and quiet in events()[-1]
print("PASS rejected malformed IDs, wrong threads, modified proofs, links and extra arguments")

# Verify one actual notifier invocation per proof, including CLI failure paths.
thread = env["CODEX_THREAD_ID"]
other = str(uuid.uuid4())
qid = str(uuid.uuid4())
receipt = f"Queued message {qid} for thread {thread}."
conflict = (
    f"Warning: message was queued, but could not resume thread {thread}: "
    f"thread/resume failed: thread {thread} already has an active writer (code -32600)"
)


def verify_send(
    stdout=receipt, stderr=conflict, *, writer=False, warning=True, delivery="queued", **extra
):
    before = len(events())
    proc, job, _ = start("after", "0.01s")
    assert finish(proc)["state"] == "succeeded"
    replies = call(
        host, "wait", job, QUEUE_STDOUT=stdout, QUEUE_STDERR=stderr,
        fail=delivery != "queued", **extra
    )
    assert len(replies) == 1
    detail = status(job)
    if writer:
        assert detail["queue_id"] == qid
    for record in [*replies, detail]:
        assert record["delivery"] == delivery and record["resume_requested"] is True
        assert record.get("active_writer", False) is writer, record
        if warning is not None:
            assert record["warning"] is warning, record
    if delivery != "queued":
        call(host, "wait", job, fail=True)
    assert len(events()) == before + 1


verify_send(stderr="", warning=False)
verify_send(stdout=receipt + "\r\n", stderr=conflict + "\r\n", writer=True, warning=False)
verify_send(stderr=conflict + "\nWarning: a separate problem", writer=True)
verify_send(stdout="")
verify_send(stdout=receipt.replace(thread, other))
verify_send(stdout=receipt.replace(qid, "-" * 36))
verify_send(stdout=receipt + " extra")
verify_send(stdout=receipt + "\n" + receipt)
verify_send(stderr=conflict.replace(thread, other, 1))
verify_send(stderr=conflict.replace(f"thread {thread} already", f"thread {other} already"))
verify_send(stderr=conflict.replace("-32600", "-32601"))
verify_send(stderr="extra " + conflict)
verify_send(stderr=conflict + " extra")
verify_send(FAIL="1", delivery="uncertain")
verify_send(stderr="unexpected argument '--resume'", FAIL="2", delivery="uncertain")
verify_send(QUEUE_ERROR="timeout", warning=None, delivery="uncertain")
verify_send(QUEUE_ERROR="spawn", warning=None, delivery="failed")
print("PASS single queue --resume, exact writer conflict, other warnings and no retries")

if os.name == "posix":
    # Exercise real POSIX subprocess and stdio paths with a local CLI fixture.
    # No Codex installation, credentials or network access are required.
    package = home / "packages/standalone/current"
    (package / "bin").mkdir(parents=True)
    (package / "codex-package.json").write_text(
        json.dumps({"layoutVersion": 1, "variant": "codex", "entrypoint": "bin/codex"})
    )
    exe = package / "bin/codex"
    shutil.copyfile(Path(__file__).with_name("posix_cli_stub.py"), exe)
    exe.chmod(0o700)
    env["CODEX_THREAD_ID"] = str(uuid.uuid4())
    env.pop("CODEX_APP_RUNTIME_CLI_PATH")
    env.pop("PYTHONPATH")
    p, key, _ = start("after", "0.1s")
    assert finish(p)["state"] == "succeeded"
    assert call(real_host, "wait", key)[0]["delivery"] == "queued"
    assert call(real_host, "pending") == [{"pending": 1, "ids": [key]}]
    result = call(real_host, "collect", key)
    assert result[0]["id"] == key and result[0]["withdrawal"] == "deleted", result
    assert not call(real_host, "pending")
    call(real_host, "claim", key, fail=True)
    print("PASS POSIX package discovery, CLI process, stdio collection and double-claim defense")
tmp.cleanup()
