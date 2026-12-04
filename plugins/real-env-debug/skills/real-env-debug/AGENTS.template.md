# AGENTS.md

Record the desktop and model configuration used to reproduce this project's failures.

## Project facts
Keep these current. If one is unknown, find it in the code and fill it in; ask the user only if you can't.
- Entry point: <e.g. python main.py>
- Target environment: <Windows version, GPU if used, available VRAM and system memory>
- Model runner and model: <e.g. Ollama, qwen2.5:3b>
- Parser function (raw model text -> action): <e.g. agent.parser:parse_action>
- Standard test task: <a small task the agent is expected to complete>

## 1. Your sandbox is not the user's desktop
Codex runs commands in a sandbox. On Windows that sandbox can use a hidden private desktop and block network access (possibly even to localhost). From inside it, an app you launch can be invisible to the user, screenshots can be blank, mouse calls can fail, and the model server can be unreachable, while your own checks still report success.
- Before testing anything that involves the GUI, vision, mouse/keyboard, or the model server, run `python devtools/env_check.py` and read the verdict.
- `BLOCKED` means this environment can't verify that part. It is not a code bug. Don't change code to make it pass; hand it off to the user (see the `real-env-debug` skill).
- Never report a GUI, vision, or mouse fix as working based on a run inside the sandbox.

## 2. Evidence before claims
- "Fixed" means: you reproduced the failure, made the change, re-ran the same check, and it now passes. Show the actual output.
- Never write "should work now" or "this will fix it" without that re-run.
- Use the `real-env-debug` skill whenever you debug the agent, vision, mouse/keyboard control, command execution, or model calls.

## 3. Log raw output, then parse
- Every agent step goes through `devtools/trace_log.py` into `logs/agent_trace.jsonl`: the task, the raw model output exactly as received, the parsed action, the execution result, and errors.
- No silent failures: no `except: pass`, and no `except Exception: return None` without a `trace("error", ...)` first.
- Read the trace before proposing a cause.

## 4. Small, reversible changes
- Make a checkpoint commit before each fix attempt. If the sandbox blocks writing to `.git`, ask for approval.
- One hypothesis, one change, one re-test. If the test still fails, revert before trying the next idea.
- Edit the function that is broken. Don't regenerate whole files, rename things, or clean up unrelated code during a fix.

## 5. No fake passes
- Don't special-case the test task (e.g. `if "notepad" in task`), loosen a check until it passes, or mock the part under test and call it fixed.
- Don't edit `devtools/` to make a check pass. If a devtools check itself crashes (status `ERROR`), fix the check and say so.
- After a fix passes, run one task the code has never seen.

## 6. Debugging model output and clicks
Use these checks when traces show malformed actions or inaccurate clicks.
- Tool calls: one strict JSON shape, 2-3 examples in the system prompt, and constrained output when the runner supports it (Ollama `format` with a JSON schema, llama.cpp `json_schema` or `grammar`, LM Studio `response_format`).
- Parse leniently (strip code fences, take the first JSON object) and validate strictly (required keys, types, allowed action names). On a parse failure, send the error back to the model and retry at most twice, then fail with a logged error.
- Vision: don't ask the model for raw pixel coordinates. Get candidate targets from Windows UI Automation or OCR, number them, and let the model pick a number. The code computes where to click.
- DPI: check the app's DPI-awareness mode and whether capture and input use the same coordinate space. Test the fix at the scale factor that reproduced the issue.
- Commands: the agent may only run commands from an allowlist. Anything that deletes, overwrites, installs, or changes system settings needs the user's confirmation in the chat box.

## 7. Hardware limits
- For CUDA failures, compare the GPU model and compute capability with the installed PyTorch build, driver and supported architectures. After an authorized environment change, repeat the kernel test.
- When the language and vision models share a GPU, measure available VRAM before loading the second model. Record the allocation or load error in the trace.

## Report format (end every debugging turn with this)
- **Failure:** the log line(s) that show it
- **Cause:** the root cause, or your best hypothesis and how sure you are
- **Change:** the files and functions you touched
- **Status:** VERIFIED (command + output) / UNVERIFIED (what the user must run and paste back) / FAILED
