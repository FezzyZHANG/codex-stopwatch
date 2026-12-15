# SPDX-License-Identifier: GPL-3.0-or-later
"""Native Windows command execution inside the caller's foreground sandbox."""

import _winapi as api
import contextlib
import ctypes
import msvcrt
import os
import subprocess as sp
from ctypes.wintypes import BOOL, DWORD, HANDLE, LPCWSTR
from pathlib import Path

kernel = ctypes.WinDLL("kernel32", use_last_error=True)
CREATE_SUSPENDED = 0x00000004


def _function(name, result, *args):
    fn = getattr(kernel, name)
    fn.argtypes = args
    fn.restype = result
    return fn


create_job = _function("CreateJobObjectW", HANDLE, ctypes.c_void_p, LPCWSTR)
assign_job = _function("AssignProcessToJobObject", BOOL, HANDLE, HANDLE)
terminate_job = _function("TerminateJobObject", BOOL, HANDLE, DWORD)
resume_thread = _function("ResumeThread", DWORD, HANDLE)


def checked(value):
    if not value:
        raise ctypes.WinError(ctypes.get_last_error())
    return value


def prepare():
    """Fail closed on an ordinary host token, even if sandbox env flags remain set."""
    security = ctypes.WinDLL("advapi32", use_last_error=True)
    token, container, size = HANDLE(), DWORD(), DWORD()
    # TOKEN_QUERY, TokenIsAppContainer. Older Codex sandboxes use restricted tokens.
    checked(security.OpenProcessToken(HANDLE(-1), 0x0008, ctypes.byref(token)))
    try:
        checked(
            security.GetTokenInformation(
                token, 29, ctypes.byref(container), ctypes.sizeof(container), ctypes.byref(size)
            )
        )
        if not container.value and not security.IsTokenRestricted(token):
            raise PermissionError(
                "Stopwatch requires a sandboxed Windows terminal. Do not elevate the runner."
            )
    finally:
        api.CloseHandle(token.value)


def resolve(name):
    # Older Windows shutil.which() prepends cwd. Only search the supplied PATH.
    paths = [""] if os.path.dirname(name) else filter(None, os.get_exec_path())
    native = (".com", ".exe", ".bat", ".cmd")
    extensions = (os.environ.get("PATHEXT") or ";".join(native)).lower().split(";")
    suffixes = [ext for ext in extensions if ext in native]
    if Path(name).suffix.lower() in (*native, ".ps1"):
        suffixes = [""]
    for directory in paths:
        base = os.path.join(directory.strip('"'), name)
        for ext in suffixes:
            if os.path.isfile(base + ext):
                return base + ext
    return None


def command_line(cmd):
    path = resolve(cmd[0])
    if not path:
        raise FileNotFoundError(cmd[0])
    path = os.path.abspath(path)
    ext = Path(path).suffix.lower()
    if ext == ".ps1":
        return command_line(["pwsh.exe", "-NoProfile", "-NonInteractive", "-File", path, *cmd[1:]])
    if ext in (".bat", ".cmd"):
        # npm and similar tools ship cmd shims. Never interpolate arbitrary
        # shell syntax or environment expansions into the batch command.
        args = [path, *cmd[1:]]
        if any(c in arg for arg in args for c in '"%&|<>^!\r\n'):
            raise ValueError("Use an executable or a pwsh script for complex batch arguments")
        shell = os.path.join(os.environ["SYSTEMROOT"], "System32", "cmd.exe")
        quoted = " ".join(f'"{arg}"' for arg in args)
        return shell, f'"{shell}" /d /s /v:off /c "{quoted}"'
    return path, sp.list2cmdline([path, *cmd[1:]])


def start_command(cmd, job, output_fd, env):
    exe, line = command_line(cmd)
    with open(os.devnull, "rb") as src:
        stdin = msvcrt.get_osfhandle(src.fileno())
        stdout = msvcrt.get_osfhandle(output_fd)
        os.set_handle_inheritable(stdin, True)
        os.set_handle_inheritable(stdout, True)
        info = sp.STARTUPINFO(
            dwFlags=sp.STARTF_USESTDHANDLES,
            hStdInput=stdin,
            hStdOutput=stdout,
            hStdError=stdout,
            lpAttributeList={"handle_list": [stdin, stdout]},
        )
        # Hold the initial thread until the child is in our job. No worker
        # locks, control handles or Codex credentials are passed to it.
        try:
            proc, thread, _, _ = api.CreateProcess(
                exe, line, None, None, True, CREATE_SUSPENDED, env, None, info
            )
        finally:
            os.set_handle_inheritable(stdout, False)
    try:
        checked(assign_job(job, proc))
        if resume_thread(thread) == 0xFFFFFFFF:
            raise ctypes.WinError(ctypes.get_last_error())
        return proc
    except BaseException:
        try:
            api.TerminateProcess(proc, 1)
        finally:
            api.CloseHandle(proc)
        raise
    finally:
        api.CloseHandle(thread)


@contextlib.contextmanager
def command(cmd, output_fd, env):
    with contextlib.ExitStack() as stack:
        job = checked(create_job(None, None))
        stack.callback(api.CloseHandle, job)
        proc = start_command(cmd, job, output_fd, env)
        stack.callback(api.CloseHandle, proc)

        def poll():
            result = api.WaitForSingleObject(proc, 0)
            if result == api.WAIT_OBJECT_0:
                return api.GetExitCodeProcess(proc)
            if result != api.WAIT_TIMEOUT:
                raise OSError("Unexpected Windows wait result")
            return None

        try:
            yield poll
        finally:
            # Also close any descendants holding the output pipe open.
            checked(terminate_job(job, 1))
            api.WaitForSingleObject(proc, api.INFINITE)
