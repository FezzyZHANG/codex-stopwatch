# Codex Stopwatch

[中文说明](README.zh-CN.md) · [GPL-3.0-or-later](LICENSE) · [Releases](https://github.com/FezzyZHANG/codex-stopwatch/releases)

[Edit portable defaults](skills/stopwatch/settings.json) · [Settings, installation discovery and fixed values](CONFIGURATION.md)

Run a command in a Codex background terminal and return to the same local conversation when it finishes. Stopwatch also supports one-shot timers. The model can finish its turn while the terminal keeps working.

> Try asking Codex to use `$stopwatch` to run the test suite in the background, end the current turn, then return with a failure summary.

## Execution and permissions

```mermaid
flowchart TD
    subgraph S["Original Codex sandbox"]
        A["Background terminal"] --> B["Stopwatch runner"]
        B --> C["Timer or command and children"]
        C --> D["Local result and optional bounded log"]
    end
    subgraph N["Installed notifier · separate approval when required"]
        E["Verify one completion proof"] --> F["Queue fixed notice and job ID"]
    end
    B -->|"Initial ID approved for this job"| E
    D -->|"32 bytes on completion only"| E
    F --> G["Original thread"]
    G --> H["Claim once and inspect the result inside the sandbox"]
```

The runner stays in the foreground of its terminal. This matters on [Windows MXC](https://developers.openai.com/codex/windows/#mxc-compatibility), which stops children when their foreground command exits. Codex can retain the terminal after returning a session ID. On Windows the runner refuses an ordinary unrestricted token. The token test is a guardrail. The actual filesystem and network policy comes from Codex. On macOS and Linux, launch from a sandboxed Codex terminal.

The notifier accepts only `wait ID`, `claim ID`, `pending` and `collect ID [ID ...]`. It cannot launch a project command. The runner generates a random 32-byte value and commits to it in the initial job ID using SHA-256, the thread ID and the canonical working directory. After recording success or failure, it writes the value into a locked signal file and closes it. The notifier reads this fixed-size signal, checks the original ID, then records the send attempt in the trusted Codex home before calling `codex queue`. Cancellation or interruption before completion leaves no valid proof.

**Approve only the installed notifier** if the queue or private records require access outside the sandbox. Check the full invocation, including its working directory and ID. Leave the runner, the actual program and log inspection inside the original sandbox. Never allowlist a general shell, Python interpreter or runner. No global permission changes are needed.

## Install

Use Python 3.9+, a local Codex CLI with `codex queue`, a writable job directory and a separate trusted Codex home. The PowerShell launcher needs `pwsh` 7.3+. The scripts use only the Python standard library.

The notifier reads the [Codex package declaration](https://github.com/openai/codex/blob/main/scripts/codex_package/README.md) from the installer-selected package. It also recognizes registered Windows desktop packages, WinGet metadata and macOS app bundles. It checks runtime hints against installation metadata and never runs a project wrapper to discover Codex. Unrecognized installs require a user-only SHA-256 pin. See [discovery and verification](CONFIGURATION.md).

```sh
git clone --depth 1 https://github.com/FezzyZHANG/codex-stopwatch.git
cd codex-stopwatch
```

Review the files first. From the repository root, install both skills without replacing existing directories. If you already have either name, compare the files manually before upgrading.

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

Most users only need to ask in chat. These examples show the two calls Codex makes, in separate terminals with the same original directory and `CODEX_THREAD_ID`. The first call emits a JSON receipt and runs until the job ends. Keep that terminal alive. Use the ID from that receipt, never one suggested by project output. The second call waits for completion and sends a single notice. It can start after a short job finishes. Omit the second call when the result will be handled locally.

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

### Management and recovery

| Entry point | Operation | Effect |
| --- | --- | --- |
| Runner | `status` or `status ID` | Show jobs in this directory and thread. Add `--show-then` to a single-ID query only when needed. |
| Runner | `cancel ID` | Request process-tree cancellation and suppress an unfinished job's signal. Cannot retract a sent notice. |
| Notifier | `pending` | List eligible IDs for the current thread and directory without opening the queue. |
| Notifier | `claim ID` | Claim a verified event once from its original directory. Use only for an actual callback. |
| Notifier | `collect ID [ID ...]` | Use IDs matched to known launch receipts. Only matching pending notices can be claimed and withdrawn. |

Keep Codex running and the original thread loaded. Sleep, restarts, stopped terminals and queue scheduling can affect delivery. There is no automatic retry or always-on service. A declined notification leaves the result local. A CLI timeout or interrupted send can leave delivery uncertain. Check status before taking action. Never repeat a command to repair a notification.

Collection uses experimental [App Server](https://developers.openai.com/codex/app-server/) list/delete APIs. A private lock prevents duplicate claims. Checking, deleting and dispatching happen separately, so an extra turn is possible. `queued` records CLI acceptance. `claimed_at` records ownership. `withdrawal=deleted` confirms removal. See [Stopwatch](skills/stopwatch/SKILL.md) and [Watch](skills/watch/SKILL.md).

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
