# 9. Dùng với Claude Code

Harness không phụ thuộc agent nào. Trang này mô tả ba cách dùng với Claude Code, từ ít tự động tới nhiều tự động.

## Đoạn cho CLAUDE.md

Thêm đoạn này vào `CLAUDE.md` ở gốc repo. Agent nào mở repo cũng đọc nó.

```markdown
## Harness

Việc đi qua `harness/`. Đọc `harness/PLAN.md` và chạy `powershell -File harness/run.ps1 status` trước khi làm.

- Mỗi lúc chỉ một task mở: `run.ps1 next` → `start <ID>` → làm → `post <ID> --dry` → `post <ID>` → `bash harness/tools/fin.sh <ID> "mô tả"`.
- Chỉ sửa file trong phạm vi của task (`run.ps1 prompt <ID>` in ra phạm vi). Cần file khác thì dừng và hỏi.
- Không bao giờ tạo, sửa hay commit `harness/approvals/`. Không sửa `harness/thresholds.json`.
- Không nới tiêu chí hay ngưỡng cho xanh. Số nào vượt thì sửa, hoặc ghi rõ và hỏi.
- Sửa harness (task, check, lib) thì commit riêng, tiêu đề bắt đầu bằng `harness:`.
- Đỏ 3 lần thì task kẹt: ghi `harness/logs/<ID>/DIAGNOSIS.md` rồi báo, không tự `reopen`.
- Gặp lỗi đáng nhớ: `python harness/lib/rules.py add ...`.
```

## Cách 1: bạn điều phối, Claude làm từng task

1. `run start T-AUTH-01`
2. Trong Claude Code: "Làm task T-AUTH-01. Lời dặn: chạy `powershell -File harness/run.ps1 prompt T-AUTH-01` rồi làm đúng theo đó, tự `post --dry` tới khi xanh, commit, không integrate."
3. Bạn xem diff, rồi `run post T-AUTH-01` và `fin.sh`.

## Cách 2: một phiên Claude điều phối cả phase

Giao: "Chạy phase AUTH qua harness tới cổng. Mỗi task: start, làm (hoặc giao subagent với lời dặn từ `run prompt`), post, fin.sh. Dừng ở cổng để mình duyệt."

Phiên điều phối giữ thứ tự, sửa check sai bằng commit `harness:`, và ghi bài học. Cần hai điều:

- Một task mỗi lần (harness tự chặn).
- Agent con chỉ được đọc lời dặn của task nó làm.

## Cách 3: chạy không người trông (`auto.ps1`)

Dùng khi muốn để máy chạy qua đêm với trần tiền rõ ràng.

```powershell
$env:ANTHROPIC_API_KEY = "<key của bạn>"
powershell -File harness/auto.ps1 -Phase AUTH -TaskBudget 10 -TotalBudget 40
```

`auto.ps1` làm tuần tự:

1. Kiểm key và trần tiền (sổ chi tiêu ở `harness/logs/auto/spend.json`).
2. Cây phải sạch. Chọn task đầu tiên mở được của phase (hoặc task ở `-Id`), rồi `start`.
3. Ghép lời dặn của harness với phần "chạy không người". Thêm `-ExtraPrompt file.md` cho luật riêng, ví dụ lệnh test đầy đủ của project.
4. Gọi `claude -p` với trần `--max-budget-usd`. Agent không được dùng lệnh `git push`, `ssh`, và không được sửa `approvals/` hay `thresholds.json`.
5. Rào chắn: approvals hay thresholds bị đụng thì dừng, không tích hợp.
6. `post` thật. Xanh hay chờ người thì `fin.sh`, đỏ thì dừng.

Chạy cả phase:

```powershell
powershell -File harness/autoloop.ps1 -Phase AUTH -StartBalance 50 -MinLeft 4 -TaskCap 15
```

Vòng lặp dừng khi: hết task mở được, còn lại chỉ cổng, có task đỏ, hoặc tiền còn dưới `MinLeft`. Báo cáo ghi ở `harness/logs/auto/REPORT.md`.

Lưu ý:

- Chưa có key thì script dừng. Thêm `-AllowLogin` để chạy bằng gói đăng nhập.
- `-Model` mặc định là `claude-opus-5-5`. `-CoAuthor` là dòng đồng tác giả trong commit.
- Cổng không bao giờ tự qua: nó luôn chờ bạn duyệt.

## Bài học

Khi một lỗi tốn hơn 20 phút, hoặc lặp lại lần hai:

```powershell
python harness/lib/rules.py add --task T-AUTH-02 --check C-SCOPE --kind scope `
  --symptom "Commit dính file .env.local" `
  --cause "Script dev tạo .env.local mà .gitignore chưa có" `
  --fix "Thêm .env.local vào .gitignore; task không bao giờ commit file .env"
```

- Cột Check ghi tên check hay file harness thi hành luật đó. Có cột này thì bài học vào `rules.gen.md`, và lời dặn của mọi task sau đều chép nó.
- Bài học chỉ để ghi nhớ thì ghi `--check -`, hoặc cho `--fix` bắt đầu bằng `(giải quyết: ...)`.
- `lessons.md` chỉ thêm dòng. Muốn sửa một bài học thì thêm dòng mới trỏ về mã cũ.
