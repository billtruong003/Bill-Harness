# 2. Cài vào project

Làm một lần cho mỗi repo. Khoảng 15 phút. Ví dụ dưới đây là Windows PowerShell. Trên macOS/Linux thay `powershell -File harness/run.ps1` bằng `sh harness/run.sh`.

## Bước 0. Điều kiện

- Repo đã là git, có ít nhất một commit, cây sạch (`git status` không còn gì).
- Có Python 3.9+ trên PATH (`python --version`).
- Windows: có Git Bash (đi kèm Git for Windows) để chạy `tools/fin.sh`.

## Bước 1. Chép thư mục `harness`

```powershell
Copy-Item -Recurse D:\Project\harness-kit\harness <repo>\harness
```

Tên thư mục phải đúng là `harness`, nằm ở gốc repo. Nhiều đường dẫn trong code ghi cứng `harness/...`.

Không cần thư mục `harness/tests` trong project. Giữ lại cũng được, nó chỉ chạy khi bạn gọi `test.ps1`.

## Bước 2. Bỏ qua log và cache

Thêm vào `.gitignore` ở gốc repo (nếu chưa có):

```
__pycache__/
```

`harness/.gitignore` đã bỏ qua `harness/logs/`. Nếu test của project sinh file rác (`.pytest_cache/`, `coverage/`, `node_modules/`...), cũng thêm vào `.gitignore`. File chưa bỏ qua sẽ bị C-SCOPE tính là "file ngoài phạm vi".

## Bước 3. Sửa `harness/config.json`

Tối thiểu bốn khoá:

```json
{
  "project_name": "Shop API",
  "reviewer": "Lan",
  "branch": "main",
  "max_attempts": 3
}
```

- `reviewer` là chữ người duyệt sẽ ghi vào file duyệt. Phải trùng từng ký tự.
- Các khoá khác (`generic_checks`, `always_allowed`, `bootstrap`...) xem [05_cau_hinh.md](05_cau_hinh.md).

## Bước 4. Kiểm môi trường

```powershell
powershell -File harness/run.ps1 bootstrap
```

Mặc định lệnh chỉ kiểm git và Python. Muốn kiểm thêm Node, Docker hay database thì khai trong `bootstrap.env` (xem [05_cau_hinh.md](05_cau_hinh.md#bootstrap)). Mục nào đỏ thì sửa theo gợi ý ở cuối dòng. Lệnh không tự sửa gì.

## Bước 5. Viết PLAN.md

Mở `harness/PLAN.md`, điền:

- Bối cảnh: sản phẩm, công nghệ, cách chạy test.
- Quyết định đã chốt.
- Luật riêng của project.
- "Sự thật đã kiểm chứng": những gì đã đo hay thử thật.

Người thi hành đọc file này trước mỗi task. Agent mất ngữ cảnh cũng đọc lại từ đây.

## Bước 6. Viết phase đầu tiên

```powershell
Rename-Item harness/tasks/10_example.py 10_auth.py
```

Sửa file theo hướng dẫn ở [04_viet_task.md](04_viet_task.md). Bắt đầu nhỏ: 2 đến 4 task và một cổng.

## Bước 7. Kiểm dữ liệu task

```powershell
powershell -File harness/run.ps1 validate
powershell -File harness/run.ps1 missing
```

- `validate` thoát 0 khi dữ liệu sạch: mã không trùng, phụ thuộc ở nhóm trước, task cùng nhóm không chung file, file `owns` có thật.
- `missing` liệt kê tiêu chí chưa có check. Phase có `armed: True` thì phải không còn dòng nào.

## Bước 8. Ghi trạng thái ban đầu và commit

```powershell
powershell -File harness/run.ps1 init
powershell -File harness/run.ps1 report
git add harness .gitignore
git commit -m "harness: add harness"
```

Tiêu đề commit bảo trì harness **phải** bắt đầu bằng `harness:`. C-SCOPE bỏ qua các commit này, nên sửa harness giữa chừng không làm task đang mở đỏ.

## Bước 9. Chạy task đầu tiên

```powershell
powershell -File harness/run.ps1 next
powershell -File harness/run.ps1 start T-AUTH-01
```

Tiếp theo làm theo [03_vong_doi_task.md](03_vong_doi_task.md).

## Bước 10. (Tuỳ chọn) Cho agent biết luật

Nếu dùng Claude Code hay agent khác, thêm đoạn ở [09_dung_voi_claude.md](09_dung_voi_claude.md#đoạn-cho-claudemd) vào `CLAUDE.md` ở gốc repo.

## Gỡ harness

Xoá thư mục `harness/` rồi commit. Harness không sửa gì ngoài thư mục đó, trừ các commit bạn tạo qua `fin.sh`.
