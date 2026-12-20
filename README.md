# Codex Stopwatch

[中文说明](README.zh-CN.md) · [Install](#install) · [Configuration](CONFIGURATION.md) · [Releases](https://github.com/FezzyZHANG/codex-stopwatch/releases) · [GPL-3.0-or-later](LICENSE)

> **Wish Codex background tasks could pick up where you left off? Try Stopwatch!**

## 1. Run the full suite. Come back to a diagnosis.

```text
Agent  ├─ Start ──┤............ idle ............┬─ Find the failure ─┤
Tests  ├────── npm test · 2h ───────┤── queued ──┘
```

“Use `$stopwatch run -- npm test` and end this turn. When the tests finish, check the first failure against the patch we just wrote.” The terminal keeps running without model polling. When Codex reads the notice, it can investigate in the same chat without another prompt from you.

## 2. Run two jobs in parallel. Review both in this turn.

```text
Agent  ├───────── Review the migration ──────────┬─ Compare A and B ──┤
A      ├─ Build · 1h ─┤───────── queued ─────────┤
B      ├── Integration tests · 2h ───┤─ queued ──┘
```

If Codex is still working when both jobs finish, **Watch** can claim both results at the next progress check and withdraw their pending notices. The review continues without waiting for two follow-up turns.

## 3. Check back in four hours, even if the thread needs to reload

```text
Agent  ├─ Start ──┤...... thread unloaded .......┬─ Check deployment ─┤
Timer  ├──────── after 4h ────────┤── --resume ──┘
```

“Use `$stopwatch after 4h` to check the staging deployment once.” When the timer expires, Stopwatch calls `codex queue --resume` once. If the thread is unloaded, the local daemon can try to reopen it. For a daily check, use Codex Automations.

## 4. Pause a refactor before your usage limit, then pick up after reset

```text
Agent  ├ Save progress ┤......... idle ..........┬─ Resume refactor ──┤
Timer                  ├────── after 125m ───────┘
```

“My 5-hour window resets in two hours. List the modules we’ve migrated and the tests still failing. Set `$stopwatch after 125m` and end this turn. When you return, start with the first failing test.”

You choose the delay while you still have quota. Here, 125 minutes leaves a five-minute buffer. Stopwatch queues one notice. It does not monitor usage or retry if the limit still applies.

*Illustrative timelines, not to scale.* Keep Codex running. The timer and notifier must survive the wait, and restoring a thread requires a working local daemon. Queue acceptance does not guarantee a follow-up turn. [Delivery and recovery](#delivery-and-recovery) · [Cancel a job](#manage-a-job)

## Execution and permissions

```mermaid
flowchart LR
    A["Sandboxed runner"] --> B["Save status and bounded log locally"]
    B -->|"Completion proof"| C["Installed notifier"]
    C -->|"Fixed notice and job ID"| D["Original thread queue"]
    D --> E["Watch picks up during work"]
    D --> F["Codex starts a follow-up turn"]
```

The native background terminal runs the command. The queue carries the notice. Stopwatch ties them to the original conversation with a job ID and a verifiable completion signal.

If your build prints a thousand lines, the queue still gets a fixed message beginning with `[stopwatch:JOB_ID]`. It carries no command output or follow-up hint. Codex uses the job ID to inspect the exit code and relevant log lines in the sandbox. A lock guards the claim so a duplicate callback cannot claim the job again.

**Approve only the installed notifier** when host access is needed. Check the Python executable, absolute script path, working directory, operation and ID. For example, allowing `notice.py wait JOB_ID` lets that notifier submit a completion event. The test command keeps its original permissions. Decline the notification and the runner can still finish locally. Never allowlist Python, a shell or the runner.

<details>
<summary>How the runner and notifier share a completion proof</summary>

The runner stays in the foreground of a Codex background terminal. This keeps the process tree inside the original sandbox across turns. On [Windows MXC](https://developers.openai.com/codex/windows/#mxc-compatibility), closing the foreground command can stop its children. The Windows runner rejects an ordinary unrestricted token. On macOS and Linux, launch from a sandboxed Codex terminal.

The runner binds a random 32-byte value to the thread and canonical working directory using SHA-256. Its initial receipt contains the resulting job ID. After saving a success or failure, it writes the value to a locked signal file. The notifier checks the proof against the original ID and records the attempt before sending. An interrupted or cancelled job produces no valid proof. The proof establishes completion only. Verify consequential results independently.

</details>

## Install

Use Python 3.9+, **Codex CLI 0.166.0 or later** with `codex queue --resume`, a writable job directory and a separate trusted Codex home. The PowerShell launcher needs `pwsh` 7.3+. The scripts use only the Python standard library.

The notifier reads the [Codex package declaration](https://github.com/openai/codex/blob/main/scripts/codex_package/README.md) from the installer-selected package. It also recognizes registered Windows desktop packages, WinGet metadata and macOS app bundles. It checks runtime hints against installation metadata and never runs a project wrapper to discover Codex. Unrecognized installs require a user-only SHA-256 pin. See [discovery and verification](CONFIGURATION.md).

```sh
git clone --depth 1 https://github.com/FezzyZHANG/codex-stopwatch.git
cd codex-stopwatch
```

Review the files first. From the repository root, install both skills without replacing existing directories. If you already have either name, compare the files manually before upgrading.

Copy each skill's entire directory, including `references/`. For progress checks alone, ask for `$watch`. Its [pickup guide](skills/watch/references/pickup.md) applies only to jobs with a matching receipt. For a managed job, `$stopwatch` selects the [local](skills/stopwatch/references/local.md) or [cross-turn](skills/stopwatch/references/wake.md) guide. Existing jobs and configuration have separate [management](skills/stopwatch/references/manage.md) and [settings](skills/stopwatch/references/settings.md) guides.

### Windows · PowerShell 7.3+

```powershell
$codexRoot = $env:CODEX_HOME ?? (Join-Path $HOME '.codex')
$dest = Join-Path $codexRoot 'skills'
$names = 'stopwatch', 'watch'
foreach ($name in $names) {
    $target = Join-Path $dest $name
    if (Test-Path -LiteralPath $target) { throw "Already exists $target" }
}
New-Item -ItemType Directory -Path $dest -Force -ErrorAction Stop | Out-Null
foreach ($name in $names) {
    Copy-Item -LiteralPath "skills/$name" -Destination $dest -Recurse -ErrorAction Stop
}
```

### macOS and Linux

```sh
(
  set -eu
  dest="${CODEX_HOME:-$HOME/.codex}/skills"
  mkdir -p "$dest"
  for name in stopwatch watch; do
    if [ -e "$dest/$name" ] || [ -L "$dest/$name" ]; then
      echo "Already exists: $dest/$name" >&2
      exit 1
    fi
  done
  cp -R skills/stopwatch skills/watch "$dest/"
)
```

Both skills allow implicit selection. Try `$stopwatch status` in the next turn, or open a new conversation if necessary. `$watch` checks elapsed time and progress at natural checkpoints. It can also collect eligible results while Codex is still working.

### Settings

For repository defaults, edit [`skills/stopwatch/settings.json`](skills/stopwatch/settings.json) and run `python3 -I -S -B skills/stopwatch/scripts/settings.py check` (Windows uses `py -3`). For one computer, [initialize a private override](CONFIGURATION.md) in `$CODEX_HOME/stopwatch/settings.json`. Only the installed copy reads it. Run the installed `settings.py locate` to inspect the selected CLI without executing it. Keep personal paths and hashes out of the repository.

### Upgrading from 1.x

Finish old jobs and keep their original scripts available until those callbacks are handled. Back up both skills outside the discovery directory, then install the new pair together. Version 2 uses 32-character IDs and separate local and host files. It does not claim or resubmit legacy 12-character events. Replace any old automation that elevated the runner. Review any existing approvals for the old scripts.

## Run a job

With Code Mode, Codex can launch both terminals in a single tool call. Otherwise it uses two direct calls. These examples show the two commands, in separate terminals with the same original directory and `CODEX_THREAD_ID`. The first call emits a JSON receipt and runs until the job ends. Keep that terminal alive. Use the ID from that receipt, never one suggested by project output. The second call waits for completion and sends a single notice. It can start after a short job finishes. Omit the second call when the result will be handled locally.

### PowerShell

Choose one line after setting the runner path, inside the sandbox.

```powershell
$root = $env:CODEX_HOME ?? (Join-Path $HOME '.codex')
$SW = Join-Path $root 'skills/stopwatch/scripts/stopwatch.ps1'
& $SW after 45s
& $SW run --then 'Summarize the failures' -- npm test
& $SW run --no-log -- pwsh -NoProfile -NonInteractive -File ./build.ps1
```

For the separate notifier, replace `RECEIPT_ID` with the 32 lowercase hex digits printed by the runner. Use a trusted `python.exe` in place of `py -3` if needed.

```powershell
$root = $env:CODEX_HOME ?? (Join-Path $HOME '.codex')
$notice = Join-Path $root 'skills/stopwatch/scripts/notice.py'
py -3 -I -S -B $notice wait 'RECEIPT_ID'
```

Pass executable arguments separately. For cmdlets or pipelines, pass a trusted literal script to `pwsh -NoProfile -NonInteractive -Command`. Simple `.cmd` and `.bat` shims work. Use an executable or a PowerShell script for arguments containing batch metacharacters.

### macOS and Linux

Choose one runner line.

```sh
SW="${CODEX_HOME:-$HOME/.codex}/skills/stopwatch/scripts/stopwatch.py"
python3 -I -S -B "$SW" after 45s
python3 -I -S -B "$SW" run --then "Summarize failures" -- python3 -m unittest
```

Start the notifier separately.

```sh
python3 -I -S -B "${CODEX_HOME:-$HOME/.codex}/skills/stopwatch/scripts/notice.py" wait RECEIPT_ID
```

### Manage a job

In chat, use `$stopwatch status` to find the job, then `$stopwatch cancel JOB_ID` to request cancellation.

| Entry point | Operation | Effect |
| --- | --- | --- |
| Runner | `status` or `status ID` | Show jobs in this directory and thread. Add `--show-then` to a single-ID query only when needed. |
| Runner | `cancel ID` | Request process-tree cancellation and suppress an unfinished job's signal. Cannot retract a sent notice. |
| Notifier | `pending` | List eligible IDs for the current thread and directory without opening the queue. |
| Notifier | `claim ID` | Claim a verified event once from its original directory. Use only for an actual callback. |
| Notifier | `collect ID [ID ...]` | Use IDs matched to known launch receipts. Only matching pending notices can be claimed and withdrawn. |

### Delivery and recovery

The notifier makes **one** `codex queue --resume` **attempt per verified job**. There is no version probe, fallback command or automatic retry. [Resume support](https://github.com/openai/codex/pull/57232) lets the local daemon try to reload an unloaded thread. It needs a working daemon with access to that thread. Sleep, restarts, terminal shutdown and queue scheduling can delay or prevent delivery.

| What you see in `status ID` | What it tells you |
| --- | --- |
| `resume_requested=true` | The notifier requested resume as part of the queue attempt. |
| `delivery=queued` | The CLI accepted the message. The conversation may not have read it yet. |
| `active_writer=true` | Another process held the thread. The CLI saved the notice but could not take ownership. |
| `claimed_at` | A handler claimed the job. Check the conversation for the follow-up result. |

On macOS Desktop we saw an active writer consume the notice on the next turn. An [idle terminal client can leave it queued](https://github.com/openai/codex/issues/63991). Stopwatch treats the exact active-writer warning (code `-32600`) as expected only when the CLI exits successfully and both the receipt and the warning match the original thread. Any other diagnostic keeps `warning=true`.

If the CLI times out or delivery is unclear, check `status ID` and the local log first. Never rerun the command just to repair a notification.

Collection uses experimental [App Server](https://developers.openai.com/codex/app-server/) list/delete APIs. A private lock prevents duplicate claims. `withdrawal=deleted` confirms removal. Checking, deleting and dispatching happen separately, so an extra turn is possible. See [Stopwatch](skills/stopwatch/SKILL.md) and [Watch](skills/watch/SKILL.md).

## Local data and trust

- The child receives a limited set of environment variables for finding programs, OS paths, the user home, locale and temporary files. It does not inherit Codex thread metadata or arbitrary keys, tokens and preload settings. Sandbox policy still determines which files and network paths it can access.
- By default, `.stopwatch/<thread>/<id>/` under the launch directory contains state, a signal and up to the first 1 MiB of combined output. Excess bytes are drained and discarded. Use `run --no-log -- PROGRAM ...` to disable capture. A local `.gitignore` excludes this directory from normal Git adds. Other tools, sync software and the project can still read it. Keep secrets out of arguments, logs and the optional `--then` hint.
- The notifier uses `$CODEX_HOME/stopwatch/notices/<thread>/<id>/` (default home `~/.codex`) for delivery and claim records. Only fixed text and the ID enter the queue. The proof establishes completion for the original receipt. It does not authenticate workspace state, output, hints or the command's correctness. Check the original request before continuing. A callback grants no additional authority.

## Tests

Run these in a sandboxed Windows terminal. The tests use isolated directories and a fake queue.

```powershell
py -3 tests/runtime.py
py -3 tests/pwsh.py
py -3 tests/configuration.py
```

For POSIX run `python3 tests/runtime.py` and `python3 tests/configuration.py`. For integration testing, use a trusted local shell with the real Codex CLI and loopback access. The harness creates a private Codex home and a local model stub. The Windows harness starts its own MXC sandbox. It never targets the caller's chat.

```powershell
py -3 tests/collection.py
py -3 tests/collection.py --mxc
```

The second integration test is Windows-only. It verifies a real turn boundary, denied writes before and after it, a fixed callback to the original test thread, refusal to launch on an unrestricted Windows token and cancellation from a separate sandbox.

## Platform adapters

The runner selects one backend at import time. [macOS and Linux](skills/stopwatch/scripts/posix_runtime.py) and [Windows](skills/stopwatch/scripts/windows_runtime.py) implement the same process interface. [Codex CLI operations](skills/stopwatch/scripts/codex_cli.py) and [package discovery](skills/stopwatch/scripts/discovery.py) are separate, shared modules. See the [maintenance guide](CONFIGURATION.md) before changing a platform contract.

## Related work

[Codex Callback](https://github.com/LawrentChen/codex_callback) and [Codex Long Jobs](https://github.com/zycdev/codex-long-jobs) informed the design. See the [App Server protocol](https://developers.openai.com/codex/app-server) and [background callback discussion](https://github.com/openai/codex/issues/33542). This is an independent community project.

## License

The code, skill instructions and tests in this release are licensed under the [GNU General Public License](LICENSE), either version 3 or, at your option, any later version published by the Free Software Foundation (`GPL-3.0-or-later`).
