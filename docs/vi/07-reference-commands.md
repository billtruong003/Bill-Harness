# Bảng lệnh

`run` nghĩa là `powershell -File harness/run.ps1` trên Windows, `sh harness/run.sh` trên macOS và Linux. Cả hai chỉ gọi `python harness/lib/machine.py` với cùng tham số. Lệnh nào cũng thoát 0 khi thành công, 1 khi bị từ chối hoặc có lỗi, trừ khi ghi khác.

## Dữ liệu task

| Lệnh | Làm gì |
|---|---|
| `run validate` | kiểm dữ liệu trong `harness/tasks/`. In từng lỗi, thoát 1 nếu có |
| `run missing [--scope AUTH]` | liệt kê tiêu chí chưa có check. Không `--scope`: thoát 1 chỉ khi phase đã armed còn thiếu |
| `run init` | tạo `state.json` lần đầu |
| `run sync [--dry] [--force]` | sau khi thêm hoặc bỏ task: thêm task mới vào state, đánh dấu task không còn trong dữ liệu là `not-applicable`. Từ chối nếu bỏ hơn 8 task hoặc còn task phụ thuộc task bị bỏ, trừ khi có `--force` |
| `run report` | sinh `TASKS.md`, `STATUS.md`, `rules.gen.md` |

## Chạy task

| Lệnh | Làm gì |
|---|---|
| `run next [--phase AUTH] [--max 1] [--dry]` | gợi ý task mở được. `--max` là số task được mở cùng lúc, trừ đi số task đang running hoặc red. `--dry` liệt kê tới 10 task, bỏ qua giới hạn |
| `run start ID` | mở task, ghi commit gốc. In lý do nếu từ chối |
| `run prompt ID` | in lời dặn cho người thi hành. Cần `rules.gen.md` (sinh bởi `report`) |
| `run post ID [--dry] [--batch]` | chấm task. Thoát 0 xanh, 1 đỏ hoặc kẹt, 3 chờ người. `--dry` không ghi trạng thái, không tính lượt. `--batch` chỉ dùng cho Unity |
| `run integrate ID` | đánh dấu task xong ở commit hiện tại. Cần task xanh hoặc chờ người (cổng thì phải xanh) và cây git sạch |
| `bash harness/tools/fin.sh ID "mô tả"` | commit phần còn lại với tiêu đề `ID: mô tả`, `integrate`, rồi commit state với tiêu đề `harness: state after ID` |
| `run reopen ID --reason "..." [--base HEAD]` | thêm một lượt cho task kẹt. `--base` dời commit gốc |
| `run mark ID not-applicable --reason "..."` | bỏ một task |
| `run adopt ID[,ID2] --commit <sha> --reason "..."` | nhận việc đã làm trước khi có harness: chạy check của task (không kiểm phạm vi, không cần file kết quả), đạt thì ghi là đã tích hợp ở commit đó |

## Theo dõi

| Lệnh | Làm gì |
|---|---|
| `run status [--phase AUTH]` | mỗi phase một dòng: số task xong trên tổng, đếm theo trạng thái, nợ duyệt. Có `--phase` thì thêm từng task và lý do chưa mở được |
| `run audit [--phase AUTH]` | chạy lại check của mọi task đã tích hợp (trừ cổng). Cập nhật nợ duyệt. Thoát 1 nếu có hồi quy. `audit.ps1` là lối tắt của lệnh này |
| `run gate AUTH` | ghi `harness/gates/AUTH/REPORT.md` |

## Môi trường

| Lệnh | Làm gì |
|---|---|
| `run bootstrap [--stage env\|server\|device]` | kiểm các mục môi trường trong config. `bootstrap.ps1 -Stage env` là lối tắt |
| `run server start\|status\|publish` | chỉ cho SpacetimeDB |
| `run baseline` | chỉ cho Unity: ghi danh sách bộ test cũ cho C-REGRESS |

## Bài học

```
python harness/lib/rules.py add --task ID --check <check> --kind <lớp> --symptom "..." --cause "..." --fix "..."
python harness/lib/rules.py gen      # sinh lại rules.gen.md
python harness/lib/rules.py lint     # kiểm lessons.md
```

`--kind` là một trong: `compile`, `scope`, `check`, `perf`, `isolate`, `process`, `engine`, `server`, `harness`, `note`. Bài học thành luật (vào `rules.gen.md`) khi `--check` khác `-` và `--fix` không bắt đầu bằng `(giải quyết`.

## Kiểm chính harness

```
powershell -File harness/test.ps1
```

Chạy bộ test của harness trên các repo git tạm. Không cần Unity hay server. Cần thư mục `harness/tests`.

## `auto.ps1` và `autoloop.ps1`

Chỉ chạy trên Windows PowerShell, cần lệnh `claude` (Claude Code CLI) trên PATH.

`auto.ps1` chạy một task bằng `claude -p` rồi tự post và tích hợp:

| Tham số | Mặc định | Nghĩa |
|---|---|---|
| `-Phase` | | lấy task đầu tiên mở được của phase này |
| `-Id` | | hoặc chỉ định task |
| `-TaskBudget` | `15` | trần đô la cho task này (`--max-budget-usd`) |
| `-TotalBudget` | `70` | trần tổng, tính từ sổ `harness/logs/auto/spend.json` |
| `-Model` | `claude-opus-5-5` | model cho agent |
| `-ExtraPrompt` | | file markdown nối thêm vào lời dặn |
| `-CoAuthor` | `Claude Opus 5.5 <noreply@anthropic.com>` | dòng đồng tác giả trong commit |
| `-AllowLogin` | | chạy bằng gói đăng nhập khi không có `ANTHROPIC_API_KEY` |

Thoát 0 khi task đã tích hợp (kể cả còn chờ duyệt), 1 khi đỏ hoặc khi `approvals/`, `thresholds.json` bị đụng, 2 khi không chạy được (thiếu key, vượt trần, cây chưa sạch).

`autoloop.ps1` gọi `auto.ps1` lần lượt cho từng task mở được của một phase, bỏ qua cổng:

| Tham số | Mặc định | Nghĩa |
|---|---|---|
| `-Phase` | bắt buộc | phase cần chạy |
| `-StartBalance` | bắt buộc | số tiền hiện có, dùng để tính phần còn lại |
| `-MinLeft` | `4` | dừng khi còn dưới mức này |
| `-TaskCap` | `20` | trần mỗi task |
| `-Model` | `claude-opus-5-5` | |

Dừng khi hết task mở được, có task không xanh, hoặc tiền còn dưới `MinLeft`. Báo cáo ở `harness/logs/auto/REPORT.md`.

## File harness tạo ra

| File | Ai ghi | Vào git |
|---|---|---|
| `harness/state.json` | lệnh của harness | có |
| `harness/STATUS.md`, `TASKS.md`, `rules.gen.md` | `run report` | có |
| `harness/gates/<PHASE>/REPORT.md` | `run gate` | có |
| `harness/logs/<ID>/<n>/` | `post` (n là thứ tự lần post thật; `post --dry` ghi vào `dry-<thời điểm>/`): `verdict.json`, log từng lệnh, `approval-request.json` khi chờ người | không |
| `harness/logs/<ID>/DIAGNOSIS.md` | `post` khi task kẹt (bạn điền tiếp) | không |
| `harness/logs/audit/`, `logs/adopt/` | `audit`, `adopt` | không |
| `harness/results/<ID>.md` | người thi hành | có |
| `harness/approvals/<ID>.json` | chỉ người duyệt | có |
