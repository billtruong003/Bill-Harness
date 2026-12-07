# Các loại check và cách viết task

Mọi hàm ở trang này nằm trong `harness/lib/dsl.py` và được import ở đầu file task:

```python
from dsl import T, C, cmd, doc, manual, device, clip, env, audit_phase, gate_task, brief
```

## File task

Mỗi file `harness/tasks/*.py` (tên không bắt đầu bằng `_`) định nghĩa:

- `PHASE`: dict mô tả phase.
- `TASKS`: danh sách task.
- `IDEAS` (tuỳ chọn): các ý tưởng sản phẩm mà task phủ.
- `PATCH` (tuỳ chọn): sửa task của file khác.

Harness đọc file theo thứ tự tên, rồi xếp phase theo `order`.

### `PHASE`

| Trường | Nghĩa |
|---|---|
| `key` | mã phase, chữ in hoa và số, ví dụ `AUTH` |
| `order` | thứ tự giữa các phase |
| `name`, `goal`, `gate` | tên, mục tiêu, điều kiện qua cổng. In trong báo cáo |
| `armed` | `True`: task được mở. `False`: phase còn phác |
| `after` | tuỳ chọn, danh sách phase phải xong trước |
| `gate_blocks` | tuỳ chọn, `True`: phase sau chờ cổng của phase này được duyệt hẳn |

### `T(id, name, phase, group, size, ...)`

| Tham số | Nghĩa |
|---|---|
| `id` | `T-<PHASE>-NN` hoặc `T-<PHASE>-NNN`, cổng là `T-<PHASE>-GATE` |
| `name` | tên ngắn |
| `phase`, `group` | phase và nhóm |
| `size` | `"S"`, `"M"` hoặc `"L"` |
| `deps` | task phải xong trước |
| `owns`, `new`, `removes` | file có sẵn được sửa, file tạo mới, file xoá hoặc chuyển đi. Chuyển file là `removes=[cũ]` cộng `new=[mới]` |
| `work`, `avoid` | việc cần làm, điều không được làm |
| `criteria` | danh sách `C(...)` |
| `ideas` | mã ý tưởng trong `IDEAS` |
| `source` | tài liệu nguồn, in trong lời dặn |
| `defer` | lý do hoãn. Task hoãn không mở được và cổng không chờ nó |
| `gate` | `True` cho cổng. Thường dùng `gate_task(...)` thay vì tự viết |

### `C(text, *checks)`

Một tiêu chí và các check chứng minh nó. Không có check thì tiêu chí là MISSING.

### `gate_task(phase, group, text, *extra)`

Tạo cổng `T-<phase>-GATE` với hai tiêu chí: mọi task đã tích hợp của phase vẫn xanh (`audit_phase`), và người duyệt đồng ý mục `gate` với ghi chú `text`. `extra` là tiêu chí thêm.

### `brief(id, name, phase, group, size, ideas, work, *criteria, ...)`

Viết task cho phase còn phác: tiêu chí là chuỗi, chưa cần check. Dùng cùng `"armed": False`.

### `IDEAS` và `PATCH`

```python
IDEAS = {"I-LOGIN": {"name": "Đăng nhập bằng email", "group": "tài khoản"}}

PATCH = {
    "T-AUTH-02": {
        "work": "Thêm: khoá tài khoản 5 phút sau 5 lần sai.",
        "criteria": [C("Khoá sau 5 lần sai", cmd("python -m pytest -v tests/test_lockout.py", expect="PASSED"))],
        "owns": ["bookshelf/limits.py"],
        "defer": None,
    },
}
```

`validate` đòi mọi ý tưởng có ít nhất một task (hoặc ghi `"dropped": "lý do"`). `PATCH` nối thêm `work`, `criteria`, `owns`, và đặt lại `defer` của một task ở file khác, để kế hoạch sau sửa được kế hoạch trước mà không viết lại.

## Check dùng cho mọi dự án

### `cmd(run, name=None, cwd=None, timeout=1800, expect=None)`

Chạy một lệnh. Thoát 0 là đạt.

```python
cmd("python -m pytest -v tests/test_users.py", name="users", expect="test_wrong_password_rejected PASSED")
cmd(["npm", "test", "--", "cart"], name="cart", cwd="web")
```

- `run` là chuỗi thì chạy qua shell (`cmd /c` trên Windows, `sh -c` nơi khác). Là danh sách thì chạy thẳng, không qua shell.
- `cwd` tính từ gốc repo.
- `expect`: chữ phải có trong output (gồm cả stdout và stderr). Dùng để test không tồn tại không thể đạt.
- Đỏ thì vài dòng cuối của output hiện ngay trong kết quả. Log đủ ở `cmd_<name>.log`.
- Hết `timeout` giây thì check lỗi (mã 2), không phải đỏ.

### `doc(path, *contains)`

File phải có và chứa đủ các chuỗi, không phân biệt hoa thường. Dùng cho tài liệu, báo cáo, file cấu hình.

### `manual(key, note)`

Chờ người duyệt. Đạt khi `harness/approvals/<ID>.json` có mục `key` hợp lệ. `note` là việc người duyệt cần làm, hiện trong kết quả, báo cáo cổng và mẫu duyệt.

### `device(key, note)`

Như `manual`, nhưng lời báo ghi rõ cần đo trên thiết bị thật (`device_name` trong config).

### `clip(path, min_seconds, note="")`

Một video chứng minh tính năng chạy. `path` là glob, ví dụ `Captures/T-AUTH-02/*.mp4`. Lấy file mới nhất; file phải mới hơn lúc task bắt đầu và dài ít nhất `min_seconds` giây. Cần `ffprobe` trên PATH, thiếu thì check lỗi.

### `env(stage)`

Môi trường giai đoạn `stage` (`env`, `server`, `device`) phải đạt hết. Dùng cho task mà việc chính là dựng môi trường.

### `audit_phase(phase)`

Mọi task đã tích hợp của phase vẫn xanh. Chỉ dùng trong cổng, và `gate_task` đã thêm sẵn.

## Check harness tự thêm

| Check | Khi nào | Đạt khi |
|---|---|---|
| C-SCOPE | mọi lần `post` | mọi file đổi từ commit gốc nằm trong phạm vi (luật đầy đủ ở [Khái niệm](05-core-concepts.md#commit-gốc-và-phạm-vi-file-c-scope)) |
| C-RESULT | mọi lần `post` | `harness/results/<ID>.md` có các tiêu đề chứa "đã làm", "kiểm tra", "lệch", "chưa xong" |
| theo `generic_checks` | task có file khớp `when` | check đó đạt |

`audit` và `adopt` không chạy C-SCOPE và C-RESULT.

## Check cho Unity, .NET, SpacetimeDB

| Hàm | Kiểm gì |
|---|---|
| `ut(assembly, *names, platform="PlayMode", category=None, server=False)` | test Unity phải có và đạt |
| `et(assembly, *names)` | như `ut` với EditMode |
| `dt(project, *names, server=False, filter=None, timeout=None)` | `dotnet test`, đọc file kết quả |
| `regress()` | bộ test cũ không mất, không hỏng test nào |
| `server_build(module)` | module SpacetimeDB build được |
| `bindings(module, out, namespace)` | code client đã commit khớp code sinh từ module |
| `bots(threshold, **args)` | đo tải bằng bot, so với ngưỡng trong `thresholds.json` |

Cách chúng tìm tên test và các tuỳ chọn chạy nhanh ở [Dự án Unity](10-unity.md). Dự án khác dùng `cmd` cho mọi loại test.
