---
name: watch
description: Check elapsed time and progress during substantial work, stalls or explicit Watch requests. Skip trivial tasks by default.
---

<!-- SPDX-License-Identifier: GPL-3.0-or-later -->

# Watch 2.2.0

At start, read `clock__curr_time` (fallback `Get-Date -AsUTC -Format o` or `date -u`). Keep the first reliable time, estimate including verification, milestones and acceptance criteria in context only. Never infer the start from chat history.

At phase changes, long returns, repeated failures or before expanding scope, compare verified progress with the plan. Reuse a current trusted timestamp or combine a clock read with useful work. Merge coincident checks. Separate user wait time. If timing is unreliable, use milestones alone.

Change methods when retries add no evidence. Keep the baseline and revise remaining time separately. Tie extra work to unmet criteria or concrete risks. Return compact tool summaries and expand only as needed. Preserve required evidence, deadlines, permissions, communication and verification. Never stop on an estimate alone. Do not add timing reports, timers, polling, jobs or saved state for progress checks.

Only with a matching authorized cross-turn receipt for this task, thread and directory, follow [early pickup](references/pickup.md) at natural checkpoints, including before finishing. Skip during callbacks. Otherwise skip all pickup work.
