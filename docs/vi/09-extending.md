# Bên trong và cách mở rộng

Trang này cho người muốn sửa harness: thêm loại check, đổi lời dặn, đọc state bằng script. Sửa harness là việc của người điều phối, commit với tiêu đề `harness:`, và chạy `harness/test.ps1` trước khi commit.

## Thư mục `harness/`

| Đường dẫn | Là gì | Ai sửa |
|---|---|---|
| `run.ps1`, `run.sh` | lối vào các lệnh, gọi `lib/cli.py` | ít khi sửa |
| `config.json` | cấu hình dự án | người điều phối |
| `tasks/*.py` | dữ liệu phase và task | người điều phối |
| `PLAN.md` | bối cảnh, quyết định, luật riêng | người điều phối |
| `CONTRACTS.md` | check gọi gì, đọc kết quả ở đâu, để người thi hành hiểu check | người điều phối |
| `prompts/task.md.tmpl` | mẫu lời dặn của `run prompt` | người điều phối |
| `lessons.md` | bài học, chỉ thêm dòng | `run lesson add` |
| `memory/core.md`, `memory/index.db` | Pin Memory (≤30 dòng) và Hybrid Memory (SQLite FTS5 + Vector) | `core.md` người sửa; `index.db` tự động (`run mem`) |
| `quarantine.json` | sổ cách ly flaky test thống nhất | tự động (`run quarantine`) |
| `thresholds.json` | ngưỡng số. Hiện chỉ check `bots` đọc, nhưng không task nào được sửa nó | người duyệt |
| `approvals/` | file duyệt | chỉ người duyệt |
| `results/` | file kết quả của từng task | người thi hành |
| `gates/`, `baseline/` | báo cáo cổng, danh sách test cũ (Unity) | lệnh của harness |
| `MORNING_BRIEF.md` | báo cáo tổng hợp sau phiên `run autopilot` xuyên đêm | tự động |
| `lib/` | mã nguồn lõi + `adapters/` (`unity`, `spacetimedb`, `playwright`) | người điều phối, qua commit `harness:` |
| `tests/` | test của chính harness | |

## Mã nguồn trong `lib/`

| File | Làm gì |
|---|---|
| `cli.py` | điểm vào CLI thống nhất (`run ...`) |
| `machine.py` | máy trạng thái task, lệnh `start`, `post`, `finish`, `approve`, `preflight`, `audit` |
| `models.py` | `dataclass` cho kết quả check (`CheckResult`), mã thoát, hằng số |
| `config.py` | đọc `config.json`, mặc định, danh sách `ai_trailers` và auto-detect adapter |
| `git_ops.py` | thao tác git sạch (parse rename, khoá `tree_sha`, commit, `failed.patch`, rollback) |
| `state.py` | đọc/ghi `state.json` nguyên tử + ratchet không giảm `attempts` |
| `tasks.py` | đọc `tasks/*.py`, áp `PATCH` cộng dồn, kiểm dữ liệu (`validate`), tính phạm vi file |
| `dsl.py` | các hàm `T`, `C`, `cmd`, `doc`, `manual`, `playwright`, `ut`, `dt`... |
| `checks.py` | lõi check (fail-fast, cache `tree_sha`, Ratchet 3 tầng, nén log lỗi, Test Budget, C-SCOPE, C-RESULT) |
| `quarantine.py` | sổ cách ly flaky test thống nhất (`harness/quarantine.json`) |
| `memory.py` | Hybrid Memory: Pin `core.md` + SQLite FTS5 + Vector Embedding pluggable + auto-supersede |
| `runners.py` | runner đa agent (`claude`, `codex`, `gemini`, `custom`) + model routing + watchdog + backoff 429 |
| `reviewer.py` | Adversarial Reviewer Agent độc lập chấm diff trả JSON `approve`/`reject` |
| `autopilot.py` | orchestrator chạy xuyên đêm (auto-retry, rollback & skip-and-continue, group audit, `MORNING_BRIEF.md`) |
| `approvals.py` | xác thực file duyệt đa-AI (`ai_trailers`, `reviewer_email`), tạo mẫu duyệt |
| `report.py` | sinh `TASKS.md`, `STATUS.md`, báo cáo cổng, lời dặn kèm `{{MEMORY}}` |
| `bootstrap.py` | kiểm môi trường lõi + ủy quyền kiểm tra từng adapter |
| `rules.py` | `lessons.md` và `rules.gen.md` (qua `run lesson`) |
| `globs.py` | so khớp đường dẫn với `*`, `**` |
| `adapters/` | `unity.py`, `spacetimedb.py`, `playwright.py` — thêm stack mới chỉ cần thêm 1 file |

## Thêm một loại check

Ví dụ thêm check `http(url, status)` gọi một URL và so mã trả về.

1. Trong `lib/dsl.py`, thêm hàm tạo dict:

   ```python
   def http(url, status=200):
       return {"kind": "http", "url": url, "status": status}
   ```

2. Trong `lib/checks.py`, viết hàm kiểm:

   ```python
   def check_http(ctx, task, chk):
       cid = f"C-HTTP[{chk['url'][:40]}]"
       try:
           with urllib.request.urlopen(chk["url"], timeout=10) as r:
               code = r.status
       except urllib.error.HTTPError as e:
           code = e.code
       except OSError as e:
           raise CheckError(f"không gọi được {chk['url']}: {e}")   # mã 2: lỗi môi trường
       ok = code == chk["status"]
       return result(cid, PASS if ok else FAIL, f"mã {code}, cần {chk['status']}")
   ```

   rồi thêm `"http": check_http` vào dict `KINDS` ở cuối file.

   Hàm nhận `ctx` (gốc repo, config, thư mục log), task và dict của check. Trả `result(id, mã, tóm tắt, chi tiết)` với mã `PASS`, `FAIL` hoặc `PENDING`. Khi check không chạy được, ném `CheckError` để harness ghi mã 2 và không tính lượt.

3. Trong `lib/report.py`, thêm một dòng vào `CHECK_LABEL` để `TASKS.md` và lời dặn mô tả được check:

   ```python
   "http": lambda c: f"gọi `{c['url']}` trả {c['status']}",
   ```

4. Thêm test trong `harness/tests/`, chạy `harness/test.ps1`, commit `harness: thêm check http`.

Không muốn sửa code thì dùng `cmd` với một script nhỏ của dự án. Đa số nhu cầu dừng ở đó.

## Đổi lời dặn

`harness/prompts/task.md.tmpl` là markdown thường với các chỗ trống được điền khi chạy `run prompt`:

| Chỗ trống | Điền bằng |
|---|---|
| `{{ID}}`, `{{PROJECT}}`, `{{ROOT}}`, `{{BRANCH}}` | mã task, tên dự án, đường dẫn repo, branch |
| `{{TASK_BLOCK}}` | khối mô tả task như trong `TASKS.md` |
| `{{OWNS}}`, `{{NEW}}`, `{{ALWAYS}}`, `{{FORBIDDEN}}` | file được sửa, được tạo, luôn được ghi, bị cấm |
| `{{CHECKS}}` | danh sách check phải xanh |
| `{{MEMORY}}` | bộ nhớ Hybrid gọn (≤ 900 token: Pin `core.md`, `deps`, Top-K từ `index.db`, `repo_map`, `scratchpad`) |
| `{{RULES_GEN}}` | các luật trong `rules.gen.md` |
| `{{REVIEWER}}`, `{{DEVICE}}` | tên người duyệt, tên thiết bị |

Viết lại mẫu bằng tiếng Anh cũng được, nếu agent của bạn làm việc tốt hơn với tiếng Anh. Phần do harness sinh (khối task, mô tả check) vẫn là tiếng Việt.

## Đọc state và kết quả bằng script

`harness/state.json`:

```json
{
 "version": 1,
 "audits": [{"at": "...", "phase": "AUTH", "tasks": 2, "red": [], "dir": "harness/logs/audit/..."}],
 "tasks": {
  "T-AUTH-02": {
   "status": "integrated",
   "attempts": 1, "extra_attempts": 0, "posts": 2,
   "base": "<commit gốc>", "commit": "<commit tích hợp>",
   "debt": [],
   "last_check": {"at": "...", "overall": "pending-human", "dir": "harness/logs/T-AUTH-02/2", "errors": [], "pending": ["login-msg"]},
   "history": [{"at": "...", "event": "start"}, {"at": "...", "event": "post", "overall": "red"}]
  }
 }
}
```

Mỗi lần post có `harness/logs/<ID>/<n>/verdict.json`:

```json
{"task": "T-AUTH-01", "at": "...", "overall": "green", "errors": [],
 "rows": [{"criterion": 1, "id": "C-CMD[users]", "exit": 0, "summary": "...", "detail": []}]}
```

`criterion` là số tiêu chí, `0` cho check chung. Đọc thoải mái, nhưng đừng ghi vào `state.json` bằng tay: dùng các lệnh `mark`, `reopen`, `sync`.

## Kiểm harness sau khi sửa

```
powershell -File harness/test.ps1
```

Bộ test tạo repo git tạm cho mỗi trường hợp và chạy lệnh thật, không cần Unity hay server. Với thay đổi lớn, chạy thêm `bash examples/demo.sh` để xem cả vòng.
