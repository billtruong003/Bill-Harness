# 6. Các loại check

Mọi hàm dưới đây import từ `dsl` trong file task: `from dsl import cmd, doc, manual, ...`.

## Dùng cho mọi project

### `cmd(run, name=None, cwd=None, timeout=1800, expect=None)`: chạy một lệnh

Lệnh thoát 0 là đạt.

```python
cmd("npm test -- cart.test.ts", name="cart", expect="cart.test.ts")
cmd(["python", "-m", "pytest", "-q", "tests/test_login.py"], name="login", expect="passed")
cmd("go test ./internal/auth/...", name="auth")
cmd("dotnet test Server.Tests --filter Login", name="dotnet-login", expect="Passed!")
cmd("python tools/measure_bundle.py --max-kb 300", name="bundle-size")
```

- `run` là chuỗi thì chạy qua shell (`cmd /c` trên Windows, `sh -c` trên macOS/Linux). Là danh sách thì chạy thẳng, không qua shell. Dùng danh sách khi có dấu cách hay ký tự đặc biệt.
- `cwd`: thư mục chạy, tính từ gốc repo.
- `expect`: chữ bắt buộc có trong output. Nên luôn đặt, vì thiếu nó thì một bộ test rỗng hay sai tên file vẫn xanh.
- Kết quả ghi lại 15 dòng output cuối. Log đầy đủ ở `logs/<ID>/<n>/cmd_<tên>.log`.
- Muốn đo số (thời gian, kích thước, FPS): viết script tự thoát 1 khi vượt ngưỡng, đọc ngưỡng từ `harness/thresholds.json`. Task không sửa được file ngưỡng, nên không tự nới được.

### `doc(path, *contains)`: tài liệu

```python
doc("docs/api.md", "## Đăng nhập", "## Mã lỗi")
```

File phải có và chứa đủ từng chuỗi (không phân biệt hoa thường).

### `manual(key, note)`: cần người

```python
manual("ux-login", "Mở trang đăng nhập trên điện thoại, nhập sai 5 lần, đọc thông báo")
```

Chờ (mã 3) tới khi `harness/approvals/<ID>.json` có mục `key`. `note` là việc người duyệt phải làm, nên viết cụ thể từng bước. Xem [07_duyet_va_cong.md](07_duyet_va_cong.md).

### `device(key, note)`: cần thiết bị thật

Giống `manual`, nhưng báo là cần đo trên thiết bị (tên lấy từ `device_name` của config).

### `clip(path, min_seconds, note="")`: video bằng chứng

```python
clip("Captures/Tasks/T-UI-04/*.mp4", 20, "menu mở, chọn, đóng")
```

Lấy file mới nhất khớp glob. File phải dài ít nhất `min_seconds` (cần `ffprobe`) và quay sau lúc task start.

### `audit_phase(phase)`, `env(stage)`

- `audit_phase("AUTH")`: mọi task đã tích hợp của phase vẫn xanh. `gate_task` tự thêm check này.
- `env("server")`: mục `bootstrap.server` trong config đều đạt. Dùng cho task có việc là dựng môi trường.

## Check chung (tự thêm)

| Check | Khi nào | Đạt khi |
|---|---|---|
| C-SCOPE | mọi task | mọi file đổi từ commit gốc nằm trong phạm vi |
| C-RESULT | mọi task | `harness/results/<ID>.md` có bốn mục |
| theo `generic_checks` | task đụng file khớp `when` | check đó đạt |

### C-SCOPE tính file thế nào

- Lấy file của mọi commit từ gốc tới HEAD, cộng file đang sửa và file mới chưa bỏ qua (untracked).
- Bỏ qua commit có tiêu đề bắt đầu bằng `harness:`.
- Bỏ qua file của commit mang mã một task khác đã xong (`T-AUTH-01: ...`), nếu file đó nằm trong phạm vi của task kia.
- File duyệt do người commit hợp lệ không tính.
- Project Unity: file `.meta` cạnh file trong phạm vi được tính là trong phạm vi.
- Luôn được: file kết quả của chính task, `harness/state.json`, `STATUS.md`, `rules.gen.md`, `lessons.md`, `always_allowed`.
- Bỏ qua file khớp `scope_ignore` (file công cụ tự ghi lại). Kết quả ghi rõ "N file tự ghi lại, bỏ qua" và liệt kê chúng.
- Không bao giờ được: `harness/approvals/**`, `harness/thresholds.json`, `harness/baseline/**`, `harness/lib/**`, `harness/tasks/**`, `harness/TASKS.md`.

## Adapter Unity, .NET, SpacetimeDB

Các check `ut`, `et`, `dt`, `server_build`, `bindings`, `bots`, `regress` cần cấu hình Unity hay SpacetimeDB. Xem [10_unity.md](10_unity.md). Project khác dùng `cmd` thay cho tất cả.

Cách đọc tên test trong `ut`, `et`, `dt`:

- Tên khớp phần cuối của tên đầy đủ: `"HudTests.ShowsHealth"` khớp `Game.Tests.HudTests.ShowsHealth`.
- Tên lớp (`"HudTests"`) nghĩa là mọi test trong lớp đó. Một test trong lớp đỏ là trượt.
- Tên khai mà không có trong kết quả, hoặc đỏ: trượt.
- Test khác cùng lần chạy mà đỏ: mặc định chỉ cảnh báo, ghi vào `harness/logs/other_red.md` (giờ, mã task, tên test, lời báo). Đặt `"other_red": "fail"` thì trượt như cũ.

## Thêm loại check mới

1. Viết hàm `check_<tên>(ctx, task, chk)` trong `harness/lib/checks.py`. Hàm trả `result(cid, PASS|FAIL|PENDING, "tóm tắt", [chi tiết])`. Lỗi môi trường thì `raise CheckError("...")`.
2. Thêm vào bảng `KINDS`.
3. Thêm hàm dựng trong `dsl.py`, và nhãn trong `CHECK_LABEL` của `report.py`.
4. Viết test trong `harness/tests/`, chạy `test.ps1`, commit `harness: check <tên>`.

Thường thì `cmd` cộng một script nhỏ là đủ, không cần thêm loại.
