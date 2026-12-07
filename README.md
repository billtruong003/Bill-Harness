# harness-kit

**Đọc tài liệu trên web:** https://billtruong003.github.io/Bill-Harness/

Bộ máy chạy việc theo task cho một repo git. Bạn viết task kèm cách kiểm (check), người hoặc agent AI làm, harness chấm. Task chỉ được tích hợp khi check xanh, chỉ đụng file của nó, và có file kết quả. Mục nào cần mắt người thì chờ người duyệt tự commit file duyệt.

Tách từ harness của project Animals Survival (Unity). Lõi không còn dính Unity: check `cmd` chạy được mọi lệnh test (pytest, npm test, go test, dotnet test...). Phần Unity và SpacetimeDB vẫn còn, thành phần tuỳ chọn.

## Nó giải quyết gì

- **Agent nói "xong" nhưng chưa xong.** Harness tự chạy check và ghi kết quả. Lời của agent không được tính.
- **Agent sửa lan sang file khác.** C-SCOPE so mọi file đã đổi với danh sách file của task. Lệch một file là đỏ.
- **Agent tự nới tiêu chí hay tự duyệt.** Task, ngưỡng và file duyệt nằm ngoài phạm vi của mọi task. File duyệt có dòng `Co-Authored-By` của AI thì không tính.
- **Sửa mãi không xong.** Đỏ 3 lần thì task bị khoá (escalated) và phải có chẩn đoán. Muốn thêm lượt thì người phải mở lại.
- **Sửa chỗ này hỏng chỗ kia.** `audit` chạy lại check của mọi task đã xong. Cổng phase chỉ qua khi cả phase còn xanh và người duyệt đồng ý.
- **Lỗi cũ lặp lại.** Mỗi bài học ghi vào `lessons.md`, rồi được đưa vào lời dặn của task sau.

## Thử trong 5 phút

Cần git, Python 3.9+ và pytest (`pip install pytest`).

```powershell
bash examples/demo.sh
```

Script tạo một repo tạm, chép harness vào và chạy trọn phase ví dụ: một task code có test, một task tài liệu cần người duyệt, rồi cổng phase. Có cả mấy trường hợp đỏ cố ý: thiếu file kết quả, sửa file ngoài phạm vi, file duyệt do AI ký. Đọc output là thấy cả vòng.

## Gắn vào project của bạn

```powershell
Copy-Item -Recurse D:\Project\harness-kit\harness <repo của bạn>\harness
```

Sau đó làm theo [docs/02_cai_dat.md](docs/02_cai_dat.md). Gồm 10 bước: sửa `config.json`, viết task đầu tiên, `validate`, `init`, rồi chạy task đầu.

## Thư mục

```
harness-kit/
  README.md               file này
  docs/                   hướng dẫn từng bước (đọc theo số)
  examples/demo.sh        chạy thử trọn vòng trên repo tạm
  extras/unity/           phần thêm cho project Unity (chạy test batch, chạy trong Editor đang mở)
  harness/                thư mục chép vào gốc repo của bạn (tên phải đúng là "harness")
    run.ps1, run.sh       lệnh chính: run.ps1 <lệnh> (Windows), sh run.sh <lệnh> (macOS/Linux)
    config.json           cấu hình của project
    tasks/*.py            dữ liệu task (bạn viết)
    PLAN.md               bối cảnh, quyết định, luật riêng (bạn viết)
    CONTRACTS.md          check gọi gì, đọc kết quả ở đâu (bạn bổ sung)
    lessons.md            bài học, chỉ thêm dòng
    thresholds.json       ngưỡng số đo, task không được sửa
    approvals/            file duyệt, chỉ người duyệt ghi
    results/<ID>.md       báo cáo của người làm task
    lib/                  mã của harness (Python, chỉ dùng thư viện chuẩn)
    prompts/task.md.tmpl  khung lời dặn cho người hoặc agent làm task
    tools/fin.sh          commit, tích hợp, commit trạng thái sau khi post
    auto.ps1, autoloop.ps1  chạy task bằng Claude Code không cần người ngồi trông (tuỳ chọn)
    tests/                test của chính harness (run test.ps1)
```

## Đọc tiếp

| # | Tài liệu | Khi nào đọc |
|---|---|---|
| 1 | [Khái niệm](docs/01_khai_niem.md) | Trước tiên: phase, task, nhóm, check, trạng thái, cổng |
| 2 | [Cài vào project](docs/02_cai_dat.md) | Lần đầu gắn harness |
| 3 | [Vòng đời một task](docs/03_vong_doi_task.md) | Mỗi ngày: start, post, fin, khi đỏ, khi kẹt |
| 4 | [Viết task](docs/04_viet_task.md) | Khi lên kế hoạch phase mới |
| 5 | [Cấu hình](docs/05_cau_hinh.md) | Tra từng khoá của config.json |
| 6 | [Các loại check](docs/06_loai_check.md) | Chọn cách kiểm cho tiêu chí |
| 7 | [Duyệt và cổng phase](docs/07_duyet_va_cong.md) | Dành cho người duyệt |
| 8 | [Bảng lệnh](docs/08_bang_lenh.md) | Tra nhanh |
| 9 | [Dùng với Claude Code](docs/09_dung_voi_claude.md) | Giao task cho agent, chạy không người trông |
| 10 | [Project Unity](docs/10_unity.md) | Chỉ khi project là Unity hoặc dùng SpacetimeDB |
| 11 | [Sự cố thường gặp](docs/11_su_co.md) | Khi có gì đó không chạy |

Project nhiều test, mỗi task chạy chậm: xem [Chạy nhanh khi project nhiều test](docs/05_cau_hinh.md#chạy-nhanh-khi-project-nhiều-test) (task chỉ chạy test của nó, test đỏ chỗ khác chỉ cảnh báo, cổng vẫn chạy cả bộ).

## Yêu cầu

- Git, Python 3.9+ (chỉ dùng thư viện chuẩn).
- Windows: PowerShell 5.1 cho `run.ps1`, Git Bash cho `tools/fin.sh`. macOS/Linux: `run.sh`.
- Repo một branch, không worktree. Mỗi lúc chỉ mở một task.

## Kiểm harness

```powershell
powershell -File harness/test.ps1
```

Lệnh này chạy 105 test của chính harness trên các repo git tạm, không cần Unity hay server.
