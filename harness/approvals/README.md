# Thư mục duyệt

Chỉ người duyệt (tên ở `reviewer` trong `harness/config.json`) tạo, sửa và commit file ở đây. Agent không bao giờ ghi vào thư mục này.

Một file cho mỗi task: `<ID>.json`, ví dụ `T-EX-02.json`:

```json
{
  "reviewer": "Owner",
  "date": "2026-11-28",
  "items": {
    "doc-read": { "note": "đọc thấy dễ hiểu, ví dụ chạy được" }
  }
}
```

- `items` chỉ ghi mục bạn đồng ý; mục nào chưa ổn thì bỏ ra.
- Mẫu có sẵn ở `harness/logs/<ID>/<lần post>/approval-request.json` sau mỗi lần post chờ người.
- Tự `git add` và `git commit`. Commit có dòng `Co-Authored-By` của AI thì không tính.
- Sau đó chạy lại `run.ps1 post <ID>`.
