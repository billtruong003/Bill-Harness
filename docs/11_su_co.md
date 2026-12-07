# 11. Sự cố thường gặp

| Gặp | Vì sao | Làm gì |
|---|---|---|
| `cây git chưa sạch` khi start | còn file chưa commit | commit việc trước, hoặc thêm file rác vào `.gitignore` |
| `không mở được ...: chờ T-X-01` | phụ thuộc chưa xong | làm task kia trước |
| `phase X chưa viết xong check (armed=False)` | phase chưa armed | viết check, đặt `"armed": True`, commit `harness:` |
| `phase X còn N tiêu chí chưa có check` | còn tiêu chí MISSING | `run missing --scope X` |
| `cổng ... của phase trước chưa chạy` | phase trước chưa tới cổng | xong phase trước |
| C-SCOPE đỏ vì `__pycache__/...`, `.pytest_cache`... | file rác chưa bỏ qua | thêm vào `.gitignore` ở gốc repo |
| C-SCOPE đỏ vì file harness tôi vừa sửa | commit sửa harness thiếu tiền tố | tiêu đề commit bắt đầu bằng `harness:` |
| C-SCOPE đỏ vì `harness/approvals/...` | agent ghi file duyệt, hoặc commit có dòng AI | người duyệt tự tạo lại và tự commit |
| C-RESULT đỏ | thiếu file hay thiếu mục | 4 mục có chữ: đã làm, kiểm tra, lệch, chưa xong |
| `C-CMD ... thoát 0 nhưng thiếu chữ` | lệnh chạy mà không ra kết quả mong đợi (0 test, sai file) | kiểm đường dẫn test |
| Check mã 2 (lỗi) | thiếu công cụ, server tắt, Unity bị khoá | sửa môi trường. Lỗi môi trường không trừ lượt |
| Chờ duyệt mãi dù đã có file duyệt | `reviewer` sai chữ, `date` sai dạng, note rỗng, chưa commit, sửa sau commit, hoặc commit có dòng AI | xem lý do ngay trên dòng CHỜ |
| `integrate` báo cổng còn chờ duyệt | cổng không tích hợp được khi chưa duyệt | duyệt, `post` lại, rồi `fin.sh` |
| Task escalated | đỏ `max_attempts` lần | viết `DIAGNOSIS.md`, sửa gốc, `reopen --reason` |
| `từ chối lưu: attempts của ... giảm` | ai đó chép state cũ đè lên | lấy lại `state.json` từ git, không lùi số lượt |
| Muốn thử mà không đụng state thật | | `$env:HARNESS_STATE = "$env:TEMP\st.json"`, chép state sang đó rồi chạy |
| `fin.sh` báo `bash: python: not found` (macOS/Linux) | máy chỉ có `python3` | `export PYTHON=python3` |
| Cảnh báo `LF will be replaced by CRLF` | Git trên Windows | vô hại. `harness/.gitattributes` giữ `.sh` ở LF |
| Chữ tiếng Việt lỗi trong PowerShell | code page | `chcp 65001`, hoặc dùng Windows Terminal |

## Kiểm chính harness

```powershell
powershell -File harness/test.ps1
```

Lệnh chạy 105 test trên các repo tạm. Sửa `harness/lib/` thì chạy lại lệnh này trước khi commit `harness:`.

## Thử lại toàn bộ vòng

```powershell
bash D:\Project\harness-kit\examples\demo.sh
```
