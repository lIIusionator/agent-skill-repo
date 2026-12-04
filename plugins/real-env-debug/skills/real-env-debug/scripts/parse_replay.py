#!/usr/bin/env python3
"""Replay every recorded raw model output through your parser: real failures become a regression test.

Needs no GPU, model or screen, so it runs fine inside Codex's sandbox.
    python devtools/parse_replay.py agent.parser:parse_action [--trace logs/agent_trace.jsonl]

The parser must take one argument (the raw text) and raise, or return None, on failure.
Exit code 1 if any recorded output fails to parse.
"""
import argparse
import importlib
import json
import sys
from pathlib import Path


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("parser", help="module:function, e.g. agent.parser:parse_action")
    ap.add_argument("--trace", default="logs/agent_trace.jsonl")
    ap.add_argument("--stage", default="raw_model_output", help="trace stage holding the raw text")
    ap.add_argument("--field", default="text", help="field holding the raw text")
    args = ap.parse_args()
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(errors="replace")

    module, _, func = args.parser.partition(":")
    if not func:
        sys.exit("parser must look like module:function, e.g. agent.parser:parse_action")
    sys.path.insert(0, str(Path.cwd()))
    parse = getattr(importlib.import_module(module), func)

    samples = []
    for line in Path(args.trace).read_text(encoding="utf-8").splitlines():
        try:
            rec = json.loads(line)
        except json.JSONDecodeError:
            continue
        if rec.get("stage") == args.stage and isinstance(rec.get(args.field), str):
            samples.append(rec)
    if not samples:
        sys.exit(f"no '{args.stage}' records with a '{args.field}' field in {args.trace}")

    fails = 0
    for i, rec in enumerate(samples, 1):
        raw = rec[args.field]
        try:
            out = parse(raw)
            if out is None:
                raise ValueError("parser returned None")
            print(f"PASS #{i} run={rec.get('run')} -> {out!r:.150}")
        except Exception as e:
            fails += 1
            print(f"FAIL #{i} run={rec.get('run')} {type(e).__name__}: {e}\n     raw: {raw!r:.300}")
    print(f"\n{len(samples) - fails}/{len(samples)} recorded outputs parsed")
    return 1 if fails else 0


if __name__ == "__main__":
    sys.exit(main())
