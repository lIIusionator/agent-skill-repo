"""Append-only step log for the agent loop: logs/agent_trace.jsonl, one JSON object per line.

    from devtools.trace_log import new_run, trace
    new_run(task)                                   # once per user task
    trace("raw_model_output", text=reply)           # exactly as received, BEFORE parsing
    trace("parsed_action", action=action)
    trace("exec_result", returncode=p.returncode, stdout=p.stdout, stderr=p.stderr)
    trace("error", error=repr(e))                   # in every except block that doesn't re-raise

Uncaught exceptions (main thread and other threads) are logged as stage "crash".
Tkinter chat box: root.report_callback_exception = log_exception
Set AGENT_TRACE to log somewhere else. Self-test: python devtools/trace_log.py
"""
import json
import os
import sys
import threading
import time
import traceback
import uuid
from pathlib import Path

LOG = Path(os.environ.get("AGENT_TRACE", "logs/agent_trace.jsonl"))
MAX = 20000  # chars per string field, so an accidental base64 screenshot can't bloat the log
_lock = threading.Lock()
_run = None


def new_run(task=None):
    """Start a new run id; every trace() after this is tagged with it."""
    global _run
    _run = uuid.uuid4().hex[:8]
    trace("task", task=task)
    return _run


def trace(stage, **data):
    for k, v in data.items():
        if isinstance(v, str) and len(v) > MAX:
            data[k] = v[:MAX] + f"...<cut {len(v) - MAX} chars>"
    line = json.dumps({"t": time.strftime("%Y-%m-%dT%H:%M:%S"), "run": _run, "stage": stage, **data},
                      ensure_ascii=False, default=repr)
    try:
        with _lock:
            LOG.parent.mkdir(parents=True, exist_ok=True)
            with LOG.open("a", encoding="utf-8") as f:
                f.write(line + "\n")
    except OSError as e:  # a broken log must not kill the agent, but it must not be silent either
        print(f"[trace_log] can't write {LOG}: {e}", file=sys.stderr)


def log_exception(exc_type, exc, tb, thread=None):
    trace("crash", thread=thread, error=repr(exc), tb="".join(traceback.format_exception(exc_type, exc, tb)))


def _main_hook(exc_type, exc, tb, _prev=sys.excepthook):
    log_exception(exc_type, exc, tb)
    _prev(exc_type, exc, tb)


def _thread_hook(args, _prev=threading.excepthook):
    log_exception(args.exc_type, args.exc_value, args.exc_traceback, thread=getattr(args.thread, "name", None))
    _prev(args)


sys.excepthook = _main_hook
threading.excepthook = _thread_hook

if __name__ == "__main__":
    import tempfile

    LOG = Path(tempfile.mkdtemp()) / "agent_trace.jsonl"
    new_run("self-test")
    trace("raw_model_output", text="x" * (MAX + 5))
    trace("parsed_action", action={"not_json": object()})
    t = threading.Thread(target=lambda: 1 / 0, name="worker")
    t.start()
    t.join()
    recs = [json.loads(line) for line in LOG.read_text(encoding="utf-8").splitlines()]
    assert [r["stage"] for r in recs] == ["task", "raw_model_output", "parsed_action", "crash"], recs
    assert len({r["run"] for r in recs}) == 1
    assert recs[1]["text"].endswith("<cut 5 chars>") and "ZeroDivisionError" in recs[3]["tb"]
    print(f"trace_log OK -> {LOG}")
