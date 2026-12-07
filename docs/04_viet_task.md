# 4. Viết task

Task là dữ liệu Python ở `harness/tasks/NN_<tên>.py`. Mỗi file là một phase. Harness nạp mọi file `.py` trong thư mục theo thứ tự tên. File có tên bắt đầu bằng `_` bị bỏ qua, dùng cho phần dùng chung.

## Khung một file

```python
from dsl import T, C, cmd, doc, manual, device, gate_task

PHASE = {
    "key": "AUTH",
    "order": 2,
    "name": "Đăng nhập",
    "goal": "Người dùng đăng nhập bằng email và mật khẩu, bị khoá sau 5 lần sai",
    "gate": "Đăng nhập chạy trên bản thử, người duyệt thử tay đạt",
    "armed": True,
    "after": ["BASE"],        # tuỳ chọn: phase phải xong trước
    "gate_blocks": True,      # tuỳ chọn: phase sau chờ cổng này được DUYỆT (mặc định chỉ cần cổng đã chạy)
}

IDEAS = {                     # tuỳ chọn: ý tưởng gốc, mỗi ý phải có task phủ
    "I-LOGIN": {"name": "Đăng nhập email", "group": "auth"},
}

TASKS = [
    T("T-AUTH-01", "Hàm login", "AUTH", 1, "M",
      new=["src/auth/login.py", "tests/test_login.py"],
      ideas=["I-LOGIN"],
      work="Viết login(email, password) trả token; sai mật khẩu trả None.",
      avoid="Không đổi schema database.",
      source="docs/api.md mục 3",
      criteria=[
          C("Đăng nhập đúng trả token, sai trả None",
            cmd(["python", "-m", "pytest", "-q", "tests/test_login.py"], name="login", expect="passed")),
      ]),

    T("T-AUTH-02", "Khoá sau 5 lần sai", "AUTH", 2, "S", deps=["T-AUTH-01"],
      owns=["src/auth/login.py"], new=["tests/test_lockout.py"],
      work="Đếm lần sai theo email; lần thứ 5 khoá 15 phút.",
      criteria=[
          C("Lần sai thứ 5 bị khoá", cmd("python -m pytest -q tests/test_lockout.py", name="lockout", expect="passed")),
          C("Thông báo khoá dễ hiểu", manual("lock-msg", "Đăng nhập sai 5 lần trên bản thử, đọc thông báo")),
      ]),

    gate_task("AUTH", 3, "Đăng nhập dùng được cho người thật"),
]
```

## `T(...)`: một task

| Tham số | Bắt buộc | Nghĩa |
|---|---|---|
| `id` | có | `T-<PHASE>-NN` (2 chữ số) hoặc `T-<PHASE>-GATE` |
| `name` | có | tên ngắn |
| `phase` | có | `key` của phase |
| `group` | có | số nhóm. Nhóm 1 chạy trước, rồi tới 2... |
| `size` | có | `S`, `M` hoặc `L`. Lớn hơn L thì chia nhỏ |
| `deps` | | task phải xong trước. Phải ở nhóm nhỏ hơn |
| `owns` | | file **có sẵn** mà task sửa (glob được: `src/auth/**`) |
| `new` | | file task tạo |
| `removes` | | file task xoá. Chuyển file = `removes=[cũ]` + `new=[mới]` |
| `ideas` | | mã ý tưởng trong `IDEAS` mà task phủ |
| `work` | có | việc cần làm, viết như dặn một người mới |
| `avoid` | | việc không được làm |
| `criteria` | có | danh sách `C(...)` |
| `source` | | tài liệu phải đọc |
| `defer` | | lý do hoãn (chuỗi). Task hoãn không start được, cổng không chờ nó |

## `C(text, *checks)`: một tiêu chí

`text` là câu người đọc hiểu được. Các check theo sau là cách máy chứng minh câu đó. Tiêu chí không có check là **MISSING**: phase chứa nó không armed được.

Các loại check: [06_loai_check.md](06_loai_check.md).

## Quy tắc mà `validate` kiểm

| Lỗi in ra | Sửa |
|---|---|
| `mã sai dạng` | dùng `T-AUTH-01`, `T-AUTH-104` (2 hoặc 3 chữ số), `T-AUTH-GATE` |
| `mã không khớp phase` | phần giữa của mã phải là `key` của phase |
| `phụ thuộc X phải ở nhóm trước` | tăng `group` của task phụ thuộc |
| hai task cùng nhóm chung file | đổi nhóm, hoặc tách file |
| file `owns` không có | file chưa có thì đưa sang `new`, hoặc để task trước tạo nó |
| `không được sở hữu đường dẫn cấm` | task không được đụng `harness/approvals`, `harness/lib`, `harness/tasks`, `thresholds.json`... |
| `ý tưởng chưa khai trong IDEAS` | thêm vào `IDEAS` |
| ý tưởng không có task | thêm task phủ nó, hoặc xoá ý tưởng |
| phase không có đúng một cổng ở nhóm cuối | thêm `gate_task(...)` với nhóm lớn nhất |
| `cỡ ... (chỉ S, M, L)` | chia nhỏ task |

## Viết check có răng

Check tốt phải **đỏ trước khi làm** và **xanh khi làm đúng**:

- Chỉ ghi `cmd("pytest")` thì vẫn xanh khi không có test nào. Hãy trỏ tới file test cụ thể và thêm `expect="passed"`, hoặc `expect="test_lockout"`.
- Lúc `start`, harness tìm sẵn tên test đã có trong mã nguồn (khoá `test_sources` của config). Gặp thì cảnh báo "không có răng".
- Tiêu chí về cảm nhận (đẹp, dễ hiểu, mượt) thì dùng `manual`. Đừng giả bằng một check máy yếu.

## Phase phác trước, check viết sau

Kế hoạch dài có thể phác phase sau bằng `brief(...)`: tiêu chí chỉ là câu, chưa có check. Đặt `"armed": False`. Khi tới lượt, viết check rồi đổi `armed` thành `True`.

```python
from dsl import brief
TASKS = [
    brief("T-PAY-01", "Thanh toán thẻ", "PAY", 1, "M", ["I-PAY"],
          "Gọi cổng thanh toán, lưu giao dịch.",
          "Thanh toán thành công lưu một dòng giao dịch",
          "Thanh toán lỗi không trừ tiền"),
    ...
]
```

`run missing --scope PAY` liệt kê những tiêu chí còn thiếu check.

## Sửa task đang chạy

- Sửa file dữ liệu và commit với tiêu đề `harness: ...`. Không cần dừng task.
- Thêm task mới vào file: chạy `run sync` để đưa vào `state.json`.
- Xoá task khỏi file: `run sync` đánh dấu nó not-applicable. Xoá quá 8 task, hoặc còn task phụ thuộc task bị xoá, thì phải thêm `--force`.
- Muốn bổ sung một task viết ở file khác mà không sửa file đó: dùng `PATCH` trong bất kỳ file dữ liệu nào. Nhận bốn khoá: `work` (nối thêm vào việc cần làm), `defer` (đặt lý do hoãn, hay `None` để bỏ hoãn), `owns` (thêm file), `criteria` (thêm tiêu chí).

  ```python
  PATCH = {"T-AUTH-02": {"work": "Ghi log mỗi lần khoá.", "defer": None,
                         "criteria": [C("Có log khoá", cmd("pytest -q tests/test_lock_log.py", expect="passed"))]}}
  ```

## Cổng

`gate_task(phase, group, text, *extra)` tạo `T-<PHASE>-GATE` với hai tiêu chí:

1. `audit_phase`: mọi task đã tích hợp của phase vẫn xanh.
2. `manual("gate", text)`: người duyệt nghiệm thu.

Muốn cổng kiểm thêm thì thêm tiêu chí vào `extra`, ví dụ `C("Bản build chạy", cmd("npm run build"))`.
