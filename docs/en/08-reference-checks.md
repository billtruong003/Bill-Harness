# Checks and how to write tasks

Every function on this page lives in `harness/lib/dsl.py` and is imported at the top of a task file:

```python
from dsl import T, C, cmd, doc, manual, device, clip, env, audit_phase, gate_task, brief
```

## Task files

Each `harness/tasks/*.py` file (whose name does not start with `_`) defines:

- `PHASE`: a dict describing the phase.
- `TASKS`: the list of tasks.
- `IDEAS` (optional): the product ideas the tasks cover.
- `PATCH` (optional): changes to tasks in another file.

The harness reads the files in name order, then sorts the phases by `order`.

### `PHASE`

| Field | Meaning |
|---|---|
| `key` | phase ID, uppercase letters and digits, for example `AUTH` |
| `order` | order among phases |
| `name`, `goal`, `gate` | name, goal, condition for passing the gate. Printed in reports |
| `armed` | `True`: tasks can be started. `False`: the phase is still a draft |
| `after` | optional, list of phases that must be done first |
| `gate_blocks` | optional, `True`: the next phase waits until this phase's gate is fully approved |

### `T(id, name, phase, group, size, ...)`

| Parameter | Meaning |
|---|---|
| `id` | `T-<PHASE>-NN` or `T-<PHASE>-NNN`, the gate is `T-<PHASE>-GATE` |
| `name` | short name |
| `phase`, `group` | phase and group |
| `size` | `"S"`, `"M"` or `"L"` |
| `deps` | tasks that must be done first |
| `owns`, `new`, `removes` | existing files it may edit, new files it creates, files it deletes or moves away. Moving a file is `removes=[old]` plus `new=[new]` |
| `work`, `avoid` | what to do, what not to do |
| `criteria` | list of `C(...)` |
| `ideas` | idea IDs from `IDEAS` |
| `source` | source document, printed in the prompt |
| `defer` | reason for deferring. A deferred task cannot be started and the gate does not wait for it |
| `gate` | `True` for a gate. You usually use `gate_task(...)` instead of writing it yourself |

### `C(text, *checks)`

One criterion and the checks that prove it. With no check, the criterion is MISSING.

### `gate_task(phase, group, text, *extra)`

Creates the gate `T-<phase>-GATE` with two criteria: every integrated task in the phase is still green (`audit_phase`), and the reviewer approves the `gate` item with the note `text`. `extra` holds additional criteria.

### `brief(id, name, phase, group, size, ideas, work, *criteria, ...)`

Writes a task for a phase that is still a draft: the criteria are plain strings and need no checks yet. Use it together with `"armed": False`.

### `IDEAS` and `PATCH`

```python
IDEAS = {"I-LOGIN": {"name": "Sign in with email", "group": "accounts"}}

PATCH = {
    "T-AUTH-02": {
        "work": "Add: lock the account for 5 minutes after 5 failed attempts.",
        "criteria": [C("Lock after 5 failed attempts", cmd("python -m pytest -v tests/test_lockout.py", expect="PASSED"))],
        "owns": ["bookshelf/limits.py"],
        "defer": None,
    },
}
```

`validate` requires every idea to have at least one task (or to carry `"dropped": "reason"`). `PATCH` appends to `work`, `criteria` and `owns`, and resets `defer` for a task in another file, so a later plan can change an earlier plan without rewriting it.

## Checks for every project

### `cmd(run, name=None, cwd=None, timeout=1800, expect=None)`

Runs a command. Exit code 0 means it passes.

```python
cmd("python -m pytest -v tests/test_users.py", name="users", expect="test_wrong_password_rejected PASSED")
cmd(["npm", "test", "--", "cart"], name="cart", cwd="web")
```

- If `run` is a string, it runs through the shell (`cmd /c` on Windows, `sh -c` elsewhere). If it is a list, it runs directly, without a shell.
- `cwd` is relative to the repo root.
- `expect`: text that must appear in the output (stdout and stderr together). Use it so that a test that does not exist cannot pass.
- When the check is red, the last few lines of output appear right in the result. The full log is in `cmd_<name>.log`.
- If it runs past `timeout` seconds, the check errors (exit code 2) instead of going red.

### `doc(path, *contains)`

The file must exist and contain all of the strings, case-insensitive. Use it for documentation, reports, config files.

### `manual(key, note)`

Waits for the reviewer. Passes when `harness/approvals/<ID>.json` has a valid `key` entry. `note` is what the reviewer has to do, and it shows up in the result, the gate report and the approval template.

### `device(key, note)`

Like `manual`, but the message says clearly that the measurement must be done on a real device (`device_name` in the config).

### `clip(path, min_seconds, note="")`

A video that proves the feature works. `path` is a glob, for example `Captures/T-AUTH-02/*.mp4`. It takes the newest file; the file must be newer than the moment the task was started and at least `min_seconds` seconds long. Needs `ffprobe` on PATH. Without it, the check errors.

### `env(stage)`

Every item of the `stage` environment (`env`, `server`, `device`) must pass. Use it for tasks whose main job is setting up the environment.

### `audit_phase(phase)`

Every integrated task in the phase is still green. Only used in gates, and `gate_task` already adds it.

## Checks the harness adds itself

| Check | When | Passes when |
|---|---|---|
| C-SCOPE | every `post` | every file changed since the base commit is inside the scope (full rules in [Core concepts](05-core-concepts.md#base-commit-and-file-scope-c-scope)) |
| C-RESULT | every `post` | `harness/results/<ID>.md` has headings containing "đã làm" (done), "kiểm tra" (checks), "lệch" (deviations from the task), "chưa xong" (not finished). These four Vietnamese words are required by the check, case-insensitive |
| from `generic_checks` | the task has files matching `when` | that check passes |

`audit` and `adopt` do not run C-SCOPE or C-RESULT.

## Checks for Unity, .NET, SpacetimeDB

| Function | What it checks |
|---|---|
| `ut(assembly, *names, platform="PlayMode", category=None, server=False)` | the Unity tests must exist and pass |
| `et(assembly, *names)` | like `ut`, with EditMode |
| `dt(project, *names, server=False, filter=None, timeout=None)` | `dotnet test`, reads the result file |
| `regress()` | the existing test suite has lost no tests and broken none |
| `server_build(module)` | the SpacetimeDB module builds |
| `bindings(module, out, namespace)` | the committed client code matches the code generated from the module |
| `bots(threshold, **args)` | load test with bots, compared against the threshold in `thresholds.json` |

How they find test names and the fast-run options are covered in [Unity projects](10-unity.md). Other projects use `cmd` for every kind of test.
