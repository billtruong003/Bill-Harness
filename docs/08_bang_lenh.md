# 8. Bảng lệnh

`run` = `powershell -File harness/run.ps1` (Windows) hoặc `sh harness/run.sh` (macOS/Linux). Mọi lệnh chạy từ gốc repo.

## Dữ liệu task

| Lệnh | Làm gì | Thoát 1 khi |
|---|---|---|
| `run validate` | kiểm dữ liệu task | có lỗi dữ liệu |
| `run missing [--scope PHASE]` | liệt kê tiêu chí chưa có check | phase đã armed còn thiếu check (hay phase ở `--scope` còn thiếu) |
| `run init` | tạo `state.json` với mọi task ở trạng thái todo | |
| `run sync [--dry] [--force]` | thêm task mới vào state, đánh dấu task đã xoá là not-applicable | xoá quá 8 task hoặc còn task phụ thuộc mà thiếu `--force` |
| `run report` | sinh `TASKS.md`, `STATUS.md`, `rules.gen.md` | dữ liệu lỗi |

## Chạy task

| Lệnh | Làm gì |
|---|---|
| `run next [--phase P] [--max N] [--dry]` | task mở được. `--max`: số task được mở cùng lúc (mặc định 1). `--dry`: in tới 10 task |
| `run start ID` | mở task (cây git phải sạch), ghi commit gốc |
| `run prompt ID` | in lời dặn cho người thi hành |
| `run post ID --dry` | chạy mọi check, không ghi trạng thái, không tính lượt |
| `run post ID` | chấm thật. Thoát 0 xanh, 1 đỏ, 2 lỗi môi trường, 3 chờ người |
| `run integrate ID` | tích hợp task xanh hay chờ người (cổng phải xanh). Cây phải sạch |
| `bash harness/tools/fin.sh ID "mô tả"` | commit việc, integrate, commit state |
| `run reopen ID --reason "..." [--base HEAD]` | thêm một lượt cho task kẹt. `--base` dời commit gốc |
| `run mark ID not-applicable --reason "..."` | bỏ task |
| `run adopt ID[,ID2] --commit SHA --reason "..."` | nhận việc làm trước khi có harness (check vẫn phải qua) |

## Theo dõi

| Lệnh | Làm gì |
|---|---|
| `run status [--phase P]` | tình hình theo phase, hay từng task của một phase |
| `run audit [--phase P]` | chạy lại check của task đã tích hợp, báo hồi quy, cập nhật nợ duyệt |
| `run gate PHASE` | ghi `gates/PHASE/REPORT.md` |

## Môi trường

| Lệnh | Làm gì |
|---|---|
| `run bootstrap [--stage env\|server\|device]` | kiểm môi trường theo config |
| `powershell -File harness/test.ps1` | chạy test của chính harness |
| `run baseline` | (Unity) ghi danh sách test cũ cho C-REGRESS |
| `run server start\|status\|publish` | (SpacetimeDB) server local |

## Bài học

| Lệnh | Làm gì |
|---|---|
| `python harness/lib/rules.py add --task ID --check C-X --kind K --symptom "..." --cause "..." --fix "..."` | thêm một bài học |
| `python harness/lib/rules.py gen` | sinh lại `rules.gen.md` |
| `python harness/lib/rules.py lint` | kiểm bảng bài học |

`--kind` là một trong: compile, scope, check, perf, isolate, process, engine, server, harness, note.

## Chạy không người trông (Claude Code)

| Lệnh | Làm gì |
|---|---|
| `powershell -File harness/auto.ps1 -Phase P [-Id ID] [-TaskBudget 15] [-TotalBudget 70]` | một task bằng `claude -p`, rồi post và tích hợp |
| `powershell -File harness/autoloop.ps1 -Phase P -StartBalance 50` | lặp `auto.ps1` tới khi hết task, có task đỏ hoặc hết tiền |

Xem [09_dung_voi_claude.md](09_dung_voi_claude.md).
