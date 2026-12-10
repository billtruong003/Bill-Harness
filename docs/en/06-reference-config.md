# Configuration: `harness/config.json`

Any key you leave out uses its default value. Keys that start with `_` are not read, so you can use them for comments.

## General keys

| Key | Default | Meaning |
|---|---|---|
| `project_name` | `"Project"` | name printed at the top of `STATUS.md`, `TASKS.md` and the agent's prompt |
| `reviewer` | `"Owner"` | the only name accepted in the `reviewer` field of an approval file |
| `ai_trailer` | `"noreply@anthropic.com"` | if the last commit of an approval file contains this text, the file does not count. If you use a different agent, change it to text found in that agent's co-author line |
| `device_name` | `"thiết bị"` ("device") | name of the device in the message of a `device(...)` check, for example "VR headset", "phone" |
| `branch` | `"main"` | branch named in the prompt |
| `max_attempts` | `3` | number of red posts before a task is escalated |
| `always_allowed` | `[]` | paths every task may write, for example a lock file or generated code. Globs work |
| `generic_checks` | `[]` | checks added automatically to tasks that touch certain kinds of files (see below) |
| `bootstrap` | `{}` | environment checks, grouped by stage (see below) |
| `test_sources` | `{"roots": [], "ext": [".cs"], ...}` | where to look for existing test names, to warn about checks without teeth. Only used for `ut`, `et`, `dt` checks |
| `scope_ignore` | `[]` | globs for files that tools rewrite on every run (pack materials, editor settings). C-SCOPE skips them and reports how many files it skipped |

## `generic_checks`

Attaches a check to every task whose files match a pattern. Bookshelf wants every task that touches Python code to pass lint:

```json
"generic_checks": [
  {
    "name": "lint",
    "when": ["bookshelf/**/*.py"],
    "check": {"kind": "cmd", "run": "python -m ruff check bookshelf", "name": "ruff"}
  }
]
```

- `when` is matched against the task's `owns`, `new` and `removes`, not against the files that actually changed.
- `check` is written as a dict, with the same fields as the function of the same name in [Checks](08-reference-checks.md). The most common one is `cmd`.
- Generic checks show up in the results in the `chung` ("generic") column.

## `bootstrap`

The list of tools and services you need, split into three stages. `run bootstrap --stage <stage>` checks them and prints how to fix what fails. It does not fix anything itself.

```json
"bootstrap": {
  "env": [
    {"name": "pytest", "run": "python -m pytest --version", "fix": "pip install pytest"},
    {"name": "node 20", "run": "node --version", "expect": "^v20", "fix": "install Node 20"}
  ],
  "server": [
    {"name": "API local", "run": "curl -fs http://localhost:8000/health", "fix": "run: make dev"}
  ],
  "device": []
}
```

- An item passes when the command exits with 0 and, if `expect` is set, the output matches that regular expression.
- If `run` is a string, it runs through the shell (`cmd /c` on Windows, `sh -c` elsewhere). If it is a list, it runs directly.
- `timeout` (seconds, default 60) is optional.
- `env` always gets an extra "git repo" item. `server` and `device` run the `env` items first.
- A task uses the `env("server")` check to require that the environment passes.

## Running fast with many tests

These keys were added when a large project's test suite made every post take tens of minutes. For now they only affect the Unity and .NET test checks (`ut`, `et`, `dt`).

| Key | Default | Meaning |
|---|---|---|
| `task_tests_only` | `false` | a normal task runs only the tests it declares. All of the task's checks with the same assembly and category are merged into one run. The gate still runs the full suite |
| `other_red` | `"warn"` | a test that is not part of any criterion but goes red in the same run: `"warn"` only warns and writes it to `harness/logs/other_red.md`; `"fail"` makes the check red |
| `live_named` | `false` | checks that name tests run in the Unity Editor that is already open instead of starting Unity in batch mode |
| `unity_headless` | `false` | after a batch run, reopen the Editor without a window |

A test name declared in a criterion that goes red or does not run still makes the check red. A check that declares no names (it runs the whole suite, like C-REGRESS) still goes red when any test is red.

## Unity and SpacetimeDB keys

Only needed when the project uses Unity or a SpacetimeDB server. What they mean and how to use them is in [Unity projects](10-unity.md).

| Key | Meaning |
|---|---|
| `unity` | path to `Unity.exe` |
| `unity_cli` | path to the Unity CLI, used to close and open the Editor and to run tests in the open Editor |
| `unity_code`, `gameplay_code` | globs: a task that touches them automatically gets the compile check (C-COMPILE) and the existing test suite (C-REGRESS) |
| `regression` | `{platform, assembly, category}` of the existing test suite for C-REGRESS |
| `live_tests` | `{categories, assemblies, runner}`: the test runs that happen in the open Editor |
| `network_smoke`, `live_settle_seconds`, `live_retry_max`, `live_retry_waits`, `hang_after_results` | tuning for Unity runs |
| `spacetime`, `server_uri`, `cli_server`, `database`, `module`, `server_data` | the SpacetimeDB server running on the machine |
| `server_code` | globs: a task that touches them gets a server build and a check of the generated client code |
| `bindings` | `{out, namespace}` of the client code generated from the module |
| `bots_dll` | load-testing tool for the `bots` check |
| `seed_config`, `seed_sql`, `server_probe_sql` | seed data after `run server publish` |

## Environment variables & v2 keys (Adapters, Hybrid Memory, Autopilot, Test Budget)

| Config key | Default | Meaning |
|---|---|---|
| `adapters` | `[]` | enabled adapters (`"unity"`, `"spacetimedb"`, `"playwright"`). `unity`/`spacetimedb` auto-enable when their legacy keys are present |
| `ai_trailers` | 4 common trailers | list of AI trailers (Claude, OpenAI, Google, GitHub) rejected in human approval commits |
| `reviewer_email` | `""` | optional strict check requiring approval commit author email to match |
| `test_budget` | `{"S":150,"M":300,"L":500}` | recommended cap on newly added test lines per task size; set `test_budget_mode: "fail"` to enforce as hard fail |
| `flaky_threshold` | `2` | flake count before a test is auto-quarantined in `harness/quarantine.json` |
| `memory` | `{"embedder":"auto","max_prompt_tokens":850}` | Hybrid Memory settings (`embedder`: `auto`/`fastembed`/`ollama`/`http`/`none`) |
| `autopilot` | `{}` | runner settings (`models`: routing by `S`/`M`/`L`/`retry`/`reviewer`, `allow_login`, `custom_cmd`) |
| `playwright` | `{}` | Playwright adapter settings (`cmd`, `cwd`, `base_url`, `smoke_when`, `smoke_spec`) |

| Environment variable | Meaning |
|---|---|
| `HARNESS_STATE` | alternate state file for dry experiments |
| `HARNESS_COAUTHOR` | co-author line for `run finish` (empty writes none) |
| `PYTHON` | python interpreter used by `run.sh`, e.g. `python3` |

Next: [Commands](07-reference-commands.md).
