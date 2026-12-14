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

Read the built-in clock (`clock__curr_time`) at the start. If unavailable, use the system clock (`date -u`). Keep the start time, a rough duration range, expected milestones and concrete completion criteria in the active task context only. Include verification in the estimate. If joining mid-task, use the first reliable observation as the start of the measured interval. Never reconstruct timing from chat logs.

## Check progress

Read the clock again at phase changes, after a long operation returns, when failures repeat, and before broadening an investigation. Combine coincident checks. Compare elapsed time with the original estimate and compare verified results with the milestones expected by now. Distinguish waiting for user input from active work. If time is unavailable or inconsistent, use milestone evidence alone.

1. **On track.** Continue the current approach when results support it.
2. **Stalled.** If retries yield the same failure and no new evidence, stop repeating them even if time remains. Identify the bottleneck and choose a different diagnostic or method that can change the outcome.
3. **Over estimate with progress.** When useful work continues, estimate the remaining effort separately. Keep the original baseline intact and complete the required checks.
4. **Drifting.** Before expanding scope, identify which unmet requirement the detour addresses. Drop unrelated work and return to the next unmet criterion.

Use timing only for internal adjustments. Add no timing reports or self-check messages. Preserve required communication, user deadlines, authorization boundaries, scope, quality and verification. Never stop solely because an estimate elapsed. Do not create timers, polling loops, background jobs or persistent records for this skill.

## Early pickup of Stopwatch results

At an existing progress checkpoint, including just before finishing substantial work,
check for local Stopwatch jobs in this thread. If the thread directory exists, load
the installed stopwatch skill once and run the following from the active turn.
Skip this step if Stopwatch is absent or while verifying a normal callback.

```bash
SW="$HOME/.codex/skills/stopwatch/scripts/stopwatch.py"
if [ -n "$CODEX_THREAD_ID" ] && [ -d "$HOME/.codex/stopwatch/$CODEX_THREAD_ID" ] && [ -f "$SW" ]; then
    python3 "$SW" collect
fi
```

No output means no work. For each returned job, handle its verified result once
in this turn under the original authorization, respecting newer instructions.
It is already claimed. Never call --claim again for it. Process any records
printed even if a later RPC failed. If the queue cannot be checked, leave
unclaimed work to normal callbacks. Don't wait, poll, or start another timer.
