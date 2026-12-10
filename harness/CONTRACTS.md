# Hợp đồng của check

Check gọi gì, chờ gì, đọc kết quả ở đâu. Agent thi hành đọc file này để biết làm sao cho check thấy việc của mình.
Thêm mục cho từng lệnh `cmd` mà project dùng.

## Mã thoát của check

| Mã | Nghĩa | Ai sửa |
|---|---|---|
| 0 | Đạt | |
| 1 | Đỏ: việc của task chưa đúng | người thi hành |
| 2 | Lỗi: check không chạy được (thiếu công cụ, server tắt) | người điều phối / môi trường |
| 3 | Chờ người: cần `harness/approvals/<ID>.json` | người duyệt |

## Lệnh `cmd` (`C-CMD[...]`)

- Chạy ở gốc repo (hoặc `cwd` của check). Thoát 0 là đạt.
- `expect`: chữ phải có trong output, để test không tồn tại không thể "đạt".
- Log đầy đủ ở `harness/logs/<ID>/<lần post>/cmd_<tên>.log`.
- <Ghi ở đây lệnh test của project, ví dụ: `python -m pytest -q` cần `pip install -r requirements-dev.txt`.>

## Tài liệu (`C-DOC[...]`)

File phải có và chứa đủ các chữ đã khai (thường là tên mục).

## File kết quả `harness/results/<ID>.md` (`C-RESULT`)

Có bốn mục, tên mục chứa các chữ: "Đã làm", "Kiểm tra", "Lệch", "Chưa xong".

## Phạm vi file (`C-SCOPE`) & Khoá cây file (`tree_sha`)

- `C-SCOPE` và `C-RESULT` luôn chạy **trước** các check nặng (fail-fast).
- Được đụng: `owns`, `new`, `removes` của task, file kết quả của chính nó, `harness/state.json`, các đường dẫn ở `always_allowed` của config.
- Không bao giờ: `harness/approvals/**`, `harness/thresholds.json`, `harness/baseline/**`, `harness/lib/**`, `harness/tasks/**`, `harness/TASKS.md`, `harness/quarantine.json`.
- Commit có tiêu đề `harness:` chỉ được miễn cho các file **bên trong `harness/`** (không miễn file source code).
- `post` xanh lưu `tree_sha`; `integrate`/`finish` từ chối nếu cây file thay đổi sau lần `post` xanh.

## Số lượt & Test Budget

- Mỗi task được `max_attempts` lần post đỏ (mặc định 3). Hết lượt thì task kẹt (`escalated`), lưu `failed.patch` + `DIAGNOSIS.md`, rollback sạch repo (trong `autopilot`). Thêm lượt chỉ bằng `run reopen <ID> --reason "..."`.
- Test mới vượt `test_budget` theo cỡ task (`S`/`M`/`L`) sẽ bị gắn cảnh báo (hoặc đỏ nếu `test_budget_mode = "fail"`).
