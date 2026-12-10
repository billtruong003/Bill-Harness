# Troubleshooting

Look for the message you got in the first column. The harness prints its messages in Vietnamese, so they are shown here exactly as you will see them, followed by a short English gloss in parentheses.

## When opening a task

| You see | Why | What to do |
|---|---|---|
| `cây git chưa sạch (...)` (working tree not clean) | there are uncommitted files | commit the previous work, or add the junk files to `.gitignore` |
| `không mở được ...: chờ T-AUTH-01` (cannot open ...: waiting for T-AUTH-01) | a task it depends on is not done | do that task first |
| `phase AUTH chưa viết xong check (armed=False)` (phase AUTH checks not finished) | the phase is still a draft | write all the checks, set `"armed": True`, commit with `harness:` |
| `phase AUTH còn N tiêu chí chưa có check` (phase AUTH still has N criteria without a check) | some criteria are still MISSING | `run missing --scope AUTH` to see which ones |
| `cổng T-AUTH-GATE của phase trước chưa chạy` (gate T-AUTH-GATE of the previous phase has not run) | this phase has `after` and the previous phase has not reached its gate | finish the previous phase |
| `T-AUTH-02 đang chạy và đụng file ...` (T-AUTH-02 is running and touches file ...) | an open task touches the same file | finish the other task first |
| `Dữ liệu task có lỗi, sửa trước khi chạy` (task data has errors, fix before running) | `harness/tasks/*.py` has errors | read each error line, fix it, `run validate` |
| `FileNotFoundError ... rules.gen.md` on `run prompt` | `report` has never been run | `run report` |

## When checking

| You see | Why | What to do |
|---|---|---|
| C-SCOPE red because of `__pycache__/...`, `.pytest_cache/...` | junk files not yet in `.gitignore` | add them to `.gitignore` at the repo root |
| C-SCOPE red because of a harness file you just edited | the commit that changed the harness is missing the prefix | start the commit title with `harness:` |
| C-SCOPE red because of `harness/approvals/...` | the agent wrote an approval file, or the approval file was committed with an AI co-author line | the reviewer recreates it and commits it themselves |
| C-RESULT red | the file or a section is missing | four headings containing "Đã làm", "Kiểm tra", "Lệch", "Chưa xong" (Done, Checks, Deviations, Not finished) |
| `thoát 0 nhưng thiếu chữ '...' trong output` (exit 0 but the text '...' is missing from the output) | the command ran but did not run the expected test (wrong name, wrong file) | check the test name and the path |
| A `LỖI` (error) line (code 2) | missing tool, timeout, server down | fix the environment. This post does not count as an attempt |
| Stuck waiting for approval even though the approval file exists | wrong `reviewer` name, badly formatted `date`, empty `note`, not committed, edited after the commit, or the commit has an AI line | read the reason printed in parentheses on the `CHỜ` (pending) line |
| `... đang ở trạng thái integrated; chỉ post task đang mở` (... is in status integrated; only post an open task) | the task is already done | use `run audit` to rerun the checks of finished tasks |

## When integrating and later

| You see | Why | What to do |
|---|---|---|
| `T-AUTH-GATE là cổng và còn chờ duyệt` (T-AUTH-GATE is a gate and is still waiting for approval) | a gate must be approved first | run `run approve T-AUTH-GATE`, `run post`, then `run finish` |
| `còn N file chưa commit` (N files still uncommitted) on integrate | the working tree is not clean | commit, or use `run finish` (it commits for you) |
| `từ chối tích hợp ...: nội dung file đã thay đổi sau lần post xanh` (files changed after green post) | files were modified after `post` passed | rerun `run post`, then `integrate` / `finish` |
| Task escalated | red `max_attempts` times | write `DIAGNOSIS.md`, fix the root cause, `run reopen --reason "..."` |
| `từ chối lưu: attempts của ... giảm` (refusing to save: attempts of ... went down) | someone copied an old `state.json` over the current one | restore `state.json` from git. To get more attempts, use `reopen` |
| `HỒI QUY T-AUTH-01: ...` (REGRESSION T-AUTH-01: ...) during audit | later work broke earlier work | fix it in a new task, or in the gate (add files through `PATCH`) |

## Environment

| You see | Why | What to do |
|---|---|---|
| `run.sh` reports `python: not found` (macOS, Linux) | the machine only has `python3` | `export PYTHON=python3` |
| Warning `LF will be replaced by CRLF` | Git on Windows | harmless. `harness/.gitattributes` keeps `.sh` and `.py` files at LF |
| Vietnamese text is garbled in PowerShell | the console code page | `chcp 65001`, or use Windows Terminal |
| You want to try commands without touching the real state | | copy `state.json` somewhere else and point `HARNESS_STATE` at the copy |

## Checking the harness itself

```
python -m unittest discover -s harness/tests -t harness -v
python examples/demo_autopilot.py
```

The first command runs the harness test suite on temporary repos. The second runs a full sample phase. If both pass and your project still fails, the problem is in your task data, your config or your environment.
