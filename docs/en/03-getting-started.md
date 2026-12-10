# Getting started

There are two ways to start: run the demo in two minutes to see what the harness does, or wire it straight into your own project in about 15 minutes.

## Run the demo

You need git, Python 3.9+ and pytest (`pip install pytest`).

```bash
git clone https://github.com/billtruong003/Bill-Harness.git
cd Bill-Harness
bash examples/demo.sh
```

The script creates a temporary repo, copies the harness into it, and runs a small phase from start to finish: write an add function with a test, write a document that needs a reviewer, then pass the phase gate. Along the way it makes a few mistakes on purpose so you can watch the harness catch them: a missing result file, an extra file outside the scope, an approval file committed by the AI, integrating the gate before it was approved. It touches nothing outside the temporary folder and prints that folder's path at the end.

On Windows, run the commands in Git Bash.

## Add it to your project

This section uses Bookshelf as the example. Replace the name, reviewer and test command with your own.

### 0. Prerequisites

- Your repo is already a git repo, has at least one commit, and `git status` is clean.
- `python --version` works (on macOS/Linux it may be `python3`).

The whole doc set writes harness commands as `run <command>`. Create this shortcut once in your terminal:

```powershell
# Windows PowerShell
function run { powershell -NoProfile -File harness/run.ps1 @args }
```

```bash
# macOS, Linux, Git Bash
run() { sh harness/run.sh "$@"; }
```

### 1. Copy the `harness` folder

```bash
cp -r Bill-Harness/harness ./harness          # PowerShell: Copy-Item -Recurse Bill-Harness\harness .\harness
```

The folder must be named exactly `harness` and sit at the repo root, because many paths in the code are hard-coded as `harness/...`. The `harness/tests` folder holds the harness's own tests, and you can delete it.

### 2. Ignore junk files

Add this to the `.gitignore` at the repo root:

```
__pycache__/
.pytest_cache/
```

The reason: when grading, the harness treats every new file that `.gitignore` doesn't ignore as a file the task created. A cache folder that slips through will turn the task red as a "file outside the scope". `harness/.gitignore` already ignores `harness/logs/`.

### 3. Edit `harness/config.json`

```json
{
  "project_name": "Bookshelf",
  "reviewer": "Lan",
  "branch": "main",
  "max_attempts": 3,
  "bootstrap": {
    "env": [
      {"name": "pytest", "run": "python -m pytest --version", "fix": "pip install pytest"}
    ]
  }
}
```

`reviewer` is the name the reviewer will write into approval files, and it has to match character for character. `bootstrap.env` is the list of tools you need. Every other key is in [Configuration](06-reference-config.md).

### 4. Check the environment

```
> run bootstrap
  ĐẠT  git repo
  ĐẠT  pytest
bootstrap env: 2/2 đạt
```

`ĐẠT` means pass, and the last line says 2 of 2 passed. If a line shows `ĐỎ` (red), follow the hint printed at the end of that line. This command only checks; it doesn't install anything.

### 5. Write your first phase

Rename the example file to `harness/tasks/10_auth.py` and rewrite it. This is the Bookshelf login phase:

```python
from dsl import T, C, cmd, doc, manual, gate_task

PHASE = {
    "key": "AUTH",
    "order": 1,
    "name": "Login",
    "goal": "Users can create an account and log in",
    "gate": "Sign-up and login work correctly, Lan tries them by hand and agrees",
    "armed": True,
}

TASKS = [
    T("T-AUTH-01", "Store users, hash passwords", "AUTH", 1, "S",
      new=["bookshelf/users.py", "tests/test_users.py"],
      work="Write bookshelf/users.py with create_user(email, password) and check_password(email, password). "
           "Hash passwords with hashlib.pbkdf2_hmac. Tests go in tests/test_users.py.",
      avoid="Never store or print a password in plain text.",
      criteria=[
          C("A correct password passes, a wrong one is rejected",
            cmd("python -m pytest -v tests/test_users.py", name="users",
                expect="test_wrong_password_rejected PASSED")),
      ]),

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

    T("T-AUTH-03", "Login docs", "AUTH", 2, "S", deps=["T-AUTH-01"],
      new=["docs/auth.md"],
      work="Write docs/auth.md: how to call login and a table of error codes.",
      criteria=[
          C("The docs have all sections", doc("docs/auth.md", "login(", "Error codes")),
      ]),

    gate_task("AUTH", 3, "Lan tries sign-up and login and agrees to pass phase AUTH"),
]
```

What each field means is explained in the [User guide](04-user-guide.md#2-writing-tasks). For now you only need to know this: `new` lists the files the task creates, `owns` lists existing files the task may edit, and `criteria` is the list of criteria, each with a check that proves it.

### 6. Validate the data, write the state, commit

```
> run validate
4 task, 1 phase, 0 ý tưởng, 0 lỗi dữ liệu
> run init
state có 4 task
> run report
đã ghi harness\TASKS.md
đã ghi harness\STATUS.md
> git add -A
> git commit -m "harness: add harness"
```

The output reads: 4 tasks, 1 phase, 0 ideas, 0 data errors; the state has 4 tasks; wrote `TASKS.md` and `STATUS.md`.

- `validate` catches data errors: duplicate IDs, dependencies in the wrong order, two tasks in the same group touching the same file, a file in `owns` that doesn't exist, and so on.
- `init` creates `state.json`.
- `report` generates `TASKS.md`, `STATUS.md` and `rules.gen.md`. The `prompt` command in a later step needs `rules.gen.md`, so run `report` at least once.
- Commits that change the harness always start with `harness:`. When it grades file scope, the harness ignores these commits.

### 7. Open your first task

```
> run next --phase AUTH
đang chạy: không; còn 1 chỗ
  mở được: T-AUTH-01  [AUTH/1, S]  Store users, hash passwords
> run start T-AUTH-01
T-AUTH-01 đang chạy từ edc8aaf1
```

`next` says nothing is running and 1 slot is free, and lists T-AUTH-01 as ready to open (`mở được`). `start` replies that T-AUTH-01 is running from commit `edc8aaf1`.

The harness is now running. The [User guide](04-user-guide.md) picks up from here: handing the task to an agent, grading, approving and passing the gate.

### Removing the harness

Delete the `harness/` folder and commit. Outside that folder, the only thing the harness leaves behind is the commits that you (or `run finish`) made.
