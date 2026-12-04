---
name: real-env-debug
description: Use when debugging this project's agent, computer vision, mouse/keyboard control, command execution or local model calls, and before claiming any of those is fixed. Verifies in the real Windows environment with logs and evidence instead of guessing.
---

# Real-environment debugging

"The code ran" is not "the user's agent works". Every claim needs evidence from the environment where the user actually runs the agent. Follow these steps in order.

## 0. Set up the project (once)
This skill's folder ships the tools the steps below rely on. If the project doesn't have them yet:
- Copy `scripts/env_check.py`, `scripts/trace_log.py` and `scripts/parse_replay.py` from this skill's folder into `<project root>/devtools/`. Copy them unchanged.
- If the project root has no `AGENTS.md`, copy `AGENTS.template.md` from this skill's folder there as `AGENTS.md`. If it already has one, ask the user before appending the template's rules to it.
- Then follow the rules in `AGENTS.md` for the rest of the session.

## 1. Check where you are (always first)
Run `python devtools/env_check.py` and act on the result:
- `[BLOCKED] interactive desktop`: you are on a hidden sandbox desktop. Windows you open are invisible to the user, screenshots show the wrong screen or nothing, and mouse calls fail. Don't test or "fix" GUI, vision, or mouse behavior from here; hand those parts off (step 7). You can still test everything that needs no screen: parsing, prompt building, the command allowlist, unit tests.
- `[BLOCKED] local model server`: the model is running, but this sandbox can't reach localhost. Don't rewrite the client code; hand off, or ask the user for network permission.
- `[WARN] DPI scaling`: screenshot pixels and mouse pixels can differ by the scale factor. Rule this out before blaming the model for clicks that land in the wrong place.
- `[FAIL] torch CUDA kernel test`: read the kernel error and compare the installed PyTorch build with the GPU architecture and driver.
- `[WARN] GPU memory`: VRAM is nearly full. A vision model may silently fall back to CPU or fail to load.

## 2. Reproduce with a trace
If the agent doesn't log through `devtools/trace_log.py` yet, wire it in first, before any other change, and change nothing else in that step:

```python
from devtools.trace_log import new_run, trace
new_run(task)                                   # once per user task
trace("raw_model_output", text=reply)           # exactly as received, before parsing
trace("parsed_action", action=action)
trace("exec_result", returncode=p.returncode, stdout=p.stdout, stderr=p.stderr)
trace("error", error=repr(e))                   # in every except block that doesn't re-raise
```

Tkinter swallows exceptions raised in callbacks. If the chat box uses Tkinter, also add:
`from devtools.trace_log import log_exception` and `root.report_callback_exception = log_exception`.

Then run the smallest failing task once and read the last run in `logs/agent_trace.jsonl`.

## 3. Find the last stage that worked
| What the trace shows | Where the problem is | Don't touch yet |
|---|---|---|
| no `task` record | the entry point, or a crash before logging starts | the parser |
| `task`, but no `raw_model_output` | the model call: server unreachable, wrong URL or model name, timeout | the prompts |
| `raw_model_output` is malformed or wrong | the prompt, the output format, or a task too hard for the model | the executor |
| `parsed_action` is fine, `exec_result` shows an error | the executor, paths, permissions, or the sandbox | the prompt |
| `exec_result` is fine, but nothing happens on screen | wrong desktop (sandbox), focus went to another window, DPI mismatch, or the target app runs as admin (Windows silently drops input sent to it) | anything, until env_check passes |
| a `crash` record | read its traceback first | |

If vision returns nothing or garbage, check env_check's GPU memory and torch kernel test before touching the model code.

## 4. Make the failure repeatable
- Parser failures: `python devtools/parse_replay.py <module>:<function>` runs every recorded raw model output through the parser. It needs no GPU, model, or screen, so it works inside the sandbox. Every recorded output must either parse or fail with a clear error.
- Executor failures: call the executor directly with the parsed action from the trace.
- GUI, vision, mouse: verifiable only where env_check shows `[PASS] interactive desktop`. The evidence is the trace plus `python devtools/env_check.py --window "<window title>"` finding the window.

## 5. One hypothesis, one change
- Make a checkpoint commit first.
- Write the hypothesis in one sentence. Change only what tests it, then re-run the same test from step 4.
- Still failing? Revert, then try the next hypothesis. Never stack a fix on top of a failed fix.

## 6. Prove it generalizes
- Run one task you haven't seen and didn't special-case. If "open Notepad" now works, try "open Calculator" or "create test.txt on the Desktop".
- Search your diff for words from the test task ("notepad", the exact prompt). A hit outside test code means you special-cased it. Undo that.

## 7. Hand off what you can't verify
When a part needs the real desktop and env_check says BLOCKED, write this, filled in:

```
UNVERIFIED: needs your real desktop.
In a normal terminal (not Codex), from the project folder, run:
  1. python devtools/env_check.py
  2. <the agent's start command>, then give it the task "<task>"
Share the relevant check and trace lines after removing private task text, credentials, and identifying paths.
```

Finish with the report format from AGENTS.md.
