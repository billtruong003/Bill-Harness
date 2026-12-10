# Bill Harness

[Tiếng Việt](README.vi.md) · Docs: https://billtruong003.github.io/Bill-Harness/

Bill Harness is a `harness/` folder you copy into a git repo to run planned software projects **continuously and unattended** with AI coding agents (Claude Code, Codex, Gemini CLI, or custom CLI runners) while keeping output quality at or above human-supervised standards.

## What Bill Harness v2 enforces

| Failure mode in unattended AI runs | How Bill Harness v2 stops it |
|---|---|
| Agent claims "done" without running tests, or edits code after a green run | Harness runs checks itself and locks the exact `tree_sha` at `post`. `integrate`/`finish` refuses if any file changed afterward. |
| Agent cheats checks (hardcoded returns, fake mocks, bloated trivial tests) | **Adversarial Reviewer Agent** inspects `git diff base..HEAD` in a fresh isolated session and rejects reward hacking or test bloat. |
| Agent forgets architecture or hallucinates files after compacting | **Hybrid Memory (`harness/memory/index.db`)**: compact Pin memory (`core.md`) + SQLite FTS5 + pluggable Vector Embedding + auto-supersede, strictly capped under ~900 tokens per task. |
| Slow test loops running thousands of tests repeatedly | **Fail-fast + Tiered Ratchet + `tree_sha` cache**: `C-SCOPE`/`C-RESULT` run first (0.2s), `post --dry` caches for `post`, fast task tests run on `post`, group tests on `audit`, full suite on `GATE`. |
| Overnight loop dies on the first red task or flaky test | **Self-healing Autopilot**: retries with compressed error logs, backs off 429/transient errors, quarantines repeat flaky tests (`quarantine.json`), rolls back escalated tasks (saving `failed.patch`) and **skips to independent branches**, writing `MORNING_BRIEF.md`. |
| Agent touches forbidden files or self-approves | `C-SCOPE` enforces strict file ownership (`harness:` commits only exempt files inside `harness/`). Multi-AI provenance blocks approvals committed by any AI co-author trailer. |

No server, no account, no external database. Pure Python stdlib + Git + 1 local SQLite file (`harness/memory/index.db`), with pluggable stack adapters (`unity`, `spacetimedb`, `playwright`, ...).

## Try it in 10 seconds

Needs git and Python 3.9+.

```bash
git clone https://github.com/billtruong003/Bill-Harness.git
cd Bill-Harness
python examples/demo_autopilot.py
```

Runs a full Lights-Out Autopilot simulation on a throwaway repo: preflight → worker writes hardcoded code → Adversarial Reviewer rejects → worker fixes → `finish` integrates → Hybrid Memory records summary + pitfall → `MORNING_BRIEF.md` generated.

For the classic manual/gate workflow demo (needs `pytest` and Git Bash on Windows):

```bash
bash examples/demo.sh
```

## Overnight workflow

1. **Plan & Preflight:** Write tasks in `harness/tasks/*.py`, then run `run preflight --phase P1` and `run init`.
2. **Run unattended:** `run autopilot --phase P1 --budget 50 --runner claude` (supports `claude`, `codex`, `gemini`, `custom`).
3. **Morning review (15 min):** Open `harness/MORNING_BRIEF.md`, approve human checks via `run approve <ID>`, and inspect any escalated task's `DIAGNOSIS.md` + `failed.patch`.

## Documentation

| Part | Pages |
|---|---|
| What and why | [What it is and why](docs/en/01-what-and-why.md) |
| How it works | [How it works](docs/en/02-how-it-works.md) |
| Getting started | [Getting started](docs/en/03-getting-started.md) |
| User guide | [Plan, write tasks, hand out work, check, approve](docs/en/04-user-guide.md) |
| Core concepts | [Core concepts](docs/en/05-core-concepts.md) |
| Reference | [Config](docs/en/06-reference-config.md), [Commands](docs/en/07-reference-commands.md), [Checks](docs/en/08-reference-checks.md), [Extending](docs/en/09-extending.md), [Unity and SpacetimeDB](docs/en/10-unity.md), [Troubleshooting](docs/en/11-troubleshooting.md) |

## Testing the harness itself

```bash
python -m unittest discover -s harness/tests -t harness -v
```

Runs the full 144-test suite (unit, security hardening, fail-fast/cache/quarantine, Hybrid Vector Memory, Adversarial Reviewer, Chaos Autopilot simulations, and Playwright/Unity/SpacetimeDB adapters) on temporary git repos.

## Repo layout

```text
README.md, README.vi.md       this file (EN / VI)
docs/                         bilingual docs site (docs/en, docs/vi, index.html)
examples/demo_autopilot.py    10-second Lights-Out Autopilot v2 demo (cross-platform)
examples/demo.sh              classic manual + gate demo
extras/unity/                 optional Unity helper scripts
harness/                      the folder you copy into your repo
  lib/                        clean core + adapters/ (unity, spacetimedb, playwright)
  memory/core.md              compact Pin memory (index.db auto-created at runtime)
  tests/                      144 automated tests
```
