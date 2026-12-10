# Sự cố thường gặp

Tìm dòng thông báo bạn gặp ở cột đầu.

## Khi mở task

| Gặp | Vì sao | Làm gì |
|---|---|---|
| `cây git chưa sạch (...)` | còn file chưa commit | commit việc trước, hoặc thêm file rác vào `.gitignore` |
| `không mở được ...: chờ T-AUTH-01` | task phụ thuộc chưa xong | làm task đó trước |
| `phase AUTH chưa viết xong check (armed=False)` | phase còn phác | viết đủ check, đặt `"armed": True`, commit `harness:` |
| `phase AUTH còn N tiêu chí chưa có check` | còn tiêu chí MISSING | `run missing --scope AUTH` để xem là tiêu chí nào |
| `cổng T-AUTH-GATE của phase trước chưa chạy` | phase này có `after` và phase trước chưa tới cổng | xong phase trước |
| `T-AUTH-02 đang chạy và đụng file ...` | một task đang mở đụng cùng file | xong task kia trước |
| `Dữ liệu task có lỗi, sửa trước khi chạy` | `harness/tasks/*.py` có lỗi | đọc từng dòng lỗi, sửa, `run validate` |
| `FileNotFoundError ... rules.gen.md` khi `run prompt` | chưa chạy `report` lần nào | `run report` |

## Khi chấm

| Gặp | Vì sao | Làm gì |
|---|---|---|
| C-SCOPE đỏ vì `__pycache__/...`, `.pytest_cache/...` | file rác chưa vào `.gitignore` | thêm vào `.gitignore` ở gốc repo |
| C-SCOPE đỏ vì file harness bạn vừa sửa | commit sửa harness thiếu tiền tố | tiêu đề commit bắt đầu bằng `harness:` |
| C-SCOPE đỏ vì `harness/approvals/...` | agent ghi file duyệt, hoặc commit file duyệt có dòng đồng tác giả AI | người duyệt tạo lại và tự commit |
| C-RESULT đỏ | thiếu file hoặc thiếu mục | bốn tiêu đề chứa "Đã làm", "Kiểm tra", "Lệch", "Chưa xong" |
| `thoát 0 nhưng thiếu chữ '...' trong output` | lệnh chạy được nhưng không chạy test mong đợi (sai tên, sai file) | kiểm tên test và đường dẫn |
| Dòng `LỖI` (mã 2) | thiếu công cụ, hết giờ, server tắt | sửa môi trường. Lần post này không bị tính lượt |
| Chờ duyệt mãi dù đã có file duyệt | sai tên `reviewer`, `date` sai dạng, `note` rỗng, chưa commit, sửa sau commit, hoặc commit có dòng AI | đọc lý do in trong ngoặc trên dòng CHỜ |
| `... đang ở trạng thái integrated; chỉ post task đang mở` | task đã xong | dùng `run audit` để chạy lại check của task đã xong |

## Khi tích hợp và về sau

| Gặp | Vì sao | Làm gì |
|---|---|---|
| `T-AUTH-GATE là cổng và còn chờ duyệt` | cổng phải được duyệt trước | `run approve T-AUTH-GATE`, `run post`, rồi `run finish` |
| `còn N file chưa commit` khi integrate | cây chưa sạch | commit, hoặc dùng `run finish` (nó tự commit) |
| `từ chối tích hợp ...: nội dung file đã thay đổi sau lần post xanh` | sửa thêm file sau khi `post` đã chấm | chạy `run post` lại rồi mới `integrate` / `finish` |
| Task escalated | đỏ đủ `max_attempts` lần | viết `DIAGNOSIS.md`, sửa gốc rễ, `run reopen --reason "..."` |
| `từ chối lưu: attempts của ... giảm` | ai đó chép một `state.json` cũ đè lên | lấy lại `state.json` từ git. Muốn thêm lượt thì dùng `reopen` |
| `HỒI QUY T-AUTH-01: ...` khi audit | việc sau làm hỏng việc trước | sửa trong một task mới, hoặc trong cổng (thêm file qua `PATCH`) |

## Môi trường

| Gặp | Vì sao | Làm gì |
|---|---|---|
| `run.sh` báo `python: not found` (macOS, Linux) | máy chỉ có `python3` | `export PYTHON=python3` |
| Cảnh báo `LF will be replaced by CRLF` | Git trên Windows | vô hại. `harness/.gitattributes` giữ `.sh` và `.py` ở LF |
| Chữ tiếng Việt lỗi trong PowerShell | bảng mã của cửa sổ lệnh | `chcp 65001`, hoặc dùng Windows Terminal |
| Muốn thử lệnh mà không đụng state thật | | chép `state.json` sang chỗ khác, đặt `HARNESS_STATE` trỏ tới bản chép |

## Kiểm lại chính harness

```
python -m unittest discover -s harness/tests -t harness -v
python examples/demo_autopilot.py
```

Lệnh đầu chạy bộ test của harness trên các repo tạm. Lệnh sau chạy trọn một phase mẫu. Cả hai đạt mà dự án của bạn vẫn lỗi thì vấn đề nằm ở dữ liệu task, config hoặc môi trường.
