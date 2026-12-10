# Bảng lệnh

`run` nghĩa là `powershell -File harness/run.ps1` trên Windows, `sh harness/run.sh` trên macOS và Linux. Cả hai gọi `python harness/lib/cli.py` với cùng tham số. Lệnh nào cũng thoát 0 khi thành công, 1 khi bị từ chối hoặc có lỗi, trừ khi ghi khác.

## Dữ liệu task & chuẩn bị

| Lệnh | Làm gì |
|---|---|
| `run validate [--json]` | kiểm dữ liệu trong `harness/tasks/`. In từng lỗi, thoát 1 nếu có |
| `run preflight [--phase AUTH] [--json]` | kiểm trước khi chạy đêm: `validate` + `bootstrap env` + cảnh báo check thiếu `expect`, task `L` quá to, test xanh sẵn |
| `run missing [--scope AUTH]` | liệt kê tiêu chí chưa có check |
| `run init` | tạo `state.json` lần đầu |
| `run sync [--dry] [--force]` | đồng bộ task mới/bỏ vào `state.json` |
| `run report` | sinh `TASKS.md`, `STATUS.md`, `rules.gen.md` |

## Chạy tự động xuyên đêm (Autopilot)

| Lệnh | Làm gì |
|---|---|
| `run autopilot [--phase AUTH] [--budget 50] [--task-budget 15] [--runner claude\|codex\|gemini\|custom] [--model ...] [--no-review] [--review-rounds 2] [--timeout 1800]` | chạy liên tục mọi task thường mở được: phiên sạch kèm Hybrid Memory → Worker → Mechanical Gate → Adversarial Reviewer → auto-retry nén lỗi → rollback & nhảy nhánh khi kẹt → auto-audit sau mỗi nhóm → xuất `harness/MORNING_BRIEF.md` |

## Chạy từng task

| Lệnh | Làm gì |
|---|---|
| `run next [--phase AUTH] [--max 1] [--dry] [--json]` | gợi ý task mở được |
| `run start ID` | mở task, ghi commit gốc |
| `run prompt ID` | in lời dặn kèm bộ nhớ Hybrid gọn (không cần chạy `report` trước) |
| `run post ID [--dry] [--all] [--no-cache] [--tier fast\|group\|full] [--batch] [--json]` | chấm task (fail-fast `C-SCOPE`/`C-RESULT` trước; tái sử dụng cache từ `post --dry` nếu `tree_sha` không đổi). Thoát 0 xanh, 1 đỏ/kẹt, 3 chờ người |
| `run integrate ID` | đánh dấu task xong sau khi xác minh cây sạch và `tree_sha` khớp lần `post` xanh |
| `run finish ID "mô tả" [--coauthor "..."]` | thuần Python (thay `fin.sh`): kiểm `tree_sha`, commit code task, `integrate`, commit `state.json` và ghi summary vào Hybrid Memory |
| `run approve ID [--key K --note "..."]` | duyệt tương tác (hoặc qua tham số) cho mục `manual`, tự ghi `harness/approvals/<ID>.json` và commit sạch không trailer AI |
| `run reopen ID --reason "..." [--base HEAD]` | thêm một lượt cho task kẹt |
| `run mark ID not-applicable --reason "..."` | bỏ một task |
| `run adopt ID[,ID2] --commit <sha> --reason "..."` | nhận việc đã làm trước khi có harness |

## Theo dõi, Bộ nhớ & Quarantine

| Lệnh | Làm gì |
|---|---|
| `run status [--phase AUTH] [--json]` | tóm tắt tiến độ từng phase |
| `run audit [--phase AUTH] [--batch] [--json]` | chạy lại check (tầng `group`) của mọi task đã tích hợp, cập nhật nợ duyệt |
| `run gate AUTH` | ghi `harness/gates/AUTH/REPORT.md` |
| `run mem search "<query>" [--top 5] [--kind ...] [--json]` | tìm kiếm Hybrid (SQLite FTS5 + Vector Embedding) trên bộ nhớ dự án |
| `run mem add --kind summary\|pitfall\|decision\|diagnosis --topic T --title "..." --body "..." [--files ...] [--tags ...]` | thêm mục nhớ mới (tự động `superseded` bản cũ cùng topic) |
| `run mem stats [--json]` | xem số lượng mục active/superseded và trạng thái vector |
| `run mem migrate-lessons` | chuyển bài học từ `lessons.md` sang `index.db` |
| `run mem reindex` | tính lại chỉ mục FTS5 và vector cho mọi mục active |
| `run quarantine list [--json]` / `run quarantine clear <tên>` | xem hoặc gỡ flaky test khỏi `harness/quarantine.json` |
| `run lesson add\|gen\|lint` | quản lý `harness/lessons.md` và `rules.gen.md` |

## Môi trường & Adapter

| Lệnh | Làm gì |
|---|---|
| `run bootstrap [--stage env\|server\|device]` | kiểm môi trường lõi + các adapter đang bật |
| `run server start\|status\|publish` | adapter `spacetimedb` |
| `run baseline` | adapter `unity`: chụp danh sách test chuẩn cho `C-REGRESS` |

## Kiểm chính harness

```bash
python -m unittest discover -s harness/tests -t harness -v
```
