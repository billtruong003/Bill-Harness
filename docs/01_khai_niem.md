# 1. Khái niệm

Đọc trang này trước. Các trang sau dùng đúng những chữ dưới đây.

## Ba vai

| Vai | Làm gì | Không được làm |
|---|---|---|
| **Người điều phối** (bạn, hoặc một phiên Claude chính) | Viết task và check, chạy `start`, `post`, `fin.sh`, `audit` | Sửa file duyệt, nới ngưỡng cho xanh |
| **Người thi hành** (bạn, đồng đội, hoặc agent) | Làm đúng một task, viết file kết quả, commit | Đụng file ngoài phạm vi, sửa task/check/ngưỡng, tự tích hợp |
| **Người duyệt** (tên ở `reviewer` trong config) | Xem mục cần mắt người, tự viết và tự commit `harness/approvals/<ID>.json` | Nhờ agent viết hay commit hộ file duyệt |

Một người có thể giữ cả ba vai. Harness vẫn giữ luật: file duyệt phải do người commit, không có dòng `Co-Authored-By` của AI.

## Phase

Một chặng việc có mục tiêu riêng, ví dụ "đăng nhập", "thanh toán", "bản chạy thử". Mỗi phase nằm trong một file `harness/tasks/NN_<tên>.py` và có:

- `key`: mã ngắn, chữ in hoa (`AUTH`, `N1`).
- `order`: thứ tự giữa các phase.
- `armed`: `True` khi mọi tiêu chí đã có check. Phase chưa armed thì chưa start được task nào.
- `after`: các phase phải xong trước (tuỳ chọn).
- **Cổng** (gate): task cuối của phase. Nó chạy lại toàn bộ check của phase, rồi chờ người duyệt nghiệm thu.

## Task

Một việc nhỏ (cỡ S, M hoặc L), làm trong một lần. Mã dạng `T-<PHASE>-NN`, ví dụ `T-AUTH-03`. Mỗi task khai:

- **File:** `owns` (file có sẵn mà task sửa), `new` (file task tạo), `removes` (file task xoá hay chuyển đi). Gộp ba danh sách này lại là **phạm vi** của task.
- **Phụ thuộc** (`deps`): task phải xong trước.
- **Nhóm** (`group`): số thứ tự. Task cùng nhóm không chung file nên chạy song song được. Task phụ thuộc phải ở nhóm sau.
- **Tiêu chí chấp nhận** (`criteria`): mỗi tiêu chí có một hay nhiều **check**.

## Check

Cách máy kiểm một tiêu chí. Mỗi check trả một trong bốn mã:

| Mã | Nghĩa | Lỗi của ai |
|---|---|---|
| 0 | Đạt | |
| 1 | Đỏ | của task: làm chưa đúng |
| 2 | Lỗi | của môi trường: thiếu công cụ, server tắt. Không trừ lượt của task |
| 3 | Chờ người | cần người duyệt |

Ngoài check của tiêu chí, task nào cũng có thêm các **check chung**:

- **C-SCOPE**: mọi file đổi từ lúc start đều nằm trong phạm vi.
- **C-RESULT**: có `harness/results/<ID>.md` với bốn mục: Đã làm, Kiểm tra, Lệch, Chưa xong.
- Check trong `generic_checks` của config, nếu task đụng file khớp. Ví dụ task nào đụng `src/**` thì luôn chạy lint.

## Trạng thái của task

```
todo ──start──> running ──post──> green ─────────┐
                  │  ▲              (xanh)        ├──integrate──> integrated
                  │  └─post đỏ── red              │
                  │                pending-human ─┘  (chờ duyệt; task thường vẫn tích hợp được,
                  │                                   mục chờ thành "nợ duyệt")
                  └─ đỏ lần thứ max_attempts ──> escalated ──reopen──> running (thêm 1 lượt)

todo ──mark not-applicable──> not-applicable   (bỏ, có lý do)
todo ──adopt──> integrated                      (việc làm trước khi có harness, check vẫn phải qua)
```

- Mỗi lúc chỉ có một task **mở** (running, red, green, pending-human).
- Số lượt không bao giờ giảm. `state.json` từ chối ghi nếu số lượt ít đi.
- Cổng phase chỉ tích hợp khi đã được duyệt hẳn. Chờ duyệt thì không tích hợp được.

## Trạng thái lưu ở đâu

| File | Ai ghi | Nội dung |
|---|---|---|
| `harness/state.json` | harness | trạng thái từng task, commit gốc, số lượt, lần post cuối |
| `harness/logs/<ID>/<n>/` | harness | `verdict.json`, log từng check, mẫu duyệt (không vào git) |
| `harness/STATUS.md`, `TASKS.md` | `run.ps1 report` | bức tranh toàn cảnh, danh sách task (sinh tự động, đừng sửa tay) |
| `harness/gates/<PHASE>/REPORT.md` | `run.ps1 gate` | báo cáo cổng cho người duyệt |
| `harness/results/<ID>.md` | người thi hành | báo cáo việc đã làm |
| `harness/approvals/<ID>.json` | người duyệt | mục đã đồng ý |

## Bài học thành luật

Mỗi lần gặp lỗi đáng nhớ, thêm một dòng vào `lessons.md` bằng `python harness/lib/rules.py add ...`. Lesson nào có cột Check ghi tên check hay file thi hành nó thì được đưa vào `rules.gen.md`, và lời dặn của mọi task sau đều chép phần đó. Xem [09_dung_voi_claude.md](09_dung_voi_claude.md#bài-học).
