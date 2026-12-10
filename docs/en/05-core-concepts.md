# Core concepts

What you need to know to use the harness correctly, and to understand why it refuses to do something.

## Phases, tasks, criteria and checks

```
phase AUTH  (goal, condition for passing the gate)
 ├─ T-AUTH-01           task: one job, one implementer, graded once
 │   └─ criterion 1     a sentence saying what "done" means
 │       └─ check       how a machine (or a person) proves that criterion
 ├─ T-AUTH-02
 │   ├─ criterion 1 ─ cmd check
 │   └─ criterion 2 ─ manual check (pending-human)
 └─ T-AUTH-GATE         gate: audit of the whole phase + reviewer's approval
```

A criterion can have several checks, and it passes when all of its checks pass. A criterion with no check yet is called MISSING. As long as one criterion is MISSING, no task in that phase can be started, because there is no way to grade it.

## Groups and dependencies

- A group is a sequence number inside a phase. Two tasks in the same group must not touch the same file, and `validate` checks this. That is what lets them run in parallel.
- A task may only depend on tasks in an earlier group (or in an earlier phase).
- The gate automatically depends on every non-deferred task in the phase, and it must sit in the last group.
- Between phases: `"after": ["AUTH"]` makes the later phase wait until every AUTH task is done and the AUTH gate has been posted. Add `"gate_blocks": True` to AUTH and the later phase has to wait until the gate is approved and fully integrated.
- `"armed": False`: the phase is still a draft and none of its tasks can be started.
- `defer="reason"` on a task: the task is deferred, it cannot be started, and the gate does not wait for it.

## Statuses

`run status` prints short Vietnamese labels, shown in the second column with their meaning.

| Status | `run status` shows | Meaning | Move on with |
|---|---|---|---|
| todo | chưa (not started), or hoãn (deferred) | not started | `start` |
| running | đang (in progress) | being worked on | `post` |
| red | đỏ (red) | the last post had a red check | fix, then `post` |
| green | xanh (green) | every check passed | `integrate` / `run finish` |
| pending-human | chờ người (waiting for a person) | only items waiting for approval are left | approve, then `post`, or `integrate` (except for the gate) |
| integrated | xong (done) | integrated | `audit` reruns the checks |
| escalated | kẹt (stuck) | red on every allowed attempt | `reopen` (a person decides) |
| not-applicable | bỏ (dropped) | no longer being done | (nothing) |

A done (integrated) task is never run again as a new task. If you want more work on it, write a new task.

## Base commit and file scope (C-SCOPE)

On `start`, the harness records the current commit as the base commit. When grading, "files the task changed" means:

- files in every commit from the base commit up to HEAD,
- plus files with uncommitted changes,
- plus new files that `.gitignore` does not exclude.

From that set, the harness does not count:

- files **inside `harness/`** from commits whose subject starts with `harness:` (coordinator work; source files outside `harness/` still count in C-SCOPE),
- files from commits carrying the ID of another task that is done or escalated (`T-AUTH-03: ...`), if the file is inside that other task's scope,
- files matching `scope_ignore` in the config,
- approval files that the reviewer committed validly.

Everything left must be inside the task's scope:

- the task's `owns`, `new` and `removes`,
- `harness/results/<ID>.md`, `harness/state.json`, `STATUS.md`, `rules.gen.md`, `lessons.md`,
- `always_allowed` in the config,
- for a gate: `harness/gates/<PHASE>/**`,
- for Unity: the `.meta` file that goes with an allowed file.

And it must never be: `harness/approvals/**`, `harness/thresholds.json`, `harness/baseline/**`, `harness/lib/**`, `harness/tasks/**`, `harness/TASKS.md`.

In practice this means a commit that changes the harness must have a `harness:` subject, otherwise it is charged to the task that is currently open. It also means cache and build folders must be in `.gitignore`.

## Attempts and escalation

Every `post` (without `--dry`) that comes out red counts as one attempt. A red caused by a check that errored (exit code 2) does not count, because that is an environment problem and not a problem with the work. Once a task reaches `max_attempts` attempts (3 by default) it is escalated (stuck). The attempt count only goes up: the harness refuses to write `state.json` if a task's attempt count is lower than the copy on disk. `reopen` does not erase old attempts, it grants one more.

## Approval and review debt

A `manual` check (and a `device` check, which is also pending-human) passes when `harness/approvals/<ID>.json` has an entry with the same `key` and the file is valid: the right reviewer name, a correctly formatted date, a note on every entry, committed, not modified after the commit, and the last commit does not carry an AI co-author line.

A normal task that is only waiting for approval can still be integrated. The pending items become review debt, which shows up in `run status` and `STATUS.md`. The debt is cleared when `audit` sees that the item has been approved. The gate is the exception: it must be approved before it can be integrated.

## Checks with teeth

A check with teeth only passes when the work has really been done. Before writing a check, ask yourself: "If the implementer did nothing, would this check pass?" If the answer is yes, add a condition: require a specific test name in the output (`expect`), require a section name in a document, require a clip newer than the moment the task was started.

For Unity and .NET tests (`ut`, `et`, `dt`), the harness also searches the source code on `start`: if a test name the task declares already exists, it warns you, because that check could be green from the very beginning.

## What the harness enforces and what it doesn't

The harness is a few commands you run. No process runs in the background, and everything lives in git, so anyone with write access to the repo can change anything. The three lists below separate three kinds of rules.

**Enforced in code** (a command refuses, or a check goes red):

- `start` refuses when dependencies are not done, the phase is not armed or still has a MISSING criterion, a phase listed in `after` is not done, the git working tree is not clean, or an open task (running or red) touches the same files.
- If the task data has errors, `start`, `post` and `next` all stop and print the errors.
- `post` counts attempts, locks the task when it runs out of attempts, and refuses to post a task that is not open.
- `integrate` / `finish` only accepts green or pending-human tasks, requires a clean tree, verifies `tree_sha` still matches the green `post`, and refuses a gate that has not been approved.
- C-SCOPE goes red when a task changes files outside its scope or touches a forbidden path.
- An invalid approval file does not count.
- The attempt count in `state.json` cannot be lowered through harness commands.

**Conventions the harness cannot check:**

- One task at a time. `next` only suggests tasks within the `--max` limit (1 by default), but `start` still accepts a second task if it does not touch the open task's files.
- `harness:` commits only exempt files inside `harness/`; any source file changed in a `harness:` commit still fails C-SCOPE.
- The reviewer commits the approval file themselves. The harness only checks for an AI co-author line. It does not know who actually ran the commit.
- The content of the result file is true. The harness only checks that the four headings are there.
- The instructions in `prompt` and `CLAUDE.md` are just text, and the agent may not follow them.

**Your job:**

- Write checks with teeth. The harness is only as strict as its checks.
- Read the task's diff and the `harness:` commits before you trust a green.
- Keep `state.json` in git and do not edit it by hand.
- Keep secrets (API keys, `.env` files) out of the repo. The harness does not scan file contents.

Next: [Configuration](06-reference-config.md).
