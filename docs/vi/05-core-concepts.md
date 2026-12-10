# Khái niệm cốt lõi

Những gì cần nắm để dùng harness cho đúng, và để hiểu vì sao nó từ chối một việc gì đó.

## Phase, task, tiêu chí, check

```
phase AUTH  (mục tiêu, điều kiện qua cổng)
 ├─ T-AUTH-01           task: một việc, một người làm, một lần chấm
 │   └─ tiêu chí 1      câu mô tả "xong" nghĩa là gì
 │       └─ check       cách máy (hoặc người) chứng minh tiêu chí đó
 ├─ T-AUTH-02
 │   ├─ tiêu chí 1 ─ check cmd
 │   └─ tiêu chí 2 ─ check manual (chờ người)
 └─ T-AUTH-GATE         cổng: audit cả phase + người duyệt đồng ý
```

Một tiêu chí có thể có nhiều check, và đạt khi mọi check của nó đạt. Một tiêu chí chưa có check gọi là MISSING. Còn một tiêu chí MISSING thì cả phase không mở được task nào, vì không có cách nào chấm nó.

## Nhóm và phụ thuộc

- Nhóm là số thứ tự trong phase. Hai task cùng nhóm không được đụng chung file, `validate` kiểm điều này. Nhờ vậy chúng làm song song được.
- Task chỉ được phụ thuộc task ở nhóm trước (hoặc ở phase trước).
- Cổng tự phụ thuộc mọi task không hoãn của phase, và phải nằm ở nhóm cuối.
- Giữa các phase: `"after": ["AUTH"]` bắt phase sau chờ mọi task của AUTH xong và cổng AUTH đã post. Thêm `"gate_blocks": True` ở AUTH thì phải chờ cổng được duyệt và tích hợp hẳn.
- `"armed": False`: phase mới phác, chưa task nào mở được.
- `defer="lý do"` trên task: task bị hoãn, không mở được, và cổng không chờ nó.

## Trạng thái

| Trạng thái | `run status` ghi | Nghĩa | Đi tiếp bằng |
|---|---|---|---|
| todo | chưa (hoặc hoãn) | chưa mở | `start` |
| running | đang | đang làm | `post` |
| red | đỏ | lần post cuối có check đỏ | sửa rồi `post` |
| green | xanh | mọi check đạt | `integrate` / `run finish` |
| pending-human | chờ người | chỉ còn mục chờ duyệt | duyệt rồi `post`, hoặc `integrate` (trừ cổng) |
| integrated | xong | đã tích hợp | `audit` chạy lại check |
| escalated | kẹt | đỏ hết số lượt | `reopen` (người quyết) |
| not-applicable | bỏ | không làm nữa | (hết) |

Task xong (integrated) không bao giờ bị chạy lại như một task mới. Muốn làm thêm thì viết task mới.

## Commit gốc và phạm vi file (C-SCOPE)

Lúc `start`, harness ghi commit hiện tại làm commit gốc. Khi chấm, "file task đã đổi" là:

- file trong mọi commit từ commit gốc tới HEAD,
- cộng file đang sửa chưa commit,
- cộng file mới chưa bị `.gitignore` bỏ qua.

Trong số đó, harness không tính:

- file **bên trong `harness/`** của commit có tiêu đề bắt đầu bằng `harness:` (việc của người điều phối; file ngoài `harness/` vẫn bị tính vào C-SCOPE),
- file của commit mang mã một task khác đã xong hoặc đang kẹt (`T-AUTH-03: ...`), nếu file nằm trong phạm vi của task kia,
- file khớp `scope_ignore` trong config,
- file duyệt mà người duyệt đã commit hợp lệ.

Phần còn lại phải nằm trong phạm vi của task:

- `owns`, `new`, `removes` của task,
- `harness/results/<ID>.md`, `harness/state.json`, `STATUS.md`, `rules.gen.md`, `lessons.md`,
- `always_allowed` trong config,
- với cổng: `harness/gates/<PHASE>/**`,
- với Unity: file `.meta` đi kèm file được phép.

Và không bao giờ được là: `harness/approvals/**`, `harness/thresholds.json`, `harness/baseline/**`, `harness/lib/**`, `harness/tasks/**`, `harness/TASKS.md`.

Hệ quả thực tế: commit sửa harness phải có tiêu đề `harness:`, nếu không nó sẽ bị tính cho task đang mở. Và thư mục cache, build phải nằm trong `.gitignore`.

## Lượt và kẹt

Mỗi lần `post` (không `--dry`) ra đỏ tính một lượt. Đỏ vì check bị lỗi (mã 2) thì không tính, vì đó là lỗi môi trường chứ không phải lỗi của việc. Đủ `max_attempts` lượt (mặc định 3) thì task kẹt. Số lượt chỉ tăng: harness từ chối ghi `state.json` nếu số lượt của một task thấp hơn bản trên đĩa. `reopen` không xoá lượt cũ mà cho thêm một lượt.

## Duyệt và nợ duyệt

Check `manual` (và `device`, cũng là chờ người) đạt khi `harness/approvals/<ID>.json` có mục cùng `key` và file đó hợp lệ: đúng tên người duyệt, ngày đúng dạng, mỗi mục có ghi chú, đã commit, không sửa sau commit, và commit cuối không mang dòng đồng tác giả AI.

Task thường mà chỉ còn chờ duyệt vẫn tích hợp được. Mục chờ thành nợ duyệt, hiện ở `run status` và `STATUS.md`. Nợ được xoá khi `audit` thấy mục đã được duyệt. Riêng cổng thì phải duyệt xong mới tích hợp.

## Check có răng

Một check có răng chỉ đạt khi việc thật sự đã làm. Trước khi viết check, tự hỏi: "Nếu người thi hành không làm gì, check này có đạt không?" Nếu có, thêm điều kiện: đòi tên test cụ thể trong output (`expect`), đòi tên mục trong tài liệu, đòi clip mới hơn lúc mở task.

Với test Unity và .NET (`ut`, `et`, `dt`), lúc `start` harness còn tìm trong mã nguồn: tên test task khai mà đã có sẵn thì nó cảnh báo, vì check đó có thể xanh ngay từ đầu.

## Harness chặn gì và không chặn gì

Harness là vài lệnh bạn chạy. Không có tiến trình nào chạy nền, và mọi thứ nằm trong git, nên ai có quyền ghi repo đều có thể sửa bất cứ gì. Ba nhóm dưới đây tách rõ chuyện đó.

**Code chặn thật** (lệnh từ chối hoặc check đỏ):

- `start` từ chối khi phụ thuộc chưa xong, phase chưa armed hoặc còn tiêu chí MISSING, phase khai trong `after` chưa xong, cây git chưa sạch, hoặc một task đang mở (running hay red) đụng cùng file.
- Dữ liệu task có lỗi thì `start`, `post`, `next` đều dừng và in lỗi.
- `post` tính lượt, khoá task khi hết lượt, và không cho post task không ở trạng thái mở.
- `integrate` / `finish` chỉ nhận task xanh hoặc chờ người, đòi cây sạch, đối chiếu `tree_sha` khớp lần `post` xanh, và từ chối cổng chưa được duyệt.
- C-SCOPE đỏ khi task đổi file ngoài phạm vi hoặc đụng vào đường dẫn cấm.
- File duyệt không hợp lệ thì không được tính.
- Số lượt trong `state.json` không giảm được qua lệnh của harness.

**Quy ước, harness không kiểm được:**

- Mỗi lúc một task. `next` chỉ gợi ý trong giới hạn `--max` (mặc định 1), nhưng `start` vẫn nhận task thứ hai nếu nó không đụng file của task đang mở.
- Commit `harness:` chỉ được miễn cho file bên trong `harness/`; bất kỳ file source code nào bị sửa dưới tiêu đề `harness:` vẫn làm C-SCOPE đỏ.
- Người duyệt tự commit file duyệt. Harness chỉ kiểm dòng đồng tác giả AI, không biết ai thật sự gõ lệnh commit.
- Nội dung file kết quả là thật. Harness chỉ kiểm có đủ bốn tiêu đề.
- Lời dặn trong `prompt` và `CLAUDE.md` là chữ, agent có thể không làm theo.

**Việc của bạn:**

- Viết check có răng. Harness chặt tới đâu là do check tới đó.
- Đọc diff của task và các commit `harness:` trước khi tin một màu xanh.
- Giữ `state.json` trong git và không sửa tay.
- Giữ bí mật (API key, file `.env`) ngoài repo. Harness không quét nội dung file.

Tiếp theo: [Cấu hình](06-reference-config.md).
