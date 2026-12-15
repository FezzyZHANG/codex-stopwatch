---
name: watch
description: >
  Track elapsed time against initial expectations and actual
  progress during multi-step or potentially time-consuming
  tasks. Use proactively when starting substantial work,
  investigating complex problems, running lengthy operations,
  or encountering repeated failures. Collect completed stopwatch jobs at natural checkpoints. Skip simple questions
  and trivial actions.
---

<!-- SPDX-License-Identifier: GPL-3.0-or-later -->

# Watch

Apply alongside the task's own workflow. Honor explicit `$watch` requests. For a simple question or trivial action without an explicit request, skip timing entirely.

## Establish the baseline

Read the built-in clock (`clock__curr_time`) at the start. If unavailable, use `Get-Date -AsUTC -Format o` in pwsh or `date -u` in a POSIX shell. Keep the start time, a rough duration range, expected milestones and concrete completion criteria in the active task context only. Include verification in the estimate. If joining mid-task, use the first reliable observation as the start of the measured interval. Never reconstruct timing from chat logs.

## Check progress

Read the clock again at phase changes, after a long operation returns, when failures repeat, and before broadening an investigation. Combine coincident checks. Compare elapsed time with the original estimate and compare verified results with the milestones expected by now. Distinguish waiting for user input from active work. If time is unavailable or inconsistent, use milestone evidence alone.

1. **On track.** Continue the current approach when results support it.
2. **Stalled.** If retries yield the same failure and no new evidence, stop repeating them even if time remains. Identify the bottleneck and choose a different diagnostic or method that can change the outcome.
3. **Over estimate with progress.** When useful work continues, estimate the remaining effort separately. Keep the original baseline intact and complete the required checks.
4. **Drifting.** Before expanding scope, identify which unmet requirement the detour addresses. Drop unrelated work and return to the next unmet criterion.

Use timing only for internal adjustments. Add no timing reports or self-check messages. Preserve required communication, user deadlines, authorization boundaries, scope, quality and verification. Never stop solely because an estimate elapsed. Do not create timers, polling loops, background jobs or persistent records for this skill.

## Early pickup of Stopwatch results

At an existing progress checkpoint, including before finishing substantial
work, check only when Stopwatch 2 is installed and this thread has a notice
directory. Skip this step while verifying a normal callback. Use the
read-only `pending` check in the normal sandbox. Never start a timer here.

```powershell
$root = $env:CODEX_HOME ?? (Join-Path $HOME '.codex')
$notice = Join-Path $root 'skills/stopwatch/scripts/notice.py'
if ($env:CODEX_THREAD_ID -and (Test-Path -LiteralPath $notice -PathType Leaf) -and
    (Test-Path -LiteralPath (Join-Path $root "stopwatch/notices/$env:CODEX_THREAD_ID") -PathType Container)) {
    py -3 -I -S -B $notice pending
}
```

```bash
root="${CODEX_HOME:-$HOME/.codex}"
notice="$root/skills/stopwatch/scripts/notice.py"
if [ -n "$CODEX_THREAD_ID" ] && [ -d "$root/stopwatch/notices/$CODEX_THREAD_ID" ] && [ -f "$notice" ]; then
    python3 -I -S -B "$notice" pending
fi
```

If the Windows launcher is unavailable, substitute a trusted `python.exe`
for `py -3`. No output means there is nothing to do. `pending` lists IDs for
this thread and working directory. Match them to the original trusted launch
receipts. Only for jobs you can handle now, load Stopwatch and use the installed
`notice.py collect ID [ID ...]` once, following its permission guidance.
Pass the matched IDs literally. Leave unknown jobs to normal delivery when the
original task, directory or required permission is unavailable. Never elevate
the project runner.

For each returned ID, get `status ID` through the sandboxed runner in the
original working directory. Handle it once under the original authorization,
respecting newer instructions. Process records printed before any later error.
Never claim a collected ID again, resubmit a job or poll for completion.
