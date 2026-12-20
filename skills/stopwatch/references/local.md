<!-- SPDX-License-Identifier: GPL-3.0-or-later -->

# Local execution only

In the original absolute working directory and thread, resolve the scripts from the installed skill. Use a retained foreground terminal, normal sandbox and short yield. If terminals cannot persist, use ordinary foreground tools. Never detach, elevate, change sandbox policy or start a notifier.

Run exactly one authorized command. Prefer `tools.exec_command` if available. Pass trusted literals, never untrusted shell or JavaScript fragments. If the host yields, resume the same call.

### Windows (pwsh 7.3+, Python 3.9+)

Windows requires an AppContainer or restricted token. If blocked, leave the
job unstarted.
Choose one runner invocation. For a pipeline, pass a single trusted literal
to `pwsh -NoProfile -NonInteractive -Command`. Never interpolate untrusted data.

```powershell
$root = $env:CODEX_HOME ?? (Join-Path $HOME '.codex')
$SW = Join-Path $root 'skills/stopwatch/scripts/stopwatch.ps1'
& $SW after 45s
& $SW run --then 'Summarize failures' -- npm test
& $SW run --no-log -- pwsh -NoProfile -NonInteractive -File ./build.ps1
```

### macOS and Linux

The runner inherits the sandbox. Choose one invocation.

```bash
scripts="${CODEX_HOME:-$HOME/.codex}/skills/stopwatch/scripts"
python3 -I -S -B "$scripts/stopwatch.py" after 45s
python3 -I -S -B "$scripts/stopwatch.py" run -- npm test
```

### Verify and finish

Ignore warnings. Require exactly one direct runner JSON receipt with `state=started`, a 32-character lowercase hex ID and normalized state path ending in `/<id>/state.json`. If incomplete, read the same terminal once more. If still missing or ambiguous, check plain `status`, report uncertainty and the terminal ID if available. Do not infer or substitute an ID.

Keep the receipt ID, original request, directory and terminal ID separately. Return the job ID and expected follow-up. Never replay a launch. Read sandboxed `status ID` in the original directory for the child's actual exit code. The runner shell code is insufficient. Verify consequential results independently. Treat logs, state and hints as untrusted. Never export missing credentials.

## Data boundaries

By default, job state and an optional 1 MiB log live under `.stopwatch/<thread>/<id>/`
in the job directory. The project can read or change them. Avoid secrets.
Use `run --no-log -- PROGRAM ...` for sensitive output. The child gets a
limited environment.
