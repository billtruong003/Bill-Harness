# Bill Harness

[Tiếng Việt](README.vi.md) · Docs: https://billtruong003.github.io/Bill-Harness/

Bill Harness is a `harness/` folder you copy into a git repo. It keeps your project's work as a list of tasks, and every task comes with the commands that prove it is done. You, a teammate or an AI agent such as Claude Code does the work. The harness decides whether it counts: it runs the checks itself, records the result, and only then marks the task done.

## Why

Handing work to an AI agent is fast. Knowing the work is really finished is the hard part. The harness came out of a Unity game project where these things kept happening:

| What goes wrong | What the harness does |
|---|---|
| The agent says "done, all tests pass", but never ran them, or the test doesn't exist | The harness runs the check commands and reads the output. The agent's word doesn't count. A check can require a specific test name in the output. |
| The agent "tidies up" files that have nothing to do with the task | Each task lists the files it may touch. A changed file outside that list turns the task red. |
| The agent edits the criteria, or marks its own work as approved | Task data and approval files are outside every task's scope. An approval only counts if its commit has no AI co-author line. |
| Fixing the same thing over and over | After 3 red attempts the task is locked and needs a written diagnosis. Only a person can grant more attempts. |
| A later task breaks an earlier one | `audit` re-runs the checks of every finished task. The last task of each phase (the gate) only passes while the whole phase is still green. |
| Some things only a human can judge (is this text clear, does the game feel good) | A "manual" check parks the task until the reviewer writes notes in a file and commits it themselves. |

No server, no account, no external service. A few Python scripts (standard library only) and data files live in your repo, and the history lives in git.

## Try it in two minutes

Needs git, Python 3.9+ and pytest (`pip install pytest`). On Windows, run it in Git Bash.

```bash
git clone https://github.com/billtruong003/Bill-Harness.git
cd Bill-Harness
bash examples/demo.sh
```

The script makes a throwaway repo, copies the harness in and runs a small phase end to end: a function with a test, a doc that needs human approval, then the phase gate. Along the way it breaks a few rules on purpose (missing result file, a file outside scope, an approval committed by the AI, integrating the gate before approval) so you can see the harness catch them.

## Add it to your project

1. Copy `harness/` to the root of your repo.
2. Edit `harness/config.json` (project name, reviewer, test command).
3. Rename `harness/tasks/10_example.py` and write your first phase in it.
4. `run validate`, `run init`, commit, then `run start <ID>`.

The full walk-through, with an example project, is in [Getting started](docs/en/03-getting-started.md).

## Documentation

| Part | Pages |
|---|---|
| What and why | [What it is and why](docs/en/01-what-and-why.md) |
| How it works | [How it works](docs/en/02-how-it-works.md) |
| Getting started | [Getting started](docs/en/03-getting-started.md) |
| User guide | [Plan, write tasks, hand out work, check, approve](docs/en/04-user-guide.md) |
| Core concepts | [Core concepts](docs/en/05-core-concepts.md) |
| Reference | [Config](docs/en/06-reference-config.md), [Commands](docs/en/07-reference-commands.md), [Checks](docs/en/08-reference-checks.md), [Extending](docs/en/09-extending.md), [Unity and SpacetimeDB](docs/en/10-unity.md), [Troubleshooting](docs/en/11-troubleshooting.md) |

The harness prints its messages in Vietnamese. The English docs show each message as it appears, with a translation next to it.

## Requirements

- Git and Python 3.9+.
- Windows: PowerShell 5.1 and Git Bash (comes with Git for Windows). macOS or Linux: `sh` and `bash`.
- One branch, tasks integrated one after another. The harness is not built for parallel branches merged by pull request.

## Testing the harness itself

```powershell
powershell -File harness/test.ps1
```

Runs the harness's own 105 tests against temporary git repos. No Unity or server needed.

## Repo layout

```
README.md, README.vi.md   this file, in English and Vietnamese
docs/                     the docs site (docs/en, docs/vi, index.html)
examples/demo.sh          full run on a throwaway repo
extras/unity/             optional Unity add-ons (batch test runner, tests in an open Editor)
harness/                  the folder you copy into your repo (it must be named "harness")
```
