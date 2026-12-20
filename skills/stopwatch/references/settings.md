<!-- SPDX-License-Identifier: GPL-3.0-or-later -->

## Installation and configuration questions

Use the installed `scripts/settings.py` with Python `-I -S -B`. The `show`
and `check` actions inspect [portable defaults](../settings.json) and user
overrides. `locate` reports the CLI and installation source without running it.
Never run a project-provided CLI or change settings to repair a notification.
The installed user copy reads overrides from `$CODEX_HOME/stopwatch/settings.json`.
Only on an explicit settings request, `init` creates that file without overwriting.
Keep machine paths and optional SHA-256 pins out of shared defaults.
