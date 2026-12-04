# Agent Skill Repo

A Codex plugin marketplace maintained by [lIIusionator](https://github.com/lIIusionator). Choose a plugin to compare competing answers, verify a code change, or debug a Windows desktop agent.

## Install

Register this marketplace once with a Codex CLI that has the `plugin` command.

```sh
codex plugin marketplace add lIIusionator/agent-skill-repo --ref main
```

Run the install command for each plugin you want.

```sh
codex plugin add arena-skill@agent-skill-repo
codex plugin add agentic-loopself@agent-skill-repo
codex plugin add real-env-debug@agent-skill-repo
```

To verify installation, run `codex plugin list --marketplace agent-skill-repo --json`. Under `installed`, look for the plugin you chose with both `installed` and `enabled` set to `true`.

## Arena

Give several agents the same task with different reasoning strategies. Each pair critiques and revises its answers, then an independent judge scores the match. Arena returns the winning answer and keeps the bracket under `.arena/` in your working directory. It requires Python 3.8 or newer, a writable workspace, and Codex subagents that can share files.

Example prompt — “Use Arena with `--agents 2` to compare two plans for migrating this configuration file.”

| Competitors | Flag | Rounds | Expected subagent calls |
| ---: | --- | ---: | ---: |
| 2 | `--agents 2` | 1 | 7 |
| 16 | `--quick` | 4 | 91 |
| 100 | Default | 7 | 595 |

These calls use your Codex allowance. Comparing the winner against a previous answer adds one call. Retries can add more. To estimate a run without starting it, ask Codex to plan an Arena tournament and specify the number of competitors.

Ported from Jake Schincariol’s MIT-licensed Arena skill. [Original project](https://github.com/Jakeschincariol/arena-skill) · [License](plugins/arena-skill/LICENSE)

## Agentic Loopself

Use Agentic Loopself to implement, debug, or refactor code against observable requirements. It inspects the affected callers and tests, runs focused checks, and uses failures to guide the next edit. It uses the repository’s own toolchain, so checks require the same build and test dependencies as the project.

Example prompt — “Use Agentic Loopself to fix the failing parser test. Reproduce the failure first and show which checks pass after the fix.”

The package credits Lunaris as its author. [Skill instructions](plugins/agentic-loopself/skills/agentic-loopself/SKILL.md)

## Real-Env Debug

Trace a Windows desktop agent from model output through action parsing to execution. The plugin supplies Python scripts for environment checks, JSONL tracing, and replaying saved model responses through your parser. Setup copies these helpers into the project’s `devtools/` directory. Desktop input and capture checks require an interactive Windows session. GPU and local model checks use the hardware, libraries, and services available on that machine.

Example prompt — “Use Real-Env Debug to find out why my Windows agent reports success but never opens Notepad.”

The package credits Yaccho as its author. [Skill instructions](plugins/real-env-debug/skills/real-env-debug/SKILL.md) · [License](plugins/real-env-debug/LICENSE)

## Support and policies

[Get help or report an issue](https://github.com/lIIusionator/agent-skill-repo/issues) · [Privacy policy](PRIVACY.md) · [Terms of service](TERMS.md)
