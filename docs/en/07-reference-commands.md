# Commands

`run` means `powershell -File harness/run.ps1` on Windows and `sh harness/run.sh` on macOS/Linux. Both invoke `python harness/lib/cli.py`. Every command exits 0 on success and 1 on refusal/error unless noted.

## Task data & pre-flight

| Command | What it does |
|---|---|
| `run validate [--json]` | validates `harness/tasks/*.py`. Exits 1 on errors |
| `run preflight [--phase AUTH] [--json]` | pre-flight check before overnight runs: `validate` + `bootstrap env` + warnings for missing `expect`, oversized `L` tasks, or pre-existing tests |
| `run missing [--scope AUTH]` | lists criteria without checks |
| `run init` | initializes `state.json` |
| `run sync [--dry] [--force]` | syncs added/dropped tasks into `state.json` |
| `run report` | generates `TASKS.md`, `STATUS.md`, `rules.gen.md` |

## Unattended overnight execution (Autopilot)

| Command | What it does |
|---|---|
| `run autopilot [--phase AUTH] [--budget 50] [--task-budget 15] [--runner claude\|codex\|gemini\|custom] [--model ...] [--no-review] [--review-rounds 2] [--timeout 1800]` | runs ready tasks continuously: fresh session + Hybrid Memory → Worker → Mechanical Gate → Adversarial Reviewer → auto-retry with compressed errors → clean rollback & skip-and-continue on escalated tasks → group auto-audit → `harness/MORNING_BRIEF.md` |

## Per-task commands

| Command | What it does |
|---|---|
| `run next [--phase AUTH] [--max 1] [--dry] [--json]` | lists tasks ready to start |
| `run start ID` | starts a task and records base commit |
| `run prompt ID` | prints task prompt with bounded Hybrid Memory (works even without `rules.gen.md`) |
| `run post ID [--dry] [--all] [--no-cache] [--tier fast\|group\|full] [--batch] [--json]` | grades a task (fail-fast `C-SCOPE`/`C-RESULT` first; reuses `post --dry` cache when `tree_sha` is unchanged). Exits 0 green, 1 red/escalated, 3 pending-human |
| `run integrate ID` | marks task integrated after verifying clean tree and matching `tree_sha` |
| `run finish ID "description" [--coauthor "..."]` | pure Python (replaces `fin.sh`): checks `tree_sha`, commits task changes, runs `integrate`, commits `state.json`, and saves task summary into Hybrid Memory |
| `run approve ID [--key K --note "..."]` | interactive (or flagged) reviewer sign-off: writes `harness/approvals/<ID>.json` and creates a clean commit with no AI trailer |
| `run reopen ID --reason "..." [--base HEAD]` | grants an extra attempt to an escalated task |
| `run mark ID not-applicable --reason "..."` | retires a task |
| `run adopt ID[,ID2] --commit <sha> --reason "..."` | adopts pre-harness work after verifying its checks pass |

## Tracking, Hybrid Memory & Quarantine

| Command | What it does |
|---|---|
| `run status [--phase AUTH] [--json]` | phase progress overview |
| `run audit [--phase AUTH] [--batch] [--json]` | reruns `group`-tier checks for integrated tasks and updates review debt |
| `run gate AUTH` | writes `harness/gates/AUTH/REPORT.md` |
| `run mem search "<query>" [--top 5] [--kind ...] [--json]` | Hybrid Search (SQLite FTS5 + Vector Embedding) across project memory |
| `run mem add --kind summary\|pitfall\|decision\|diagnosis --topic T --title "..." --body "..." [--files ...] [--tags ...]` | stores a memory item (auto-supersedes earlier items with the same topic) |
| `run mem stats [--json]` | displays active/superseded counts and vector status |
| `run mem migrate-lessons` | imports active entries from `lessons.md` into `index.db` |
| `run mem reindex` | rebuilds FTS5 index and embeddings for active items |
| `run quarantine list [--json]` / `run quarantine clear <name>` | lists or clears flaky tests in `harness/quarantine.json` |
| `run lesson add\|gen\|lint` | manages `harness/lessons.md` and `rules.gen.md` |

## Environment & Adapters

| Command | What it does |
|---|---|
| `run bootstrap [--stage env\|server\|device]` | runs core + active adapter environment checks |
| `run server start\|status\|publish` | `spacetimedb` adapter |
| `run baseline` | `unity` adapter: captures baseline tests for `C-REGRESS` |

## Testing the harness itself

```bash
python -m unittest discover -s harness/tests -t harness -v
```
