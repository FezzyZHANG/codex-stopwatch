# SPDX-License-Identifier: GPL-3.0-or-later
import concurrent.futures
import json
import os
import subprocess
import sys
import tempfile
import time
import uuid
from pathlib import Path

tmp = tempfile.TemporaryDirectory(prefix="sw-")
root = Path(tmp.name)
print(root, flush=True)
cli = root / "codex"
cli.write_text("""#!/usr/bin/env python3
import json,sys,os,time
assert sys.argv[1:4]==['queue','--thread',os.environ['CODEX_THREAD_ID']]
assert len(sys.argv)==6 and sys.argv[4]=='--message'
assert 'SECRET' not in sys.argv[5]
with open(os.environ['HOME']+'/events','a') as f: print(json.dumps(sys.argv[1:]),file=f)
print('Queued message 00000000-0000-0000-0000-000000000000 for thread')
sys.exit(int(os.environ.get('FAIL',0)))
""")
cli.chmod(0o700)
env = {
    "PATH": os.environ["PATH"],
    "HOME": str(root),
    "CODEX_HOME": str(root),
    "CODEX_APP_RUNTIME_CLI_PATH": str(cli),
    "CODEX_THREAD_ID": str(uuid.uuid4()),
}
path = Path(__file__).resolve().parents[1] / "skills/stopwatch/scripts/stopwatch.py"


def sw(*a, fail=False, **kw):
    r = subprocess.run(
        [sys.executable, str(path), *a],
        check=False,
        capture_output=True,
        text=True,
        env={**env, **kw},
        timeout=4,
    )
    assert bool(r.returncode) == fail, (a, r)
    return json.loads(r.stdout) if not fail and r.stdout and a != ("status",) else r.stdout


def status(i):
    return sw("status", i)


def start(*a, **kw):
    return sw(*a, **kw)["id"]


def done(i):
    for _ in range(40):
        s = status(i)
        if s["delivery"] not in ("pending", "sending"):
            return s
        time.sleep(0.05)
    raise AssertionError(s)


t = start("after", "0.5s", "--then", "SECRET")
assert status(t)["state"] == "running"
s = done(t)
assert s["delivery"] == "queued"
with concurrent.futures.ThreadPoolExecutor(2) as pool:

    def claim(_):
        return subprocess.run(
            [sys.executable, str(path), "status", t, "--claim"],
            check=False,
            capture_output=True,
            env=env,
        ).returncode

    assert sorted(pool.map(claim, [1, 2])) == [0, 1]
sw("cancel", t, fail=True)
sw("status", t, CODEX_THREAD_ID=str(uuid.uuid4()), fail=True)
sw("status", "../etc", fail=True)
sw("after", "0", fail=True)
sw("run", "--", fail=True)
sw("after", "1s", CODEX_THREAD_ID="", fail=True)
i = start(
    "run",
    "--then",
    "SECRET",
    "--",
    sys.executable,
    "-c",
    'print("SECRET");raise SystemExit(7)',
)
s = done(i)
assert (
    s["exit_code"] == 7
    and s["delivery"] == "queued"
    and Path(s["log"]).read_text().strip() == "SECRET"
), s
i = start("run", "--", "/does-not-exist")
s = done(i)
assert s["state"] == "failed" and s["delivery"] == "queued", s
i = start("run", "--", "/usr/bin/true", FAIL="1")
s = done(i)
assert s["state"] == "succeeded" and s["delivery"] == "uncertain", s
print(
    "PASS timer, queue args, claim race, thread isolation, invalid input, exit 7, launch failure, uncertain",
    flush=True,
)
t = start("after", "5m")
sw("cancel", t)
assert done(t)["state"] == "cancelled"
i = start(
    "run",
    "--",
    sys.executable,
    "-c",
    'import subprocess,time,sys; subprocess.Popen([sys.executable,"-c","import time,pathlib;time.sleep(1.3);pathlib.Path(\'marker\').touch()"],cwd=sys.argv[1]); print("ready",flush=True);time.sleep(8)',
    str(root),
)
for _ in range(40):
    log = Path(status(i)["log"])
    if log.is_file() and "ready" in log.read_text():
        break
    time.sleep(0.05)
assert "ready" in Path(status(i)["log"]).read_text()
sw("cancel", i)
assert done(i)["state"] == "cancelled"
time.sleep(1.1)
assert not (root / "marker").exists()
assert len((root / "events").read_text().splitlines()) == 4
assert len(sw("status").splitlines()) == 6
print("PASS early cancel, kill descendants, no duplicate or cancelled messages, list")

tmp.cleanup()
