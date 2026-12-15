# SPDX-License-Identifier: GPL-3.0-or-later
"""Find a declared local Codex CLI without running candidates or project wrappers."""

import json
import os
import plistlib
import re
import sys
import xml.etree.ElementTree as ET
from pathlib import Path

from protocol import WINDOWS, home, read_file

EXE = "codex.exe" if WINDOWS else "codex"
MANIFEST = "codex-package.json"


def external(path, workspace):
    if not path.is_absolute() or path.drive.startswith("\\\\") or ".." in path.parts:
        raise ValueError("Expected a local absolute Codex installation path")
    if workspace in path.parents or workspace in path.resolve().parents:
        raise ValueError("Refusing a Codex installation in the job directory")
    return path.resolve()


def package_entry(package, *, windows=WINDOWS, winget=False):
    """Read an official layout-v1 package only after checking its installation root."""
    with read_file(package / MANIFEST) as f:
        raw = f.read(65537)
    if len(raw) > 65536:
        raise ValueError("Codex package manifest too large")
    data = json.loads(raw.decode("utf-8-sig"))
    if (
        not isinstance(data, dict)
        or type(data.get("layoutVersion")) is not int
        or data["layoutVersion"] != 1
        or data.get("variant") != "codex"
    ):
        raise ValueError("Unknown Codex package layout or variant")
    if winget:
        target = data.get("target")
        if not windows or not isinstance(target, str) or not re.fullmatch("[a-zA-Z0-9_-]+", target):
            raise ValueError("Invalid WinGet package target")
        expected = f"codex-{target}.exe"
    else:
        expected = "bin/codex.exe" if windows else "bin/codex"
    # No traversal, shell arguments, URLs or auxiliary program names.
    if data.get("entrypoint") != expected:
        raise ValueError("Unexpected Codex package entrypoint")
    exe = (package / data["entrypoint"]).resolve(strict=True)
    if package not in exe.parents:
        raise ValueError("Codex entrypoint resolves outside its package")
    if not exe.is_file() or not os.access(exe, os.X_OK):
        raise ValueError("Missing or non-executable Codex package entrypoint")
    return exe


def selected_package(base, workspace):
    # Both install.sh and install.ps1 maintain this selector. Do not scan
    # releases or guess names from a version, CPU architecture or target.
    root = base / "packages" / "standalone"
    selector = root / "current"
    if not selector.exists():
        return None
    package = external(selector, workspace)
    if root.resolve() != root or root not in package.parents:
        raise ValueError("Codex package selector points outside the trusted package store")
    return package_entry(package)


def known_folder(csidl):
    import ctypes

    buf = ctypes.create_unicode_buffer(260)
    if ctypes.windll.shell32.SHGetFolderPathW(None, csidl, None, 0, buf) != 0:
        raise OSError("Could not resolve a Windows known folder")
    return Path(buf.value).resolve()


def registered_msix(exe):
    """Confirm OS registration before consulting the signed package's local file list."""
    import ctypes

    if exe.name.lower() != "codex.exe":
        return False
    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    for root in exe.parents:
        if not root.name.casefold().startswith("openai.codex_"):
            continue
        buf = ctypes.create_unicode_buffer(32768)
        size = ctypes.c_uint(len(buf))
        if kernel.GetPackagePathByFullName(root.name, ctypes.byref(size), buf) != 0:
            continue
        if Path(buf.value).resolve() != root:
            continue
        return msix_declares(root, exe)
    return False


def msix_declares(root, exe):
    manifest = ET.parse(root / "AppxManifest.xml")
    identity = manifest.find("{*}Identity")
    if identity is None or identity.get("Name") != "OpenAI.Codex":
        return False
    entry = exe.relative_to(root).as_posix().casefold()
    size = str(exe.stat().st_size)
    with (root / "AppxBlockMap.xml").open("rb") as block_map:
        for _, node in ET.iterparse(block_map, events=("start",)):
            if (
                node.tag.rsplit("}", 1)[-1] == "File"
                and node.get("Name", "").replace("\\", "/").casefold() == entry
            ):
                return node.get("Size") == size
    return False


def mac_bundle(exe, applications):
    """Use the bundle identity instead of an app display name."""
    if not any(base in exe.parents for base in applications):
        return False
    if exe.match("Contents/Resources/codex"):
        contents = exe.parents[1]
    elif exe.match("Contents/Resources/codex-cli/CodexCLI.app/Contents/MacOS/codex"):
        inner = exe.parents[1]
        with (inner / "Info.plist").open("rb") as f:
            bundle = plistlib.load(f)
        if (
            bundle.get("CFBundleIdentifier") != "com.openai.codex.cli"
            or bundle.get("CFBundleExecutable") != exe.name
        ):
            return False
        contents = inner.parents[3]
    else:
        return False
    if contents.parent.suffix != ".app":
        return False
    with (contents / "Info.plist").open("rb") as f:
        return plistlib.load(f).get("CFBundleIdentifier") == "com.openai.codex"


def application(exe):
    if WINDOWS:
        if registered_msix(exe):
            return "windows-msix"
        if not exe.parent.name.casefold().startswith("openai.codex_"):
            return None
        roots = [
            known_folder(0x1C) / "Microsoft/WinGet/Packages",  # LocalAppData
            known_folder(0x26) / "WinGet/Packages",  # Program Files
        ]
        if exe.parent.parent in roots and package_entry(exe.parent, winget=True) == exe:
            return "winget-manifest"
    elif sys.platform == "darwin" and mac_bundle(
        exe, [Path("/Applications"), Path.home() / "Applications"]
    ):
        return "macos-bundle"
    return None


def discover():
    workspace = Path.cwd().resolve()
    supplied = os.environ.get("CODEX_APP_RUNTIME_CLI_PATH")
    install_dir = os.environ.get("CODEX_INSTALL_DIR")
    candidate = None
    if supplied or install_dir:
        hint = Path(supplied) if supplied else Path(install_dir) / EXE
        candidate = external(hint, workspace)
        if not candidate.is_file() or not os.access(candidate, os.X_OK):
            raise ValueError("The declared Codex CLI is unavailable")
        source = application(candidate)
        if source:
            return source, candidate

    # A separate CODEX_HOME can be used by an isolated thread. Only follow
    # an existing host hint to the OS user's original selected package.
    selected = selected_package(home(), workspace)
    if selected and (candidate is None or candidate == selected):
        return "standalone-manifest", selected
    if candidate is not None:
        profile = known_folder(0x28) if WINDOWS else Path.home()
        original = profile.resolve() / ".codex"
        if original != home() and original in candidate.parents:
            selected = selected_package(original, workspace)
            if selected and candidate == selected:
                return "standalone-manifest", selected
    if WINDOWS and candidate is None:
        # WinGet's visible command is a link to its registered portable package.
        link = known_folder(0x1C) / "Microsoft/WinGet/Links" / EXE
        if link.is_file():
            exe = external(link, workspace)
            if application(exe) == "winget-manifest":
                return "winget-manifest", exe
    raise ValueError(
        "No verified Codex CLI. Check the selected package or set a user-only cli_pin."
    )
