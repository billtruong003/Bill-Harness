# 7. Duyệt và cổng phase

Trang này dành cho **người duyệt**. Chỉ người duyệt được ghi vào `harness/approvals/`. Agent không được viết hay commit hộ.

## Khi nào cần duyệt

Bạn cần duyệt khi `run post` hay `run status` báo **chờ người** (pending-human):

```
T-AUTH-02: PENDING-HUMAN
  ĐẠT  #1     C-CMD[lockout]          thoát 0, có 'passed'
  CHỜ  #2     C-MANUAL[lock-msg]      chờ Lan duyệt (chưa có file duyệt)
           - Đăng nhập sai 5 lần trên bản thử, đọc thông báo
```

`STATUS.md` (mục "Đang chờ bạn") và `gates/<PHASE>/REPORT.md` (mục "Cần bạn xem") liệt kê mọi mục đang chờ.

## Cách duyệt, từng bước

1. **Làm đúng việc trong ghi chú.** Ví dụ trên là: đăng nhập sai 5 lần, đọc thông báo.
2. **Lấy mẫu.** Mỗi lần post chờ người, harness ghi mẫu ở `harness/logs/<ID>/<n>/approval-request.json`:

   ```json
   {
    "_huong_dan": "Điền reviewer là Lan, date, và note cho từng mục đồng ý; ...",
    "reviewer": "",
    "date": "",
    "items": {"lock-msg": {"_can_kiem": "Đăng nhập sai 5 lần trên bản thử, đọc thông báo", "note": ""}}
   }
   ```

3. **Tạo `harness/approvals/T-AUTH-02.json`:**

   ```json
   {
     "reviewer": "Lan",
     "date": "2026-11-28",
     "items": {
       "lock-msg": {"note": "thông báo rõ, có giờ mở khoá"}
     }
   }
   ```

   - `reviewer` phải đúng chữ ở config.
   - `date` dạng `YYYY-MM-DD`.
   - `note` không được rỗng. Ghi vì sao đạt.
   - Mục chưa ổn thì **bỏ ra** khỏi `items`, rồi báo người làm cần sửa gì.

4. **Tự commit:**

   ```powershell
   git add harness/approvals/T-AUTH-02.json
   git commit -m "duyệt T-AUTH-02"
   ```

   Không nhờ agent commit. Commit có dòng `Co-Authored-By` chứa `ai_trailer` (mặc định `noreply@anthropic.com`) thì file duyệt **không tính**. File sửa sau commit mà chưa commit lại cũng không tính.

5. **Cho harness đọc lại:**
   - Task còn mở (cổng, hay task chưa tích hợp): `run post <ID>`.
   - Task đã tích hợp với nợ duyệt: `run audit --phase <PHASE>`. Nợ được xoá khi audit thấy mục đã duyệt.

## Nợ duyệt

Task thường chờ người **vẫn tích hợp được**. Việc chạy tiếp không bị chặn. Mục chờ thành "nợ duyệt", hiện ở `run status` và STATUS.md, cho tới khi bạn duyệt rồi audit.

## Cổng phase

Cổng (`T-<PHASE>-GATE`) là lần nghiệm thu cả phase.

1. Người điều phối: khi mọi task của phase đã xong, chạy `run start T-AUTH-GATE`, rồi `run gate AUTH` để ghi `harness/gates/AUTH/REPORT.md`. Viết `harness/results/T-AUTH-GATE.md`, commit, rồi `run post T-AUTH-GATE`.
2. Post cổng chạy lại check của mọi task trong phase. Đỏ ở đâu thì phải sửa trước.
3. Bạn đọc `REPORT.md`. File có trạng thái từng task, tiêu chí của cổng, mọi mục cần người xem và cách duyệt.
4. Bạn duyệt mục `gate` (và các nợ khác nếu muốn) như ở trên.
5. Người điều phối: `run post T-AUTH-GATE` (xanh), rồi `bash harness/tools/fin.sh T-AUTH-GATE "cổng AUTH"`.

Cổng **không** tích hợp được khi còn chờ duyệt. `integrate` từ chối và nói cần làm gì.

Phase sau có `"after": ["AUTH"]`:

- Mặc định, phase sau bắt đầu được khi cổng đã chạy (chờ duyệt cũng được).
- Có `"gate_blocks": True` ở phase AUTH: phase sau chờ tới khi cổng được duyệt và tích hợp hẳn.

## Đổi ngưỡng

`harness/thresholds.json` giữ các con số (thời gian, kích thước, FPS...). Không task nào sửa được file này. Muốn đổi số thì chính bạn sửa và commit, ghi nguồn của số mới ở khoá `_source`.
