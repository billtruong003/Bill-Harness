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

## Phạm vi file (`C-SCOPE`)

- Được đụng: `owns`, `new`, `removes` của task, file kết quả của chính nó, `harness/state.json`, các đường dẫn ở `always_allowed` của config.
- Không bao giờ: `harness/approvals/**`, `harness/thresholds.json`, `harness/baseline/**`, `harness/lib/**`, `harness/tasks/**`, `harness/TASKS.md`.
- Commit có tiêu đề `harness:` không tính cho task nào.

## Số lượt

Mỗi task được `max_attempts` lần post đỏ (mặc định 3). Hết lượt thì task kẹt (escalated) và có `harness/logs/<ID>/DIAGNOSIS.md`. Thêm lượt chỉ bằng `run.ps1 reopen <ID> --reason "..."`.
