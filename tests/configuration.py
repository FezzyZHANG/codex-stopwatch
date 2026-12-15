# SPDX-License-Identifier: GPL-3.0-or-later
"""Portable defaults, trusted override validation, and synthetic install declarations."""

import hashlib
import json
import plistlib
import subprocess as sp
import sys
import tempfile
import uuid
from pathlib import Path

from isolated import install, isolated_env

tmp = tempfile.TemporaryDirectory(prefix="sw 配置 ")
base = Path(tmp.name).resolve()
home, project = base / "user files", base / "workspace"
project.mkdir()
scripts = install(home)
sys.path.insert(0, str(scripts))
from discovery import EXE, mac_bundle, msix_declares, package_entry  # noqa: E402

env = {**isolated_env(home), "CODEX_THREAD_ID": str(uuid.uuid4()), "TZ": "UTC"}
user_file = home / "stopwatch/settings.json"


def call(*args, runner=False, fail=False, **extra):
    name = "stopwatch.py" if runner else "settings.py"
    r = sp.run(
        [sys.executable, "-I", "-S", "-B", str(scripts / name), *args],
        cwd=project,
        env={**env, **extra},
        encoding="utf-8",
        capture_output=True,
        timeout=12,
    )
    assert bool(r.returncode) == fail, (r.args, r.stdout, r.stderr)
    assert "Traceback" not in r.stderr, r.stderr
    return r.stdout.strip()


def write(path, data):
    path.write_text(json.dumps(data), encoding="utf-8")


def synthetic_exe(path):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(b"test-only file, never execute")
    path.chmod(0o700)
    return path


defaults = json.loads((scripts.parent / "settings.json").read_text(encoding="utf-8"))
write(project / "settings.json", {"cli_pin": "invalid", "log_limit_bytes": 0})
assert json.loads(call("show")) == {"settings": defaults, "cli_pinned": False}
assert not user_file.exists()
assert Path(call("init")) == user_file
call("init", fail=True)
write(
    user_file,
    {
        "workspace_directory": ".stopwatch-demo",
        "log_limit_bytes": 27,
        "followup_limit_bytes": 3,
        "omit_environment": ["TZ"],
    },
)
assert call("check") == "Settings OK"
assert json.loads(call("show"))["settings"]["timer_poll_ms"] == defaults["timer_poll_ms"]
call("after", "1", "--then", "字字", runner=True, fail=True)
code = "import os;assert 'TZ' not in os.environ;print('z'*64)"
lines = call("run", "--", sys.executable, "-c", code, runner=True).splitlines()
key = json.loads(lines[0])["id"]
state = json.loads(call("status", key, runner=True))
assert state["log_truncated"] and state["exit_code"] == 0
log = Path(state["log"])
assert log.stat().st_size == 27 and project / ".stopwatch-demo" in log.parents
write(user_file, {"log_limit_bytes": 0})
lines = call("run", "--", sys.executable, "-c", "print(42)", runner=True).splitlines()
assert not Path(json.loads(lines[0])["state_file"]).with_name("output.log").exists()
for invalid in (
    {"queue_timeout_seconds": 0},
    {"rpc_timeout_seconds": True},
    {"log_limit_bytes": 2**40},
    {"workspace_directory": "../outside"},
    {"omit_environment": ["UNRECOGNIZED"]},
    {"forward_environment": ["SECRET"]},
    {"disable_sandbox": True},
    {"cli_pin": {}},
    {"command": "no"},
):
    write(user_file, invalid)
    call("check", fail=True)
user_file.write_text('{"queue_page_size":1,"queue_page_size":2}', encoding="utf-8")
call("show", fail=True)
call("after", "0.1s", runner=True, fail=True)
write(user_file, {})
print("PASS editable defaults, separate overrides, bounded settings, no project config")

pkg = home / "packages/standalone/current"
binary = synthetic_exe(pkg / "bin" / EXE)
meta = {"layoutVersion": 1, "variant": "codex", "entrypoint": "bin/" + EXE}
manifest = pkg / "codex-package.json"
write(manifest, meta)
for hint in (
    {},
    {"CODEX_APP_RUNTIME_CLI_PATH": str(binary)},
    {"CODEX_INSTALL_DIR": str(binary.parent)},
):
    result = json.loads(call("locate", **hint))
    assert result["source"] == "standalone-manifest" and Path(result["executable"]) == binary
for bad in (
    {"entrypoint": "../bin/" + EXE},
    {"entrypoint": str(binary)},
    {"entrypoint": "bin/" + EXE + " --extra"},
    {"variant": "codex-app-server"},
    {"layoutVersion": True},
    {"layoutVersion": 99},
):
    write(manifest, dict(meta, **bad))
    call("locate", fail=True)
write(manifest, meta)
untrusted = synthetic_exe(project / "bin" / EXE)
write(project / "codex-package.json", meta)
call("locate", CODEX_APP_RUNTIME_CLI_PATH=str(untrusted), fail=True)
custom = synthetic_exe(base / "other toolchain" / EXE)
call("locate", CODEX_APP_RUNTIME_CLI_PATH=str(custom), fail=True)
pin = {"path": str(custom), "sha256": hashlib.sha256(custom.read_bytes()).hexdigest()}
write(user_file, {"cli_pin": dict(pin, path=str(untrusted))})
call("check", fail=True)
write(user_file, {"cli_pin": pin})
assert json.loads(call("locate"))["source"] == "user-sha256"
assert str(custom) not in call("show")
custom.write_bytes(b"unexpected binary change")
call("check", fail=True)
call("locate", fail=True)
write(user_file, {})
write(scripts.parent / "settings.json", dict(defaults, cli_pin=pin))
call("check", fail=True)
print("PASS custom home, manifest entrypoint, unsafe paths, user pin and digest failure")

# These are parser fixtures, independent of the machine running the tests.
win = base / "winget"
target = "aarch64-pc-windows-msvc"
portable = synthetic_exe(win / f"codex-{target}.exe")
write(win / "codex-package.json", dict(meta, target=target, entrypoint=portable.name))
assert package_entry(win, windows=True, winget=True) == portable
msix = base / "bundle"
exe = synthetic_exe(msix / "any" / "codex.exe")
(msix / "AppxManifest.xml").write_text('<Package><Identity Name="OpenAI.Codex"/></Package>')
(msix / "AppxBlockMap.xml").write_text(
    f'<BlockMap><File Name="any\\codex.exe" Size="{exe.stat().st_size}"/></BlockMap>'
)
assert msix_declares(msix, exe)
exe.write_bytes(b"changed")
assert not msix_declares(msix, exe)
app = base / "Apps" / "Renamed.app" / "Contents"
mac = synthetic_exe(app / "Resources/codex")
(app / "Info.plist").write_bytes(plistlib.dumps({"CFBundleIdentifier": "com.openai.codex"}))
assert mac_bundle(mac, [base / "Apps"]) and not mac_bundle(mac, [project])
inner = app / "Resources/codex-cli/CodexCLI.app/Contents"
nested = synthetic_exe(inner / "MacOS/codex")
identifier = {"CFBundleIdentifier": "com.openai.codex.cli", "CFBundleExecutable": "codex"}
for bad in ({"CFBundleIdentifier": "other"}, {"CFBundleExecutable": "other"}):
    (inner / "Info.plist").write_bytes(plistlib.dumps(dict(identifier, **bad)))
    assert not mac_bundle(nested, [base / "Apps"])
(inner / "Info.plist").write_bytes(plistlib.dumps(identifier))
assert mac_bundle(nested, [base / "Apps"]) and not mac_bundle(nested, [project])
(app / "Info.plist").write_bytes(plistlib.dumps({"CFBundleIdentifier": "other"}))
assert not mac_bundle(mac, [base / "Apps"])
assert not mac_bundle(nested, [base / "Apps"])
print("PASS synthetic WinGet, MSIX block map and renamed macOS application bundle")
tmp.cleanup()
