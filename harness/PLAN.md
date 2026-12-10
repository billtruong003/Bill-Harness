# <Tên project>: kế hoạch và cách chạy

Tài liệu này phải đủ để một người (hay một agent) đọc lại sau khi mất ngữ cảnh mà không cần lịch sử chat.
Tình trạng hiện tại không ghi ở đây: xem `harness/STATUS.md` (sinh tự động) hoặc chạy `run.ps1 status`.

## 1. Bối cảnh

- **Sản phẩm:** <một đoạn: làm gì, cho ai>.
- **Công nghệ:** <ngôn ngữ, framework, cách chạy test>.
- **Người duyệt:** <tên, đúng chữ ở `reviewer` trong config.json>. Họ tự viết và commit file trong `harness/approvals/`.
- **Repo:** <đường dẫn>, branch `<main>`.

## 2. Quyết định đã chốt

- <quyết định 1, ai chốt, ngày>
- <quyết định 2>

## 3. Thứ tự phase

| Phase | Mục tiêu | File dữ liệu |
|---|---|---|
| EX | Ví dụ | `tasks/10_example.py` |

## 4. Quy tắc bắt buộc

- Mỗi lần chỉ một task mở (start → post → integrate).
- Không agent nào sửa `harness/approvals/`, `harness/thresholds.json`, `harness/lib/`, `harness/tasks/`.
- Không nới tiêu chí hay ngưỡng để cho xanh: số nào vượt thì sửa, hoặc ghi rõ và hỏi người duyệt.
- Commit bảo trì harness có tiêu đề bắt đầu bằng `harness:`.
- <luật riêng của project>

## 5. Sự thật đã kiểm chứng

Những điều đã đo hay thử thật, kèm nguồn. Agent tin mục này hơn trí nhớ của nó.

- <ví dụ: "test end-to-end cần server chạy ở cổng 3000 (đã thử 28/11)">

## 6. Cách chạy một task hoặc chạy xuyên đêm

Xem `docs/vi/07-reference-commands.md` (bản tiếng Anh: `docs/en/07-reference-commands.md`), tóm tắt:

```
run preflight --phase EX                # kiểm plan + môi trường trước khi chạy
run autopilot --phase EX --budget 50    # chạy tự động xuyên đêm + Reviewer + MORNING_BRIEF.md

# Hoặc chạy từng task thủ công:
run next --phase EX                     # task nào mở được
run start T-EX-01                       # mở task, ghi commit gốc
run prompt T-EX-01                      # lời dặn kèm Hybrid Memory gọn
run post T-EX-01 --dry                  # tự kiểm fail-fast, cache theo tree_sha
run post T-EX-01                        # chấm thật (tái dùng cache nếu cây file không đổi)
run finish T-EX-01 "mô tả"              # commit, integrate (kiểm tree_sha), commit trạng thái
run approve T-EX-02                     # người duyệt xác nhận tương tác, commit sạch
```
