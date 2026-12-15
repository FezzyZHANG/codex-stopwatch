# SPDX-License-Identifier: GPL-3.0-or-later
"""Exercise the Windows entry point from both pwsh -File and the call operator."""

import json
import os
import shutil
import subprocess as sp
import sys
import tempfile
import uuid
from pathlib import Path

from isolated import install, isolated_env

if os.name != "nt":
    raise SystemExit("Run this test on Windows with PowerShell 7.3+")

pwsh = shutil.which("pwsh.exe")
assert pwsh, "pwsh required"


def invoke(*args, command=None, fail=False):
    call = ["-Command", command] if command else ["-File", str(entry), *args]
    result = sp.run(
        [pwsh, "-NoProfile", "-NonInteractive", *call],
        cwd=home,
        env=env,
        capture_output=True,
        encoding="utf-8",
        timeout=15,
    )
    assert bool(result.returncode) == fail, (result.returncode, result.stdout, result.stderr)
    if result.stdout and not fail:
        return json.loads(result.stdout.splitlines()[0])


def finish(receipt):
    return invoke("status", receipt["id"])


with tempfile.TemporaryDirectory(prefix="sw 计时 ") as tmp:
    home = Path(tmp) / "项目 workspace"
    home.mkdir()
    client = Path(tmp) / "技能 client"
    entry = install(client) / "stopwatch.ps1"
    env = {
        **isolated_env(client),
        "CODEX_THREAD_ID": str(uuid.uuid4()),
        "SW": str(entry),
    }
    timer = invoke("after", "0.2s")
    assert Path(timer["state_file"]).is_relative_to(home)
    assert finish(timer)["state"] == "succeeded"
    task = invoke(
        command="""& $env:SW run --then '中文 "quoted" 🍵' -- pwsh -NoProfile -NonInteractive -Command '1..3 | ForEach-Object { "结果 $_ 🍵" }; exit 7'"""
    )
    result = finish(task)
    assert "then" not in result
    assert invoke("status", task["id"], "--show-then")["then"] == '中文 "quoted" 🍵'
    assert result["exit_code"] == 7 and result["delivery"] == "local", result
    assert Path(result["log"]).read_text(encoding="utf-8").splitlines() == [
        "结果 1 🍵",
        "结果 2 🍵",
        "结果 3 🍵",
    ]
    assert Path(result["log"]).is_relative_to(home)
    invoke("status", task["id"], "--claim", fail=True)
    script = home / "check args.ps1"
    script.write_text("ConvertTo-Json -InputObject $args -Compress\n")
    args = ["a b", 'a"b', "", "a&b", "🍵", str(home / "two words") + os.sep]
    result = finish(invoke("run", "--", str(script), *args))
    assert result["exit_code"] == 0, result
    assert json.loads(Path(result["log"]).read_text(encoding="utf-8")) == args
    shim = home / "test shim.cmd"
    shim.write_text("@echo %~1\n@exit /b 9\n")
    result = finish(invoke("run", "--", str(shim), "two words"))
    assert result["exit_code"] == 9, result
    assert Path(result["log"]).read_text().strip() == "two words"
    result = finish(invoke("run", "--", str(shim), "abc&echo unexpected"))
    assert result["state"] == "failed" and result["exit_code"] is None, result
    assert result["error"] == "ValueError"
    invoke("run", "--", fail=True)
    # Exercise Python discovery on Windows hosts without the py launcher.
    env["PATH"] = os.pathsep.join(
        [str(Path(sys.executable).parent), str(Path(pwsh).parent), os.path.dirname(env["ComSpec"])]
    )
    assert invoke("status", timer["id"])["state"] == "succeeded"
    private = invoke(
        "run", "--no-log", "--then", "private", "--", "pwsh", "-NoProfile", "-Command", "'hidden'"
    )
    assert "log" not in finish(private)
    print("PASS pwsh, UTF-8, quotes, empty arguments, cwd, pipeline, ps1, cmd, no-log, fallback")
