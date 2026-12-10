# How it works

This page gives you the big picture. The whole doc set uses one example: **Bookshelf**, a small Python service for storing books. The Bookshelf team wants to add login. Lan is the reviewer, and the coding goes to Claude Code.

## Three roles

| Role | What it does | In Bookshelf |
|---|---|---|
| Coordinator | Plans the work, writes tasks and checks, runs the harness commands | Lan, or a Claude Code session given this role |
| Implementer | Does the work of one task, within that task's file scope | Claude Code |
| Reviewer | Looks at what a machine can't check, signs off on each phase | Lan (the name in `reviewer` in the config) |

One person can hold all three roles. The roles exist to make clear who may change what: the implementer only edits the files of its own task, the coordinator edits tasks and checks, and only the reviewer writes approval files.

## The pieces

```
 harness/tasks/*.py             harness/config.json
 phase, task, criteria, check   project name, reviewer, options
            │                          │
            └────────────┬─────────────┘
                         ▼
              harness/run.ps1  (or run.sh)
              next · start · post · integrate · audit ...
                 │                │                 │
                 ▼                ▼                 ▼
        harness/state.json   harness/logs/     harness/STATUS.md
        state of each        result of each    TASKS.md, REPORT.md
        task                 grading run       (generated reports)
                         ▲
                         │ reads
        harness/approvals/<ID>.json   written and committed by the reviewer
```

- **Task data** (`harness/tasks/*.py`): each file is one phase. It's written in Python so you can use a few short helpers like `T(...)`, `C(...)` and `cmd(...)`, but the content is just data: the harness reads the file and runs none of your logic.
- **Check**: the way to prove a criterion. The most common one is `cmd(...)`: run a command, exit code 0 means pass. There are also doc checks, pending-human checks, video checks and more (see [Check types](08-reference-checks.md)).
- **`state.json`**: the status of each task, its red count, and the commit it started from. This file is committed with the repo.
- **`logs/`**: every grading run gets its own folder with the results and the output of each command. This folder doesn't go into git.
- **Reports**: `STATUS.md` (overview), `TASKS.md` (every task), `gates/<PHASE>/REPORT.md` (the phase sign-off report). All are generated from the data, so don't edit them by hand.

## The steps a task goes through

```
todo ──start──▶ running ──post──┬──▶ green ─────────────integrate──▶ integrated
                   ▲            │
                   │            ├──▶ pending-human ──integrate──▶ integrated, with "review debt"
                   │            │     (waiting for reviewer)      (a phase gate must be approved first)
                   │            │
                   │            └──▶ red ──fix, post again──▶ ...
                   │                  │
                   │                  └──3rd red──▶ escalated (stuck)
                   └────────reopen (a human decides)────┘
```

1. `start` opens the task. The harness checks whether the task may be opened (its dependencies are done, the git working tree is clean, and so on), then records the current commit as the **base commit**.
2. The implementer does the work, writes the result file `harness/results/<ID>.md`, and commits.
3. `post` grades the task: it runs every check, compares the changed files with the task's scope, then records the new status.
4. `integrate` (or `run finish`) verifies that `tree_sha` matches the green `post` and marks the task done at the current commit.

## What happens when `post` runs

1. If an earlier `post --dry` passed and the workspace `tree_sha` has not changed, real `post` reuses that cached verdict instead of re-running heavy tests.
2. **Fail-fast (normal tasks)**: runs **C-SCOPE** and **C-RESULT** first (~0.2s) — if either fails, it stops immediately before running heavy tests. (Gates always run every check.)
3. Runs each criterion's checks (filtered by `fast` / `group` / `full` tier) plus config and adapter generic checks.
4. Checks **Test Budget** (warns if newly added test lines exceed the task size budget).
5. Combines results: any red or errored check makes the task **red**; no red but pending-human items makes it **pending-human**; otherwise **green**.
6. Writes logs under `harness/logs/<ID>/<n>/`, records `tree_sha`, and updates `state.json`.

Each check returns one of four codes. The code tells you whose problem it is:

| Code | Meaning | Who handles it |
|---|---|---|
| 0 | Pass | |
| 1 | Red: the task's work isn't right yet | the implementer |
| 2 | Error: the check couldn't run (missing tool, server down) | the coordinator fixes the environment. This post doesn't count as a red attempt |
| 3 | Pending-human | the reviewer |

`post --dry` does exactly the same thing but writes no status and counts no attempt. The implementer uses it to check their own work before submitting.

## Order of work

Tasks are arranged on three levels:

- **Phase**: a stage with a goal, for example "AUTH: users can log in". Each phase ends with a gate task, where the reviewer signs off.
- **Group**: a number within the phase. Tasks in the same group may not touch the same files, so they can be done in parallel. A later group waits for the tasks it depends on in earlier groups.
- **Dependencies**: a task states explicitly which tasks must be done before it.

In Bookshelf, phase AUTH has four tasks:

```
group 1   T-AUTH-01    store users, hash passwords
group 2   T-AUTH-02    login API              (needs T-AUTH-01)
          T-AUTH-03    login docs             (needs T-AUTH-01, touches none of T-AUTH-02's files)
group 3   T-AUTH-GATE  gate: Lan tries it out and signs off
```

`run next` only suggests tasks that are ready, and `run start` refuses a task that isn't ready and tells you why.

Next: [Getting started](03-getting-started.md).
