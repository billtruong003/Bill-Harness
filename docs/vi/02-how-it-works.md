# Cách hoạt động

Trang này giải thích bức tranh chung. Cả bộ tài liệu dùng một ví dụ: **Bookshelf**, một dịch vụ Python nhỏ để lưu sách. Nhóm Bookshelf muốn thêm chức năng đăng nhập. Lan là người duyệt, còn phần code giao cho Claude Code.

## Ba vai

| Vai | Làm gì | Ở Bookshelf |
|---|---|---|
| Người điều phối | Lên kế hoạch, viết task và check, chạy lệnh của harness | Lan, hoặc một phiên Claude Code được giao vai này |
| Người thi hành | Làm việc của một task, trong phạm vi file của task đó | Claude Code |
| Người duyệt | Xem phần máy không kiểm được, nghiệm thu cả phase | Lan (tên ghi ở `reviewer` trong config) |

Một người có thể giữ cả ba vai. Chia vai để rõ ai được sửa gì: người thi hành chỉ sửa file của task mình, người điều phối sửa task và check, chỉ người duyệt ghi file duyệt.

## Các thành phần

```
 harness/tasks/*.py             harness/config.json
 phase, task, tiêu chí, check   tên dự án, người duyệt, tuỳ chọn
            │                          │
            └────────────┬─────────────┘
                         ▼
              harness/run.ps1  (hoặc run.sh)
              next · start · post · integrate · audit ...
                 │                │                 │
                 ▼                ▼                 ▼
        harness/state.json   harness/logs/     harness/STATUS.md
        trạng thái từng      kết quả từng      TASKS.md, REPORT.md
        task                 lần chấm          (báo cáo sinh ra)
                         ▲
                         │ đọc
        harness/approvals/<ID>.json   người duyệt viết và tự commit
```

- **Dữ liệu task** (`harness/tasks/*.py`): mỗi file là một phase. Viết bằng Python để dùng được vài hàm gọn như `T(...)`, `C(...)`, `cmd(...)`, nhưng nội dung chỉ là dữ liệu: harness đọc file chứ không chạy logic gì của bạn.
- **Check**: cách chứng minh một tiêu chí. Hay dùng nhất là `cmd(...)`: chạy một lệnh, thoát 0 là đạt. Ngoài ra có check tài liệu, check chờ người, check video... (xem [Các loại check](08-reference-checks.md)).
- **`state.json`**: trạng thái từng task, số lần đỏ, commit lúc bắt đầu. File này commit cùng repo.
- **`logs/`**: mỗi lần chấm có một thư mục riêng chứa kết quả và output của từng lệnh. Thư mục này không vào git.
- **Báo cáo**: `STATUS.md` (tổng quan), `TASKS.md` (mọi task), `gates/<PHASE>/REPORT.md` (báo cáo nghiệm thu phase). Đều sinh ra từ dữ liệu, đừng sửa tay.

## Một task đi qua những bước nào

```
todo ──start──▶ running ──post──┬──▶ green ─────────────integrate──▶ integrated
                   ▲            │
                   │            ├──▶ pending-human ──integrate──▶ integrated, còn "nợ duyệt"
                   │            │     (chờ người duyệt)            (cổng phase thì phải duyệt xong mới được)
                   │            │
                   │            └──▶ red ──sửa, post lại──▶ ...
                   │                  │
                   │                  └──đỏ lần thứ 3──▶ escalated (kẹt)
                   └───────────────reopen (người quyết)──────┘
```

1. `start` mở task. Harness kiểm task có được mở chưa (phụ thuộc đã xong, cây git sạch...), rồi ghi lại commit hiện tại làm **commit gốc**.
2. Người thi hành làm việc, viết file kết quả `harness/results/<ID>.md`, commit.
3. `post` chấm task: chạy mọi check, so file đã đổi với phạm vi của task, rồi ghi trạng thái mới.
4. `integrate` (hoặc gọi gọn qua `run finish`) xác minh `tree_sha` không đổi sau lần `post` xanh rồi đánh dấu task đã xong ở commit hiện tại.

## Khi `post` chạy, chuyện gì xảy ra

1. Nếu `post --dry` trước đó đã xanh và `tree_sha` cây file không đổi, `post` thật tái sử dụng luôn kết quả cache đó.
2. **Fail-fast (task thường)**: chạy **C-SCOPE** và **C-RESULT** trước (0.2s) — nếu đỏ thì dừng ngay, không tốn thời gian chạy test nặng. (Riêng cổng `GATE` luôn chạy đầy đủ.)
3. Chạy check của từng tiêu chí (theo tầng `fast` / `group` / `full`) và các check chung của config/adapter.
4. Kiểm tra cảnh báo **Test Budget** (nếu số dòng test mới vượt ngưỡng cỡ task).
5. Gộp kết quả: có check đỏ hoặc lỗi thì task **red**; không đỏ mà còn mục chờ người thì **pending-human**; còn lại là **green**.
6. Ghi log vào `harness/logs/<ID>/<n>/`, lưu `tree_sha` và cập nhật `state.json`.

Mỗi check trả một trong bốn mã. Mã cho biết lỗi thuộc về ai:

| Mã | Nghĩa | Ai xử lý |
|---|---|---|
| 0 | Đạt | |
| 1 | Đỏ: việc của task chưa đúng | người thi hành |
| 2 | Lỗi: check không chạy được (thiếu công cụ, server tắt) | người điều phối sửa môi trường. Lần post này không bị tính là một lượt đỏ |
| 3 | Chờ người | người duyệt |

`post --dry` chạy y hệt nhưng không ghi trạng thái và không tính lượt. Người thi hành dùng nó để tự kiểm trước khi nộp.

## Thứ tự làm việc

Task được xếp theo ba tầng:

- **Phase**: một chặng có mục tiêu, ví dụ "AUTH: người dùng đăng nhập được". Mỗi phase kết thúc bằng một task cổng, nơi người duyệt nghiệm thu.
- **Nhóm**: số thứ tự trong phase. Task cùng nhóm không được đụng chung file, nên làm song song được. Nhóm sau chờ những task nó phụ thuộc ở nhóm trước.
- **Phụ thuộc**: task khai rõ nó cần task nào xong trước.

Ở Bookshelf, phase AUTH có bốn task:

```
nhóm 1   T-AUTH-01  lưu người dùng, băm mật khẩu
nhóm 2   T-AUTH-02  API đăng nhập          (cần T-AUTH-01)
         T-AUTH-03  tài liệu đăng nhập     (cần T-AUTH-01, không đụng file của T-AUTH-02)
nhóm 3   T-AUTH-GATE  cổng: Lan thử và nghiệm thu
```

`run next` chỉ gợi ý task đã đủ điều kiện, và `run start` từ chối task chưa đủ điều kiện kèm lý do.

Tiếp theo: [Bắt đầu nhanh](03-getting-started.md).
