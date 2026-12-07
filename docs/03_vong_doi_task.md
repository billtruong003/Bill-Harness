# 3. Vòng đời một task

Đây là việc lặp lại mỗi ngày. Viết tắt: `run` = `powershell -File harness/run.ps1` (Windows) hoặc `sh harness/run.sh` (macOS/Linux).

## Tóm tắt

```
run next                         1. task nào mở được
run start T-X-01                 2. mở task, ghi commit gốc
run prompt T-X-01                3. lời dặn cho người làm
   ... làm việc, viết harness/results/T-X-01.md, commit ...
run post T-X-01 --dry            4. tự kiểm, không tính lượt
run post T-X-01                  5. chấm thật, tính lượt
bash harness/tools/fin.sh T-X-01 "mô tả"   6. commit, tích hợp, commit trạng thái
```

## 1. Chọn task

```powershell
run next --phase AUTH
```

Lệnh in task mở được: đã tới lượt, phụ thuộc đã xong, phase đã armed, không đụng file của task đang mở. Thêm `--dry` để xem tới 10 task.

Task không hiện ra thì xem lý do bằng `run status --phase AUTH`, hoặc thử `run start <ID>`. Lệnh start in rõ đang chờ gì.

## 2. Mở task

```powershell
run start T-AUTH-01
```

- Cây git phải sạch. Riêng `harness/state.json` sửa dở thì vẫn được.
- Harness ghi commit hiện tại làm **gốc**. Mọi thay đổi từ gốc tới lúc post là của task này.
- Nếu check của task có thể xanh ngay từ đầu, harness in "cảnh báo, check có thể xanh ngay từ đầu (không có răng)". Gặp cảnh báo này thì xem lại check: check tốt phải đỏ trước khi làm.

## 3. Lấy lời dặn

```powershell
run prompt T-AUTH-01 > task.md
```

Lời dặn gồm: việc cần làm, phạm vi file, các check phải xanh, luật sinh từ bài học, chỗ phải dừng. Đưa nguyên văn cho người hoặc agent làm task.

## 4. Làm việc

Người thi hành:

1. Đọc `harness/PLAN.md`, `harness/CONTRACTS.md` và tài liệu ở dòng "Nguồn" của task.
2. Chỉ sửa và tạo file trong phạm vi.
3. Viết `harness/results/<ID>.md`:

   ```markdown
   ## Đã làm
   - Thêm src/auth/login.py, hàm login(user, password).
   ## Kiểm tra
   - `python -m pytest -q tests/test_login.py`: 4 passed.
   ## Lệch
   - Task ghi trả 401, tài liệu API ghi 403; làm theo task.
   ## Chưa xong
   - Chưa giới hạn số lần thử sai (task sau).
   ```

   Tên mục chỉ cần **chứa** các chữ "đã làm", "kiểm tra", "lệch", "chưa xong" (không phân biệt hoa thường).
4. Commit với tiêu đề `T-AUTH-01: <mô tả>`. Không push.

## 5. Tự kiểm

```powershell
run post T-AUTH-01 --dry
```

Lệnh chạy đủ mọi check nhưng không ghi trạng thái và không tính lượt. Ví dụ output:

```
T-AUTH-01: RED
  ĐẠT  #1     C-CMD[test_login]          thoát 0, có 'passed'
  ĐỎ   chung  C-SCOPE                    1 file ngoài phạm vi của task
           - src/config.py
  ĐẠT  chung  C-RESULT                   harness/results/T-AUTH-01.md đủ mục
log: harness\logs\T-AUTH-01\dry-20261128T162051
```

- `#1`, `#2`: số thứ tự tiêu chí. `chung`: check chung.
- Log đầy đủ của từng check nằm ở thư mục `log:`.

## 6. Chấm thật

```powershell
run post T-AUTH-01
```

| Mã thoát | Trạng thái | Làm gì tiếp |
|---|---|---|
| 0 | green | tích hợp (bước 7) |
| 3 | pending-human | task thường: vẫn tích hợp được, mục chờ thành "nợ duyệt". Cổng: chờ duyệt rồi post lại |
| 1 | red | sửa rồi post lại. Mỗi lần đỏ tốn một lượt |
| 2 | lỗi môi trường | sửa môi trường (thiếu công cụ, server tắt) rồi post lại |

Mỗi lần post có thư mục log riêng (`logs/<ID>/1`, `2`...). Log của lần đỏ không bao giờ bị ghi đè.

## 7. Tích hợp

```powershell
bash harness/tools/fin.sh T-AUTH-01 "đăng nhập"
```

Script làm ba việc:

1. Commit những gì còn lại với tiêu đề `T-AUTH-01: đăng nhập`.
2. `integrate`: đổi trạng thái thành integrated, ghi commit.
3. Commit trạng thái với tiêu đề `harness: state after T-AUTH-01`.

Dòng đồng tác giả trong commit lấy từ biến `HARNESS_COAUTHOR`. Không đặt biến thì dùng dòng của Claude. Người tự làm task thì đặt:

```powershell
$env:HARNESS_COAUTHOR = ""
```

Không dùng `fin.sh` cũng được: tự commit, chạy `run integrate T-AUTH-01`, rồi commit `harness/state.json` với tiêu đề `harness: ...`.

## Khi đỏ

1. Đọc dòng ĐỎ và log của check đó.
2. Check đúng mà việc sai: sửa việc, post lại.
3. Check sai (sai tên test, sai đường dẫn): **người thi hành dừng và báo**. Người điều phối sửa `harness/tasks/*.py`, commit `harness: sửa check T-AUTH-01`, rồi post lại. Commit `harness:` không tính vào phạm vi của task.
4. Cần đụng file ngoài phạm vi: người điều phối thêm file vào `owns` hay `new` (commit `harness:`). Không lách.

## Khi kẹt (escalated)

Đỏ lần thứ `max_attempts` (mặc định 3) thì task chuyển sang **escalated**, và harness tạo `harness/logs/<ID>/DIAGNOSIS.md`:

1. Ghi nguyên nhân gốc vào file đó: thử gì, đỏ ở đâu, vì sao.
2. Báo người duyệt. Task kẹt không chặn task khác (nó nhả chỗ), nhưng task phụ thuộc nó phải chờ.
3. Muốn thêm một lượt:

   ```powershell
   run reopen T-AUTH-01 --reason "check đo sai đơn vị, đã sửa ở harness: commit abc123"
   ```

   Task kẹt lâu rồi mới mở lại thì commit gốc của nó đã cũ, và C-SCOPE tính cả commit của task khác làm từ đó. Thêm `--base HEAD` để dời gốc về hiện tại (việc cũ của task đã commit rồi):

   ```powershell
   run reopen T-AUTH-01 --reason "mở lại sau khi sửa server" --base HEAD
   ```

Test nào đỏ vì một task đang kẹt thì được ghi tên là "đỏ đã biết" ở các task khác, không tính là lỗi của chúng.

## Bỏ task, nhận việc cũ

- Task không cần nữa: `run mark T-AUTH-04 not-applicable --reason "đổi sang OAuth"`.
- Việc đã làm trước khi có harness: `run adopt T-AUTH-01 --commit <sha> --reason "làm tay tuần trước"`. Check của task vẫn phải qua. Lệnh bỏ qua C-SCOPE và C-RESULT. Có thể adopt nhiều task một lần, cách nhau bằng dấu phẩy.

## Sau mỗi nhóm: audit

```powershell
run audit --phase AUTH
```

Lệnh chạy lại check của mọi task đã tích hợp. Task nào đỏ lại thì in `HỒI QUY ...` và thoát 1. Audit cũng cập nhật nợ duyệt: mục đã được duyệt thì xoá khỏi nợ.

## Xem tình hình

```powershell
run status                 # mỗi phase một dòng
run status --phase AUTH    # từng task
run report                 # ghi STATUS.md và TASKS.md
```
