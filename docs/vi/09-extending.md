# Bên trong và cách mở rộng

Trang này cho người muốn sửa harness: thêm loại check, đổi lời dặn, đọc state bằng script. Sửa harness là việc của người điều phối, commit với tiêu đề `harness:`, và chạy `harness/test.ps1` trước khi commit.

## Thư mục `harness/`

| Đường dẫn | Là gì | Ai sửa |
|---|---|---|
| `run.ps1`, `run.sh` | lối vào các lệnh, gọi `lib/machine.py` | ít khi sửa |
| `config.json` | cấu hình dự án | người điều phối |
| `tasks/*.py` | dữ liệu phase và task | người điều phối |
| `PLAN.md` | bối cảnh, quyết định, luật riêng | người điều phối |
| `CONTRACTS.md` | check gọi gì, đọc kết quả ở đâu, để người thi hành hiểu check | người điều phối |
| `prompts/task.md.tmpl` | mẫu lời dặn của `run prompt` | người điều phối |
| `lessons.md` | bài học, chỉ thêm dòng | `rules.py add` |
| `thresholds.json` | ngưỡng số. Hiện chỉ check `bots` đọc, nhưng không task nào được sửa nó | người duyệt |
| `approvals/` | file duyệt | chỉ người duyệt |
| `results/` | file kết quả của từng task | người thi hành |
| `gates/`, `baseline/` | báo cáo cổng, danh sách test cũ (Unity) | lệnh của harness |
| `tools/fin.sh` | commit, tích hợp, commit state | |
| `auto.ps1`, `autoloop.ps1` | chạy task bằng Claude Code không người trông | |
| `lib/` | mã nguồn | người điều phối, qua commit `harness:` |
| `tests/` | test của chính harness | |

## Mã nguồn trong `lib/`

| File | Làm gì |
|---|---|
| `machine.py` | các lệnh `run ...`, trạng thái task, luật chuyển trạng thái, lưu `state.json` |
| `tasks.py` | đọc `tasks/*.py`, áp `PATCH`, kiểm dữ liệu (`validate`), tính phạm vi file của task |
| `dsl.py` | các hàm `T`, `C`, `cmd`, `doc`... Chỉ tạo dict, không có tác dụng phụ |
| `checks.py` | chạy từng loại check, C-SCOPE, C-RESULT, check chung, chạy test Unity và .NET |
| `approvals.py` | đọc và xác thực file duyệt, tạo mẫu `approval-request.json` |
| `report.py` | sinh `TASKS.md`, `STATUS.md`, báo cáo cổng, lời dặn |
| `bootstrap.py` | các mục kiểm môi trường, lệnh `server` của SpacetimeDB |
| `rules.py` | `lessons.md` và `rules.gen.md` |
| `globs.py` | so khớp đường dẫn với `*`, `**` |
| `project.py` | giá trị mặc định của config |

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
