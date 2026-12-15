# SPDX-License-Identifier: GPL-3.0-or-later
"""Shared macOS and Linux job backend. The calling Codex terminal owns the sandbox."""

import contextlib
import os
import signal
import sys
import subprocess as sp
import time


def prepare():
    """Let a terminal shutdown unwind the command group and suppress its notice."""

    def interrupted(signum, frame):
        raise InterruptedError("Terminal stopped")

    signal.signal(signal.SIGTERM, interrupted)
    signal.signal(signal.SIGHUP, interrupted)


@contextlib.contextmanager
def command(cmd, output_fd, env):
    proc = sp.Popen(
        cmd, env=env, stdin=sp.DEVNULL, stdout=output_fd, stderr=sp.STDOUT, start_new_session=True
    )
    try:
        yield proc.poll
    finally:
        if proc.returncode is None:
            # The unreaped child pins its PID until wait().
            for sig in (signal.SIGTERM, signal.SIGKILL):
                try:
                    os.killpg(proc.pid, sig)
                except ProcessLookupError:
                    break
                except PermissionError:
                    # Darwin can report EPERM for a group containing only zombies.
                    # Reap only after the last attempted signal, never reuse its PGID.
                    if sys.platform != "darwin" or sig != signal.SIGKILL or proc.poll() is None:
                        raise
                    break
                if sig == signal.SIGTERM:
                    time.sleep(0.3)
            proc.wait()
