# What Bill Harness is

Bill Harness is a `harness/` folder you copy into a git repo. It holds the project's to-do list, split into tasks, and every task comes with a ready-made way to check whether the work is done. The person doing a task can be you, a colleague, or an AI agent such as Claude Code. Whoever does the work, the harness is the one that decides a task is done: it runs the checks itself, records the results, and only then lets the task count as finished.

## The problem it solves

Handing work to an AI agent is fast. The hard part is knowing whether the work is really done. The harness was extracted from a Unity game project where the things below happened again and again:

| What kept happening | What the harness does about it |
|---|---|
| The agent reports "done, all tests pass" when it never ran the tests, or the test doesn't exist | The harness runs the check commands itself and reads the results. The agent's report doesn't count. A check can require the output to contain an exact test name. |
| While fixing one feature, the agent also edits a few unrelated files | Each task declares up front which files it may touch. Changing a file outside that list turns the task red. |
| The agent edits the criteria itself, or marks something as "approved" on its own | Task data and approval files are outside the scope of every task. An approval file only counts if its commit has no AI co-author line. |
| Fixing the same spot over and over | After 3 reds the task is locked and someone has to write a diagnosis. Only a human can grant more attempts. |
| Finishing a later task breaks an earlier one | The `audit` command reruns the checks of every finished task. The last task of each phase (called the gate) only passes if the whole phase is still green. |
| Some things a machine can't check, like whether the wording is clear or whether the game feels good to play | A `manual` check: the task waits in pending-human until the reviewer writes their comments into a file and commits it themselves. |

## What it is and what it isn't

The harness is a few Python scripts (standard library only) and a few data files that live right in your repo. There is no server, no external service and no account to create. The state of each task is in `harness/state.json`, and the history is in git.

The harness doesn't write code itself — it orchestrates and verifies AI coding agents (`run autopilot` supports Claude Code, Codex, Gemini CLI, or custom CLI runners) with an independent **Adversarial Reviewer Agent**, Hybrid Memory (`harness/memory/index.db`) to survive compaction, and flaky test quarantine (`quarantine.json`). It doesn't replace CI: it runs locally on one branch, task by task, while your CI runs as before.

The harness can't stop someone who deliberately works around it. It relies on git, and anyone with write access to the repo can edit `state.json`, write a `harness:` commit or commit an approval file themselves. What the harness does is make those actions show up clearly in the git history instead of happening quietly. The [Core concepts](05-core-concepts.md#what-the-harness-enforces-and-what-it-doesnt) page lists exactly what the code blocks and what is only a convention.

## When to use it

Use it when:

- You hand many tasks to an AI agent and need to know for sure which ones are done.
- The project has many interdependent parts that have to be built in order without stepping on each other.
- There is one person who signs off on the work (you, a team lead, a client) and that person only wants to look at what a machine can't check.

It's not worth it when:

- The job is small and one-off, and you do it and check it yourself.
- You can't think of any way to check the work. The harness is only as strict as the checks you write.
- Your team works in parallel on many branches and merges through pull requests. The harness assumes every task runs on the same branch and is integrated one after another.

## What you need to run it

- Git and Python 3.9 or later.
- Windows: PowerShell 5.1 and Git Bash (it comes with Git for Windows). macOS or Linux: `sh` and `bash`.
- The harness currently prints its messages in Vietnamese.

Next: [How it works](02-how-it-works.md).
