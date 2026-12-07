# Internals and extending the harness

This page is for people who want to change the harness itself: add a check type, change the agent prompt, or read the state from a script. Changing the harness is the coordinator's job. Commit those changes with a title that starts with `harness:`, and run `harness/test.ps1` before you commit.

## The `harness/` folder

| Path | What it is | Who edits it |
|---|---|---|
| `run.ps1`, `run.sh` | entry point for the commands, calls `lib/machine.py` | rarely edited |
| `config.json` | project config | the coordinator |
| `tasks/*.py` | phase and task data | the coordinator |
| `PLAN.md` | background, decisions, project-specific rules | the coordinator |
| `CONTRACTS.md` | what each check calls and where it reads results, so the implementer understands the checks | the coordinator |
| `prompts/task.md.tmpl` | template for the prompt that `run prompt` prints | the coordinator |
| `lessons.md` | lessons, append-only | `rules.py add` |
| `thresholds.json` | numeric thresholds. Only the `bots` check reads it today, but no task may edit it | the reviewer |
| `approvals/` | approval files | the reviewer only |
| `results/` | result file for each task | the implementer |
| `gates/`, `baseline/` | gate reports, list of existing tests (Unity) | harness commands |
| `tools/fin.sh` | commit, integrate, commit the state | |
| `auto.ps1`, `autoloop.ps1` | run tasks with Claude Code, unattended | |
| `lib/` | source code | the coordinator, through `harness:` commits |
| `tests/` | the harness's own tests | |

## Source code in `lib/`

| File | What it does |
|---|---|
| `machine.py` | the `run ...` commands, task status, status transition rules, saving `state.json` |
| `tasks.py` | reads `tasks/*.py`, applies `PATCH`, validates the data (`validate`), works out each task's file scope |
| `dsl.py` | the `T`, `C`, `cmd`, `doc`... functions. They only build dicts and have no side effects |
| `checks.py` | runs each check type, C-SCOPE, C-RESULT, the common checks, Unity and .NET test runs |
| `approvals.py` | reads and validates approval files, writes the `approval-request.json` template |
| `report.py` | generates `TASKS.md`, `STATUS.md`, gate reports and prompts |
| `bootstrap.py` | the environment checks, the SpacetimeDB `server` command |
| `rules.py` | `lessons.md` and `rules.gen.md` |
| `globs.py` | matches paths against `*` and `**` |
| `project.py` | config defaults |

## Adding a check type

As an example, we add an `http(url, status)` check that calls a URL and compares the status code it returns.

1. In `lib/dsl.py`, add a function that builds the dict:

   ```python
   def http(url, status=200):
       return {"kind": "http", "url": url, "status": status}
   ```

2. In `lib/checks.py`, write the check function:

   ```python
   def check_http(ctx, task, chk):
       cid = f"C-HTTP[{chk['url'][:40]}]"
       try:
           with urllib.request.urlopen(chk["url"], timeout=10) as r:
               code = r.status
       except urllib.error.HTTPError as e:
           code = e.code
       except OSError as e:
           raise CheckError(f"could not call {chk['url']}: {e}")   # code 2: environment error
       ok = code == chk["status"]
       return result(cid, PASS if ok else FAIL, f"status {code}, expected {chk['status']}")
   ```

   Then add `"http": check_http` to the `KINDS` dict at the end of the file.

   The function receives `ctx` (repo root, config, log folder), the task, and the check's dict. It returns `result(id, code, summary, detail)`, where the code is `PASS`, `FAIL` or `PENDING`. When the check cannot run at all, raise `CheckError`. The harness then records code 2 and does not count the attempt.

3. In `lib/report.py`, add a line to `CHECK_LABEL` so `TASKS.md` and the prompt can describe the check:

   ```python
   "http": lambda c: f"call `{c['url']}` returns {c['status']}",
   ```

4. Add a test under `harness/tests/`, run `harness/test.ps1`, and commit with `harness: add http check`.

If you would rather not touch the code, use `cmd` with a small script in your project. Most needs stop there.

## Changing the prompt

`harness/prompts/task.md.tmpl` is plain markdown with placeholders that get filled in when you run `run prompt`:

| Placeholder | Filled with |
|---|---|
| `{{ID}}`, `{{PROJECT}}`, `{{ROOT}}`, `{{BRANCH}}` | task ID, project name, repo path, branch |
| `{{TASK_BLOCK}}` | the task description block, as in `TASKS.md` |
| `{{OWNS}}`, `{{NEW}}`, `{{ALWAYS}}`, `{{FORBIDDEN}}` | files the task may edit, may create, may always write, must not touch |
| `{{CHECKS}}` | the list of checks that must be green |
| `{{RULES_GEN}}` | the rules in `rules.gen.md` |
| `{{REVIEWER}}`, `{{DEVICE}}` | reviewer name, device name |

You can rewrite the template in English if your agent works better in English. The parts the harness generates (the task block, the check descriptions) stay in Vietnamese.

## Reading the state and results from a script

`harness/state.json`:

```json
{
 "version": 1,
 "audits": [{"at": "...", "phase": "AUTH", "tasks": 2, "red": [], "dir": "harness/logs/audit/..."}],
 "tasks": {
  "T-AUTH-02": {
   "status": "integrated",
   "attempts": 1, "extra_attempts": 0, "posts": 2,
   "base": "<base commit>", "commit": "<integration commit>",
   "debt": [],
   "last_check": {"at": "...", "overall": "pending-human", "dir": "harness/logs/T-AUTH-02/2", "errors": [], "pending": ["login-msg"]},
   "history": [{"at": "...", "event": "start"}, {"at": "...", "event": "post", "overall": "red"}]
  }
 }
}
```

Each post writes `harness/logs/<ID>/<n>/verdict.json`:

```json
{"task": "T-AUTH-01", "at": "...", "overall": "green", "errors": [],
 "rows": [{"criterion": 1, "id": "C-CMD[users]", "exit": 0, "summary": "...", "detail": []}]}
```

`criterion` is the criterion number, with `0` for the common checks. Read these files as much as you like, but never write to `state.json` by hand. Use the `mark`, `reopen` and `sync` commands instead.

## Testing the harness after a change

```
powershell -File harness/test.ps1
```

The test suite creates a temporary git repo for each case and runs the real commands. It needs neither Unity nor a server. For larger changes, also run `bash examples/demo.sh` to watch a full cycle.
