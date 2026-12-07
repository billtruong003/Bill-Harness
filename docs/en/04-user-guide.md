# User guide

This page walks through one full Bookshelf phase, from planning to Lan's sign-off. The output snippets are real harness output from running this example. Commands are written as `run <command>` (how to create the `run` function is in [Getting started](03-getting-started.md#0-prerequisites)).

The harness prints its messages in Vietnamese. The output below is kept exactly as you will see it, with an English gloss next to it.

## 1. Planning

### Writing PLAN.md

`harness/PLAN.md` is what the implementer reads before every task. An agent that loses its context halfway through also rereads it. Fill in what someone new to the project would need to know:

- Context: what the product does, the tech stack, how to run the tests. For example: "Bookshelf is a Python 3.11 service, tested with `python -m pytest`".
- Settled decisions: "Passwords are hashed with pbkdf2, no third-party libraries (Lan, 02/12)".
- Project-specific rules: "Never log user emails".
- Verified facts: things that were actually tried, with their source. Agents tend to trust their own memory over the docs, so this section states clearly what has been measured.

Don't track progress in PLAN.md. Progress lives in `STATUS.md`, which is generated automatically.

### Splitting into phases

A phase is a stage with a checkable goal that ends with a sign-off session. Bookshelf starts with AUTH (login), and only then moves on to BOOKS (add, edit, delete books). Each phase lives in its own file `harness/tasks/NN_<name>.py`.

Keep phases small: 2 to 6 tasks is about right. A long phase takes a long time to reach sign-off, and bugs sit around longer.

## 2. Writing tasks

This is T-AUTH-02 in the file `10_auth.py`:

```python
T("T-AUTH-02", "Login API", "AUTH", 2, "M", deps=["T-AUTH-01"],
  owns=["bookshelf/app.py"], new=["tests/test_login.py"],
  work="Add a login(email, password) function to bookshelf/app.py: on success return a token, on failure return a 401 error "
       "with a clear message.",
  criteria=[
      C("A wrong password returns 401",
        cmd("python -m pytest -v tests/test_login.py", name="login",
            expect="test_wrong_password_401 PASSED")),
      C("The error message is easy to understand", manual("login-msg", "Log in with a wrong password, read the error message")),
  ]),
```

The first five arguments, in order, are: ID, title, phase, group, size.

- The **ID** has the form `T-<PHASE>-<2 or 3 digits>`, except the gate, which is `T-<PHASE>-GATE`.
- **Group**: tasks in the same group may not touch the same files. A task that depends on another must be in a later group.
- **Size**: S, M or L. Anything bigger than L should be split.
- **`deps`**: tasks that must be done first.
- **`owns`**: existing files the task may edit. **`new`**: files the task creates. **`removes`**: files the task deletes or moves away. You can use `*` (within one folder) and `**` (across folders).
- **`work`**: the work to do, written the way you would brief a colleague. **`avoid`**: what must not be done.
- **`criteria`**: a list of `C(criterion text, check...)`. A criterion without a check blocks the whole phase (see below).

### Writing checks with teeth

A check with teeth is a check that only passes when the work is really done. Two common gaps:

- `cmd("python -m pytest tests/test_login.py")` passes if any test in the file passes, even an empty one like `def test_ok(): pass`. Add `expect` to require that the output contains the exact test name: `expect="test_wrong_password_401 PASSED"`. If that test hasn't been written or doesn't pass, the check goes red. If the command still exits 0, the message is `thoát 0 nhưng thiếu chữ '...' trong output` (exited 0 but the output lacks '...').
- A check that only tests whether a file exists passes when the agent creates an empty file. A doc check should require section names: `doc("docs/auth.md", "login(", "Error codes")`.

Some things a machine can't check. For those, use `manual(key, note)`: the task stops in the pending-human state until the reviewer approves item `key`. The note should be one concrete action ("log in with a wrong password, read the error message"), not a vague phrase ("check the quality").

All check types are in [Check types](08-reference-checks.md).

### Validating the data

```
> run validate
4 task, 1 phase, 0 ý tưởng, 0 lỗi dữ liệu
> run missing
0 tiêu chí chưa có check (0 thuộc phase đã armed)
```

(4 tasks, 1 phase, 0 ideas, 0 data errors. 0 criteria without a check, 0 of them in an armed phase.)

`validate` prints each error with its task ID. `missing` lists criteria that have no check yet. If a phase has `"armed": True` and still has criteria without checks, no task in that phase can be opened. You can draft a phase first with `"armed": False`, writing the criteria first and filling in the checks later.

When you're done editing the task file, commit it with a subject line starting with `harness:`.

## 3. Handing out work

### Opening a task

```
> run next --phase AUTH
đang chạy: không; còn 1 chỗ
  mở được: T-AUTH-01  [AUTH/1, S]  Store users, hash passwords
> run start T-AUTH-01
T-AUTH-01 đang chạy từ edc8aaf1
```

(Running: none; 1 slot free. Ready to open: T-AUTH-01. T-AUTH-01 running from edc8aaf1.)

`start` refuses when a task isn't ready, and says why: it's still waiting on another task, the phase isn't armed, another open task touches the same file, or the git working tree isn't clean. `edc8aaf1` is the base commit: every change after this commit is counted against T-AUTH-01. `start` writes to `state.json`. Commit that file before handing out the work (`git commit -am "harness: start T-AUTH-01"`) so the implementer starts from a clean tree.

### Getting the prompt

```
> run prompt T-AUTH-01
## Vai trò

Bạn thi hành đúng một task: T-AUTH-01, trong project Bookshelf ...
```

(Role. You implement exactly one task: T-AUTH-01, in project Bookshelf ...)

`prompt` prints a complete set of instructions: the work to do, the criteria and checks, the files it may edit and create, the files it must not touch, the result file it has to write, the lessons recorded so far, and when it must stop and report. The template is `harness/prompts/task.md.tmpl`, and you can edit it.

Give these instructions to the implementer. With Claude Code, the simplest way is:

> Do task T-AUTH-01. Run `powershell -File harness/run.ps1 prompt T-AUTH-01` and follow it exactly. Run `post --dry` yourself until it's green, commit, don't integrate.

### Telling the agent the repo's rules

Add the following to the `CLAUDE.md` at the repo root (or the equivalent instructions file of the agent you use). The agent reads it every time it opens the repo:

```markdown
## Harness

Work goes through `harness/`. Read `harness/PLAN.md` and run `powershell -File harness/run.ps1 status` before starting.

- One task at a time: `run.ps1 next` → `start <ID>` → do the work → `post <ID> --dry` → `post <ID>` → `bash harness/tools/fin.sh <ID> "description"`.
- Only edit files inside the task's scope (`run.ps1 prompt <ID>` prints the scope). If you need another file, stop and ask.
- Never create, edit or commit `harness/approvals/`. Don't edit `harness/thresholds.json`.
- Never loosen a criterion to get green. If a check looks wrong, stop and report.
- Changes to the harness (tasks, checks, lib) go in a separate commit whose subject starts with `harness:`.
- After 3 reds the task is escalated: write `harness/logs/<ID>/DIAGNOSIS.md` and report, don't `reopen` it yourself.
```

These lines are conventions for the agent. For which parts the code actually enforces, see [What the harness enforces and what it doesn't](05-core-concepts.md#what-the-harness-enforces-and-what-it-doesnt).

### What the implementer submits

Besides the code, the implementer writes `harness/results/<ID>.md` with four sections. The harness only looks for heading lines (lines starting with `#`) that contain the words below, case-insensitive:

```markdown
# T-AUTH-01

## Đã làm
create_user and check_password, hashed with pbkdf2.

## Kiểm tra
python -m pytest -v tests/test_users.py: 2 passed.

## Lệch so với task
None.

## Chưa xong
Not persisted to disk yet, users only live in memory.
```

The four required words are "Đã làm" (done), "Kiểm tra" (checks), "Lệch" (deviations from the task) and "Chưa xong" (not finished). The C-RESULT check looks for exactly these Vietnamese words, so the headings have to contain them even in an English project. You may add English to the heading, for example `## Kiểm tra (Checks)`. The harness doesn't check whether the content underneath is true. That's the job of whoever reads the file.

Commit with a subject line that starts with the task ID: `T-AUTH-01: store users, hash passwords`.

## 4. Grading the result

### Checking your own work with `--dry`

The first time Claude runs `post --dry`, it hasn't written the result file yet:

```
> run post T-AUTH-01 --dry
T-AUTH-01: RED
  ĐẠT  #1     C-CMD[users]      thoát 0, có 'test_wrong_password_rejected PASSED'
  ĐẠT  chung  C-SCOPE           2 file đổi, đều trong phạm vi
  ĐỎ   chung  C-RESULT          chưa có harness/results/T-AUTH-01.md
log: harness\logs\T-AUTH-01\dry-20261207T113002
```

How to read these lines:

| Harness output | Meaning |
|---|---|
| `ĐẠT` / `ĐỎ` / `CHỜ` | pass / red / waiting for a human |
| `chung` | a shared check, not tied to one criterion |
| `thoát 0, có '...'` | exited 0, output contains '...' |
| `2 file đổi, đều trong phạm vi` | 2 files changed, all inside the scope |
| `chưa có harness/results/T-AUTH-01.md` | `harness/results/T-AUTH-01.md` doesn't exist yet |

The second column tells you which criterion the line belongs to (`#1`) or that it's a shared check. After writing the result file, Claude also happens to leave a notes file lying around:

```
> run post T-AUTH-01 --dry
T-AUTH-01: RED
  ĐẠT  #1     C-CMD[users]      thoát 0, có 'test_wrong_password_rejected PASSED'
  ĐỎ   chung  C-SCOPE           1 file ngoài phạm vi của task
           - notes.txt
  ĐẠT  chung  C-RESULT          harness/results/T-AUTH-01.md đủ mục
```

(1 file outside the task's scope: notes.txt. The result file has all sections.)

`--dry` writes no status and counts no attempt, so you can check your own work as many times as you like.

### The real grading

Delete the extra file, commit, then grade:

```
> run post T-AUTH-01
T-AUTH-01: GREEN
  ĐẠT  #1     C-CMD[users]      thoát 0, có 'test_wrong_password_rejected PASSED'
  ĐẠT  chung  C-SCOPE           3 file đổi, đều trong phạm vi
  ĐẠT  chung  C-RESULT          harness/results/T-AUTH-01.md đủ mục
log: harness\logs\T-AUTH-01\1
```

The command's exit code: 0 green, 1 red or escalated, 3 pending-human. The full log is in the folder it prints: `verdict.json` holds the result of each check, and `cmd_<name>.log` holds the full output of the command.

### When it's red

T-AUTH-02's first post goes red because the test expects the wrong error code:

```
> run post T-AUTH-02
T-AUTH-02: RED
  ĐỎ   #1     C-CMD[login]          thoát 1
           - E       assert 401 == 403
           - tests\test_login.py:12: AssertionError
  CHỜ  #2     C-MANUAL[login-msg]   chờ Lan duyệt (chưa có file duyệt)
           - Log in with a wrong password, read the error message
  ĐẠT  chung  C-SCOPE               3 file đổi, đều trong phạm vi
  ĐẠT  chung  C-RESULT              harness/results/T-AUTH-02.md đủ mục
```

(`thoát 1` is exit 1. `chờ Lan duyệt (chưa có file duyệt)` is waiting for Lan's approval, no approval file yet.)

The harness prints the last few lines of the output right under the red check (`verdict.json` keeps 15 lines), so you usually don't need to open the log. There are three ways to handle it:

1. The work is wrong: fix it, commit, post again.
2. The check is wrong (wrong test name, wrong path): the implementer stops and reports. The coordinator fixes the task file, commits `harness: fix check T-AUTH-02`, then posts again.
3. A file outside the scope needs changing: the coordinator adds that file to `owns` or `new` (also in a `harness:` commit). No working around it.

Each red post counts as one attempt. A red caused by a check error (code 2, for example a missing tool) doesn't count. After `max_attempts` attempts (3 by default), the task moves to **escalated**:

```
T-AUTH-02 escalated: đã đỏ 3 lượt. Ghi chẩn đoán vào harness\logs\T-AUTH-02\DIAGNOSIS.md
```

(Red 3 attempts. Write a diagnosis in `harness\logs\T-AUTH-02\DIAGNOSIS.md`.)

An escalated task doesn't hold another task's slot, but the tasks that depend on it have to wait. Write the root cause in `DIAGNOSIS.md`, fix the root cause, and then the person who decides grants more attempts:

```
run reopen T-AUTH-02 --reason "test expected the wrong error code, fixed in harness: commit 1a2b3c"
```

If a task stayed escalated for a long time before being reopened, add `--base HEAD`, so commits from other tasks made while it waited aren't counted against its scope.

## 5. Integrating

```
> bash harness/tools/fin.sh T-AUTH-01 "store users"
T-AUTH-01 đã tích hợp ở ca15b31b
caf991b harness: state after T-AUTH-01
ca15b31 T-AUTH-01: store users
```

(T-AUTH-01 integrated at ca15b31b.)

`fin.sh` does three things: it commits whatever the task left uncommitted, calls `run integrate`, then commits `state.json` with the subject `harness: state after ...`. Commits made by `fin.sh` carry Claude's `Co-Authored-By` line. Set the `HARNESS_COAUTHOR` variable to change that line, or set it empty to drop it.

`integrate` only accepts green or pending-human tasks, and the git working tree must be clean. A regular task that is still pending-human can be integrated: the unapproved items become **review debt**, and the work after it isn't blocked.

```
> bash harness/tools/fin.sh T-AUTH-02 "login API"
T-AUTH-02 đã tích hợp ở 874522b4, còn nợ duyệt: login-msg
> run status
AUTH Login                                2/4   chưa 2  nợ duyệt 1
```

(Integrated at 874522b4, review debt left: login-msg. The status line reads: 2 of 4 done, `chưa` (not started) 2, `nợ duyệt` (review debt) 1.)

## 6. Approving

This section is for the reviewer, Lan in this case.

`run status`, `STATUS.md` (the "Đang chờ bạn" section, meaning "waiting on you") and the gate report list every item that is waiting. Every time a post has pending-human items, the harness leaves a template at `harness/logs/<ID>/<n>/approval-request.json`:

```json
{
 "_huong_dan": "Điền reviewer là Lan, date, và note cho từng mục đồng ý; xoá mục không đồng ý. ...",
 "reviewer": "",
 "date": "",
 "items": {
  "login-msg": {"_can_kiem": "Log in with a wrong password, read the error message", "note": ""}
 }
}
```

(`_huong_dan` is the instructions: fill in reviewer as Lan, the date, and a note for each item you agree with; delete the items you don't agree with. `_can_kiem` is what to check.)

Lan runs the app, logs in with a wrong password, finds the message fine, then creates `harness/approvals/T-AUTH-02.json`:

```json
{
  "reviewer": "Lan",
  "date": "2026-12-07",
  "items": {
    "login-msg": {"note": "Clear message, doesn't reveal which emails exist"}
  }
}
```

and commits it herself:

```
git add harness/approvals/T-AUTH-02.json
git commit -m "approve T-AUTH-02"
```

An approval file only counts when all of these conditions hold. If any is missing, the harness prints the reason right on the `CHỜ` (waiting) line:

- `reviewer` matches the config exactly.
- `date` has the form `YYYY-MM-DD`.
- Every approved item has a non-empty `note`. If an item isn't right yet, remove it from `items` and tell whoever did the work.
- The file is committed and hasn't been changed after the commit.
- The last commit that touched the file has no AI co-author line (by default, the text `noreply@anthropic.com`, configurable in `ai_trailer`). So don't ask an agent to commit it for you.

Once approved, have the harness reread it. If the task is still open (not integrated yet, or it's a gate), run `run post <ID>`. If the task was integrated with review debt, run an audit:

```
> run audit --phase AUTH
audit: 2 task, 0 hồi quy, 0 task còn nợ duyệt
```

(Audit: 2 tasks, 0 regressions, 0 tasks with review debt left.)

## 7. Audit and the phase gate

### Audit

`run audit` reruns the checks of every integrated task (without checking file scope), updates review debt, and reports any task that used to be green and is now red (`HỒI QUY ...`, a regression). Run it after each group of tasks, or any time you suspect something just broke earlier work.

### The gate

T-AUTH-GATE is the phase sign-off. The gate automatically depends on every task in the phase, so it can only be opened once they are all done.

```
> run start T-AUTH-GATE
> run gate AUTH
đã ghi harness\gates\AUTH\REPORT.md
```

(Wrote `harness\gates\AUTH\REPORT.md`.)

`REPORT.md` has the status of each task with its commit, the gate criteria, every item in the phase that needs a human to look at it, and how to approve. The coordinator writes the gate's result file, commits, then posts:

```
> run post T-AUTH-GATE
T-AUTH-GATE: PENDING-HUMAN
  ĐẠT  #1     C-AUDIT[AUTH]         audit AUTH: 3 task xanh
  CHỜ  #2     C-MANUAL[gate]        chờ Lan duyệt (chưa có file duyệt)
```

(Audit AUTH: 3 tasks green. Waiting for Lan's approval, no approval file yet.)

Unlike a regular task, a gate can't be integrated while it's still waiting:

```
> run integrate T-AUTH-GATE
T-AUTH-GATE là cổng và còn chờ duyệt; người duyệt commit harness/approvals/T-AUTH-GATE.json rồi post lại
```

(T-AUTH-GATE is a gate and is still waiting for approval; the reviewer commits `harness/approvals/T-AUTH-GATE.json`, and then you post again.)

Lan reads the report, tries sign-up and login, then approves the `gate` item in `harness/approvals/T-AUTH-GATE.json` as in step 6. After that:

```
> run post T-AUTH-GATE
T-AUTH-GATE: GREEN
  ĐẠT  #1     C-AUDIT[AUTH]         audit AUTH: 3 task xanh
  ĐẠT  #2     C-MANUAL[gate]        Lan đã duyệt: Tried sign-up, and login with right and wrong passwords
> bash harness/tools/fin.sh T-AUTH-GATE "AUTH gate"
T-AUTH-GATE đã tích hợp ở 256bdff0
```

(`Lan đã duyệt:` means approved by Lan, followed by her note. The gate is integrated at 256bdff0.)

Phase AUTH is done.

## 8. Handing many tasks to an agent

There are three levels of automation.

**You coordinate, the agent does one task at a time.** You run `start`, give the prompt to Claude, review the diff, then run `post` and `fin.sh`. Slow, but you see everything.

**One Claude session coordinates the whole phase.** Tell it: "Run phase AUTH through the harness up to the gate. For each task: start, do the work (or hand it to a subagent with the prompt from `run prompt`), post, fin.sh. Stop at the gate so I can approve." The coordinating session keeps the order, fixes wrong checks with `harness:` commits and records lessons. You only come back for items waiting for approval and for the gate.

**Running unattended** with `auto.ps1` (Windows PowerShell only, needs the Claude Code CLI and an API key):

```powershell
$env:ANTHROPIC_API_KEY = "<your key>"
powershell -File harness/auto.ps1 -Phase AUTH -TaskBudget 10 -TotalBudget 40
```

The script does one task: it checks the spending cap against the spend ledger `harness/logs/auto/spend.json`, picks the first task that can be opened (or the task given with `-Id`), runs `start`, then calls `claude -p` with the harness prompt and the spending cap for that task. The agent may not run `git push` or `ssh` and may not edit `approvals/` or `thresholds.json`. When the agent's run ends, the script checks those two locations again, then runs `post`. If the result is green or pending-human it calls `fin.sh`; if it's red, it stops.

`autoloop.ps1` calls `auto.ps1` repeatedly until no task can be opened, only the gate is left, a task goes red, or the remaining money drops below the minimum:

```powershell
powershell -File harness/autoloop.ps1 -Phase AUTH -StartBalance 50 -MinLeft 4 -TaskCap 15
```

The report is written to `harness/logs/auto/REPORT.md`. The gate never passes by itself, because it always waits for the reviewer. The money figures are what `claude` reports after each run, not the real balance on your account. The full parameter list is in [Commands](07-reference-commands.md#autops1-and-autoloopps1).

## 9. Recording lessons

When a mistake costs more than 20 minutes or happens a second time, write it down:

```powershell
python harness/lib/rules.py add --task T-AUTH-02 --check C-SCOPE --kind scope `
  --symptom "A commit picked up the .env.local file" `
  --cause "A dev script creates .env.local and .gitignore doesn't list it yet" `
  --fix "Add .env.local to .gitignore; a task never commits .env files"
```

The command appends a line to `harness/lessons.md` and regenerates `harness/rules.gen.md`. Every prompt from `run prompt` after that includes the rules in `rules.gen.md`, so later agents don't repeat old mistakes. For a lesson that's only a reminder and doesn't need to become a rule, use `--check -`. `lessons.md` is append-only: lines are added, old lines are never edited.

## 10. The next phase

Bookshelf adds phase BOOKS in `harness/tasks/20_books.py`. A few tools that help at this point:

- `"after": ["AUTH"]` in `PHASE`: BOOKS tasks can only be opened once AUTH is done. By default it's enough that the AUTH gate was posted as far as waiting for approval; it doesn't need to be approved yet. Add `"gate_blocks": True` to phase AUTH if you want later phases to wait until the gate is fully approved.
- `"armed": False` to draft a phase first: write the tasks and criteria with `brief(...)`, no checks needed yet. No task in the phase can be opened until you've written all the checks and switched it to `True`.
- `PATCH` changes an existing task without rewriting it: append work, add criteria, add files, defer the task.
- If you add or remove tasks after `init`, run `run sync` to update `state.json`.

Details are in [Check types](08-reference-checks.md) and [Commands](07-reference-commands.md).
