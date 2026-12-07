# Unity projects (and SpacetimeDB)

The harness was split out of a Unity VR game with a SpacetimeDB server, so it still carries checks for Unity, .NET and SpacetimeDB. If your project uses none of these, skip this page: everything on the earlier pages works with `cmd`.

## Extra setup

1. Copy the files in `extras/unity/` into `harness/tools/`: `ut.sh`, `lt.sh`, `lt_read.py`, `ram_guard.sh`, `dismiss_dialog.ps1`.
2. If you want tests to run inside the Editor you already have open (much faster than launching Unity in batch mode every time), copy `extras/unity/HarnessTests.cs` into an `Editor` folder of your project, for example `Assets/_Project/Editor/`. The class lives in the `HarnessKit.EditorTools` namespace. If you change the namespace, put the full name in `live_tests.runner`. This route needs the Unity CLI and the Unity Pipeline package in the project.
3. Add to `config.json`:

```json
{
  "unity": "C:/Program Files/Unity/Hub/Editor/6000.3.10f1/Editor/Unity.exe",
  "unity_cli": "%LOCALAPPDATA%/Unity/bin/unity.exe",
  "unity_code": ["Assets/**/*.cs", "Assets/**/*.asmdef", "Packages/**/*.cs"],
  "gameplay_code": ["Assets/_Project/Game/**"],
  "regression": {"platform": "PlayMode", "assembly": "Game.Tests", "category": "!Playtest"},
  "test_sources": {"roots": ["Assets/_Project"], "ext": [".cs"]},
  "live_tests": {"categories": ["Network"], "assemblies": ["Game.Tests"], "runner": "HarnessKit.EditorTools.HarnessTests"},
  "task_tests_only": true,
  "scope_ignore": ["Assets/ThirdParty/**/*.mat"]
}
```

4. `run bootstrap`: when the `unity` key is set, the harness also checks that Unity.exe exists and whether an Editor currently holds the project. When the `spacetime` key is set, it also checks for the .NET 10 SDK and the SpacetimeDB CLI. `--stage device` checks that an Android device is connected over adb and awake.
5. `run baseline`: runs the existing test suite (the `regression` key). Every test must pass, and the list is then written to `harness/baseline/suite.json`. C-REGRESS compares against this list.

## Writing checks

```python
from dsl import ut, et, dt, regress

ut("Game.Tests", "HudTests.ShowsHealth", "HudTests.HidesOnDeath")   # PlayMode, two specific tests
ut("Game.Tests", "HudTests")                                         # every test in the HudTests class
et("Game.Editor.Tests", "BuildTests.SceneListComplete")             # EditMode
ut("Game.Tests", category="Network")                                 # a whole category
dt("Server.Tests", "LoginTests.WrongPasswordFails", server=True)     # dotnet test, needs the server running
regress()                                                            # no existing test lost, none broken
```

How the harness reads test names:

- A name matches the end of the full name: `"HudTests.ShowsHealth"` matches `Game.Tests.HudTests.ShowsHealth` and its parameterized variants too.
- A class name means every test in the class. If one test in the class is red, the check is red.
- A declared name that is missing from the results, or that is red, makes the check red.
- Other tests that fail in the same run only produce a warning by default, logged to `harness/logs/other_red.md`. Set `"other_red": "fail"` to make them turn the check red.
- A test that is red because another task is escalated is listed as "đỏ đã biết" (known red) and does not count against the task being checked.
- If you declare no names (only an assembly or a category), every test that runs must pass.

When you write tests:

- Do not put `[Explicit]` on a test that a task declares: Unity batch mode skips it.
- A task that has files matching `unity_code` automatically gets C-COMPILE (compiles cleanly). Files matching `gameplay_code` add C-REGRESS.
- Several checks on the same assembly with the same filter in one post run Unity only once.

## When the Editor is open

Unity allows only one process per project.

- If a check needs Unity in batch mode while the Editor is open, the harness closes the Editor with `unity_cli`, runs the tests, and opens it again. Without `unity_cli` the check errors out (code 2) and tells you to close the Editor. `"unity_headless": true` reopens the Editor without a window.
- Runs covered by `live_tests` (by category or assembly) go into the open Editor through `HarnessTests.cs`. The Editor has a window, so frame timing and clip recording behave like on a real machine. `run post ID --batch` forces batch mode.
- In the open Editor, red tests in the Network category are run again once on their own, as long as the number of red tests is no more than `live_retry_max` (default 3). The result says "chạy lại mới đạt" (passed on rerun) and is saved to `harness/logs/flaky.jsonl`.
- If Unity hangs after it has written its results, and the result file stays unchanged for `hang_after_results` seconds (default 90), the harness kills that process.

## When the test suite is large

Each post has to close the Editor, run the whole assembly in batch mode and reopen the Editor, which can take ten minutes or more. A test that is already red somewhere else also makes unrelated tasks fail. What we do today:

1. `"task_tests_only": true`: a normal task runs only the tests it declares, filtered with `-testFilter`. The gate still runs the whole suite.
2. Declare a class name instead of individual tests when you want the whole class.
3. Red tests outside the criteria only produce a warning and go into `other_red.md`. Clean them up in a separate task.
4. The coordinator runs the whole suite by hand every 3 or 4 tasks: `bash harness/tools/ut.sh PlayMode "Game.Tests"`.
5. If you have `HarnessTests.cs`, turn on `"live_named": true` so named tests also run inside the open Editor.
6. Put files that Unity rewrites by itself when it opens the project (materials from old packs, settings) into `scope_ignore`.

C-REGRESS and the gate do not change: a red test is red.

## Running the tools by hand

```bash
bash harness/tools/ut.sh PlayMode "Game.Tests" "!Network;!Playtest"   # batch, prints each red test with its message
bash harness/tools/lt.sh HudTests                                      # inside the open Editor
bash harness/tools/lt.sh Clip18 playmode explicit                      # an [Explicit] test, for example recording a clip
```

| Variable | Used by | Meaning |
|---|---|---|
| `UNITY_EXE` | `ut.sh` | path to Unity.exe, replaces the `unity` key |
| `UNITY_HEADLESS=1` | `ut.sh` | reopen the Editor without a window |
| `UT_NEED_GB`, `LT_NEED_GB` | `ut.sh`, `lt.sh` | GB of free RAM needed before a run (defaults 16 and 12) |
| `RAM_GUARD=0` | both | skip the wait for RAM |
| `LT_STALL` | `lt.sh` | seconds of no change in Editor.log before the run is treated as dead (default 900) |
| `UNITY_EDITOR_LOG` | `lt.sh` | path to Editor.log if it is not in the default place |

- `ram_guard.sh` waits until enough RAM is free. If the wait times out and RAM is still short, it exits with 3 and prints the processes using the most RAM. It never kills a process.
- When `lt.sh` sees the "Scene(s) Have Been Modified" dialog for a temporary test scene, it clicks "Don't Save". For a real scene with unsaved edits it does not click anything. It only tells you, so you can answer yourself.
- When `lt.sh` finds the test runner throwing an error in Editor.log (usually because of a compile in the middle of the run), or the log has not changed for more than `LT_STALL` seconds, it cancels the run and exits with 4.

## SpacetimeDB

Add the keys `spacetime`, `server_uri`, `cli_server`, `database`, `module`, `server_data`, `server_code`, `bindings` (see [Config](06-reference-config.md#unity-and-spacetimedb-keys)). Then:

- `run server start|status|publish`. `publish` deletes the old data on the local server, publishes the new module, then loads `seed_config`.
- A task with files matching `server_code` gets C-SERVER-BUILD (the module builds) and C-BINDINGS (the committed client code matches the code generated from the module).
- Generated code goes to `bindings.out`. Add that folder to `always_allowed`.

## Problems we have hit

| Symptom | Cause | How to avoid it |
|---|---|---|
| A second Unity run exits at once with no results | another Editor holds `Temp/UnityLockfile` | close the Editor or set `unity_cli` |
| A declared test is reported as "chưa có test" (no such test) | the test has `[Explicit]` | remove `[Explicit]` |
| The machine freezes while tests run | two Editors open, plus network tests, out of RAM | let `ram_guard.sh` wait; do not open two Editors |
| `lt.sh` hangs forever, the Editor does not respond | a save-scene dialog is waiting | `dismiss_dialog.ps1` (called automatically); for a real scene, answer it yourself |
| `lt.sh` reports "running" for a very long time | editing a script mid-run killed that run | do not edit anything while tests run; `lt.sh` cancels by itself and exits with 4 |
| A build script changes the product name | PlayerSettings were not restored | restore them in `finally`. `ProjectSettings/**` is outside the scope of any task that does not declare it |
| Regenerating client code changes the GUID of every file | the whole folder was deleted along with its `.meta` files | generate into a temporary folder, then sync file by file |
