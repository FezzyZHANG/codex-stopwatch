# SPDX-License-Identifier: GPL-3.0-or-later
"""Keep test jobs and the CLI away from the caller's real conversations."""

import os
import shutil
from pathlib import Path


def isolated_env(home):
    env = {
        "PATH": os.environ["PATH"],
        "HOME": str(home),
        "CODEX_HOME": str(home),
        "NO_PROXY": "127.0.0.1,localhost",
    }
    if os.name == "nt":
        for key in ("SystemRoot", "ComSpec", "PATHEXT", "WINDIR", "SystemDrive", "ProgramFiles"):
            if key in os.environ:
                env[key] = os.environ[key]
        env["USERPROFILE"] = str(home)
        for key in ("APPDATA", "LOCALAPPDATA", "TEMP", "TMP"):
            path = Path(home) / key
            path.mkdir(exist_ok=True)
            env[key] = str(path)
    return env


def install(home):
    """Use the same trusted installation layout as the two real entry points."""
    src = Path(__file__).resolve().parents[1] / "skills/stopwatch/scripts"
    dst = home / "skills/stopwatch/scripts"
    shutil.copytree(src, dst, ignore=shutil.ignore_patterns("__pycache__", "*.pyc"))
    shutil.copyfile(src.parent / "settings.json", dst.parent / "settings.json")
    return dst
