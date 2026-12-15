#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Validate the shipped defaults and optional user settings. No shell or network I/O."""

import hashlib
import hmac
import json
import os
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
from discovery import discover  # noqa: E402
from protocol import folder, home, read_file  # noqa: E402

sys.path.pop(0)

# Editable defaults live in settings.json. This file enforces their safety limits.
LIMITS = {
    "log_limit_bytes": (0, 16 * 1024**2),
    "followup_limit_bytes": (0, 4096),
    "command_poll_ms": (50, 5000),
    "timer_poll_ms": (50, 5000),
    "notice_poll_ms": (50, 5000),
    "queue_timeout_seconds": (1, 120),
    "rpc_timeout_seconds": (1, 60),
    "queue_page_size": (1, 100),
}
FIELDS = {*LIMITS, "workspace_directory", "omit_environment"}
# No inherited Codex identity, cloud/API credentials, proxy secrets, Python
# import overrides, Node preload options or shell initialization hooks.
COMMAND_ENV = (
    "PATH",
    "HOME",
    "USER",
    "LOGNAME",
    "LANG",
    "LC_ALL",
    "LC_CTYPE",
    "TZ",
    "TMPDIR",
    "TEMP",
    "TMP",
    "SYSTEMROOT",
    "WINDIR",
    "SYSTEMDRIVE",
    "PATHEXT",
    "COMSPEC",
    "USERPROFILE",
    "USERNAME",
    "HOMEDRIVE",
    "HOMEPATH",
    "APPDATA",
    "LOCALAPPDATA",
    "PROGRAMDATA",
    "PROGRAMFILES",
    "PROGRAMFILES(X86)",
    "PROGRAMW6432",
    "PROCESSOR_ARCHITECTURE",
    "NUMBER_OF_PROCESSORS",
    "CODEX_SANDBOX_NETWORK_DISABLED",
)


def unique(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("Duplicate settings key")
        result[key] = value
    return result


def read_json(path):
    with read_file(path) as f:
        raw = f.read(16385)
    if len(raw) > 16384:
        raise ValueError("Settings exceed 16 KiB")
    data = json.loads(raw.decode("utf-8-sig"), object_pairs_hook=unique)
    if not isinstance(data, dict):
        raise ValueError("Expected a JSON object")
    return data


def validate(values):
    if set(values) != FIELDS:
        raise ValueError("Unexpected or missing settings. See the repository configuration guide.")
    for key, (minimum, maximum) in LIMITS.items():
        if type(values[key]) is not int or not minimum <= values[key] <= maximum:
            raise ValueError(f"{key} must be an integer in {minimum}..{maximum}")
    name = values["workspace_directory"]
    if not isinstance(name, str) or not re.fullmatch(
        r"\.stopwatch(?:-[a-z0-9][a-z0-9_-]{0,23})?", name
    ):
        raise ValueError("Use .stopwatch or .stopwatch-<short-lowercase-name>")
    omitted = values["omit_environment"]
    if not isinstance(omitted, list) or any(k not in COMMAND_ENV for k in omitted):
        raise ValueError("omit_environment can only remove known variables")
    if len(set(omitted)) != len(omitted):
        raise ValueError("Duplicate variable in omit_environment")
    return values


def user_file():
    return home() / "stopwatch" / "settings.json"


def installed():
    return home() / "skills" / "stopwatch" == ROOT


def load():
    values = validate(read_json(ROOT / "settings.json"))
    pin = None
    if installed():
        try:
            folder(home(), "stopwatch")
            overrides = read_json(user_file())
        except FileNotFoundError:
            overrides = {}
        if "cli_pin" in overrides:
            pin = overrides.pop("cli_pin")
            if (
                not isinstance(pin, dict)
                or set(pin) != {"path", "sha256"}
                or not isinstance(pin["path"], str)
                or not isinstance(pin["sha256"], str)
                or not re.fullmatch("[a-fA-F0-9]{64}", pin["sha256"])
            ):
                raise ValueError("cli_pin needs an absolute path and a SHA-256 digest")
            validate_cli_path(pin["path"])
        values.update(overrides)
        validate(values)
    return values, pin


def runtime_settings():
    try:
        return load()
    except (ValueError, OSError, RecursionError) as exc:
        sys.exit(f"Invalid Stopwatch settings: {exc}")


def validate_cli_path(value):
    candidate = Path(value)
    expected = "codex.exe" if os.name == "nt" else "codex"
    if (
        not candidate.is_absolute()
        or candidate.name.lower() != expected
        or ".." in candidate.parts
        or candidate.drive.startswith("\\\\")
        or Path.cwd().resolve() in candidate.parents
    ):
        raise ValueError(
            "The pinned Codex CLI must be an absolute local path outside this workspace"
        )
    return candidate


def pinned_cli(pin):
    # Never take an executable path from a job, project settings or CLI argument.
    candidate = validate_cli_path(pin["path"])
    if candidate.resolve(strict=True) != candidate or not os.access(candidate, os.X_OK):
        raise ValueError("Point cli_pin at the actual Codex executable")
    digest = hashlib.sha256()
    with read_file(candidate) as f:
        for chunk in iter(lambda: f.read(1024**2), b""):
            digest.update(chunk)
    if not hmac.compare_digest(digest.hexdigest(), pin["sha256"].lower()):
        raise ValueError("Pinned CLI digest mismatch. Review the binary before updating the pin.")
    return str(candidate)


def resolve_cli(pin):
    if pin:
        return "user-sha256", Path(pinned_cli(pin))
    return discover()


def main(args):
    if args == ["init"]:
        if (
            not installed()
            or home() == Path.cwd().resolve()
            or Path.cwd().resolve() in home().parents
        ):
            raise ValueError("Initialize only from a trusted user installation outside the project")
        values = validate(read_json(ROOT / "settings.json"))
        folder(home(), "stopwatch", create=True)
        with user_file().open("x", encoding="utf-8") as f:
            f.write(json.dumps(values, indent=2) + "\n")
        print(user_file())
        return
    if args not in (["show"], ["check"], ["locate"]):
        raise ValueError("Expected check, show, locate or init")
    values, pin = load()
    if args == ["locate"]:
        method, path = resolve_cli(pin)
        print(json.dumps({"source": method, "executable": str(path)}))
    elif args == ["check"]:
        if pin:
            pinned_cli(pin)
        print("Settings OK")
    else:
        print(json.dumps({"settings": values, "cli_pinned": pin is not None}, indent=2))


if __name__ == "__main__":
    if os.name == "nt":
        sys.stdout.reconfigure(encoding="utf-8")
        sys.stderr.reconfigure(encoding="utf-8")
    try:
        main(sys.argv[1:])
    except (ValueError, OSError, RecursionError) as exc:
        sys.exit(f"settings: {exc}")
