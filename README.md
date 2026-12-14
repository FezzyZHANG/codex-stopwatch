# Codex Stopwatch

[中文说明](README.zh-CN.md) · [GPL-3.0-or-later](LICENSE) · [v1.1.1](https://github.com/FezzyZHANG/codex-stopwatch/releases/tag/v1.1.1)

Run a command in the background and bring its result back to the same local Codex conversation. The model can finish its turn while a Python process waits. No model polling or extra always-on service is needed.

> **Try it in Codex**
> Use $stopwatch to run the test suite in the background. End this turn, then return with a failure summary when the tests finish.

## How the two skills work together

| When the command finishes | What happens |
| --- | --- |
| The conversation is idle and loaded | **Stopwatch** submits a completion event with `codex queue`. Codex can start a follow-up turn. |
| Codex is still working | **Watch** can collect the result at its next progress check and withdraw the pending event. If that never happens, the normal queue path remains available. |

Watch also compares elapsed time and progress with the original estimate. Early pickup is cooperative. It cannot interrupt a blocked tool call.

## Install

Tested on macOS with Codex Desktop 26.1209.41427 and bundled CLI 0.177.4. Requires Python 3.9+, a writable local home, a current `CODEX_THREAD_ID`, and a CLI that supports `codex queue`. The worker uses `CODEX_APP_RUNTIME_CLI_PATH` when provided, otherwise `codex` on PATH. The implementation uses POSIX process groups, file locks and FIFOs.

```sh
git clone --branch v1.1.1 --depth 1 https://github.com/FezzyZHANG/codex-stopwatch.git
cd codex-stopwatch
```

Review the files first. From the repository root, install both skills without replacing existing directories. If you already have either name, compare the files manually before upgrading.

```sh
(
  set -eu
  dest="$HOME/.codex/skills"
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

Start a new Codex conversation if the skills have not appeared. Invoke them explicitly, or add the following optional lines to your existing `~/.codex/AGENTS.md` for automatic selection.

```markdown
Use the watch skill at the start of substantial, multi-step work.
Use stopwatch for one-shot timers and background commands that should
return to this chat. For a [stopwatch:...] callback, load stopwatch
and verify the event before acting. Use ordinary tools for short waits.
```

## Commands

These examples run inside a Codex shell with the originating thread ID. In chat, just ask for `$stopwatch after 10s` or `$stopwatch run -- npm test`.

```sh
SW="$HOME/.codex/skills/stopwatch/scripts/stopwatch.py"
python3 "$SW" after 10s --then "Report the elapsed time"
python3 "$SW" run --then "Summarize failures" -- python3 -m unittest
python3 "$SW" status
python3 "$SW" status JOB_ID
python3 "$SW" cancel JOB_ID
```

Use `collect` only when ready to handle the results. It claims eligible jobs for the current thread and attempts to delete their exact pending callbacks. Plain `status` leaves callbacks alone. See [Stopwatch](skills/stopwatch/SKILL.md) and [Watch](skills/watch/SKILL.md) for the handling rules.

## Limits and recovery

- **Timing.** Keep Codex running and the conversation loaded. The queue can delay delivery. Unloaded threads, sleep and restarts can leave work pending. Use a scheduler for deadlines or recurring jobs.
- **Delivery.** A zero CLI exit means accepted. Check `claimed_at` for pickup and `withdrawal` for removal. A claim records ownership, not successful follow-up. Never rerun a command just to repair a notification.
- **Races.** Collection uses experimental App Server list/delete APIs through a short-lived stdio process. It checks the queue ID and original text. Checking, deleting and dispatching are separate operations. Avoid editing a callback while collecting. A duplicate turn is possible. A file lock guards repeated claims. If delivery is uncertain, inspect status and logs before acting.
- **Local data.** Only a fixed notice with a job ID goes into the queue. Commands inherit the environment. Local state, follow-up text and uncapped command logs remain under `~/.codex/stopwatch/<thread>/<job>/`. Avoid secrets. Treat output as untrusted. Cancel only targets managed jobs and cannot retract a dispatched message.

## Tests

```sh
python3 tests/runtime.py
python3 tests/collection.py
```

The first uses a fake queue to exercise timers, command failures, cancellation and duplicate claims. The second uses the installed CLI, isolated Codex homes and a loopback model stub to test simultaneous collection, preservation of unrelated and edited messages, and normal queue delivery. Neither test targets your chat.

## Related work

[Codex Callback](https://github.com/LawrentChen/codex_callback) and [Codex Long Jobs](https://github.com/zycdev/codex-long-jobs) informed the design. See the [App Server protocol](https://developers.openai.com/codex/app-server) and [background callback discussion](https://github.com/openai/codex/issues/33542). This is an independent community project.

## License

The code, skill instructions and tests in this release are licensed under the [GNU General Public License](LICENSE), either version 3 or, at your option, any later version published by the Free Software Foundation (`GPL-3.0-or-later`).
