# Hướng dẫn sử dụng

Trang này đi trọn một phase của Bookshelf, từ lúc lên kế hoạch tới lúc Lan nghiệm thu. Các đoạn output là output thật của harness khi chạy ví dụ này. Lệnh viết dạng `run <lệnh>` (cách tạo hàm `run` ở [Bắt đầu nhanh](03-getting-started.md#0-chuẩn-bị)).

## 1. Lên kế hoạch

### Viết PLAN.md

`harness/PLAN.md` là thứ người thi hành đọc trước mỗi task. Agent mất ngữ cảnh giữa chừng cũng đọc lại từ đây. Điền những gì một người mới vào dự án cần biết:

- Bối cảnh: sản phẩm làm gì, công nghệ, cách chạy test. Ví dụ: "Bookshelf là dịch vụ Python 3.11, test bằng `python -m pytest`".
- Quyết định đã chốt: "Mật khẩu băm bằng pbkdf2, không dùng thư viện ngoài (Lan, 02/12)".
- Quy tắc riêng: "Không log email người dùng".
- Sự thật đã kiểm chứng: những gì đã thử thật, kèm nguồn. Agent hay tin trí nhớ của nó hơn tài liệu, nên mục này nói rõ cái gì đã được đo.

Đừng ghi tiến độ vào PLAN.md. Tiến độ nằm ở `STATUS.md`, sinh tự động.

### Chia phase

Một phase là một chặng có mục tiêu kiểm được và kết thúc bằng buổi nghiệm thu. Bookshelf bắt đầu với AUTH (đăng nhập), sau đó mới tới BOOKS (thêm, sửa, xoá sách). Mỗi phase nằm trong một file `harness/tasks/NN_<tên>.py`.

Giữ phase nhỏ: 2 tới 6 task là vừa. Phase dài thì lâu mới tới buổi nghiệm thu, và lỗi nằm lâu hơn.

## 2. Viết task

Đây là T-AUTH-02 trong file `10_auth.py`:

```python
T("T-AUTH-02", "API đăng nhập", "AUTH", 2, "M", deps=["T-AUTH-01"],
  owns=["bookshelf/app.py"], new=["tests/test_login.py"],
  work="Thêm hàm login(email, password) vào bookshelf/app.py: đúng thì trả token, sai thì trả lỗi 401 "
       "kèm thông báo dễ hiểu.",
  criteria=[
      C("Sai mật khẩu thì trả 401",
        cmd("python -m pytest -v tests/test_login.py", name="login",
            expect="test_wrong_password_401 PASSED")),
      C("Thông báo lỗi dễ hiểu", manual("login-msg", "Đăng nhập sai mật khẩu, đọc thông báo lỗi")),
  ]),
```

Năm tham số đầu theo thứ tự: mã, tên, phase, nhóm, cỡ.

- **Mã** có dạng `T-<PHASE>-<2 hoặc 3 chữ số>`, riêng cổng là `T-<PHASE>-GATE`.
- **Nhóm**: task cùng nhóm không được đụng chung file. Task phụ thuộc phải nằm ở nhóm sau.
- **Cỡ**: S, M hoặc L. Lớn hơn L thì chia nhỏ.
- **`deps`**: task phải xong trước.
- **`owns`**: file có sẵn mà task được sửa. **`new`**: file task tạo. **`removes`**: file task xoá hoặc chuyển đi. Dùng được `*` (trong một thư mục) và `**` (xuyên thư mục).
- **`work`**: việc cần làm, viết như dặn một đồng nghiệp. **`avoid`**: điều không được làm.
- **`criteria`**: danh sách `C(câu tiêu chí, check...)`. Một tiêu chí chưa có check sẽ chặn cả phase (xem bên dưới).

### Viết check có răng

Check có răng là check chỉ đạt khi việc thật sự xong. Hai chỗ hay hở:

- `cmd("python -m pytest tests/test_login.py")` đạt khi file có bất kỳ test nào qua, kể cả một test rỗng như `def test_ok(): pass`. Thêm `expect` để đòi output có đúng tên test: `expect="test_wrong_password_401 PASSED"`. Test đó chưa được viết hoặc không qua thì check đỏ, với lời báo `thoát 0 nhưng thiếu chữ '...' trong output` nếu lệnh vẫn thoát 0.
- Check chỉ kiểm file có tồn tại thì agent tạo file rỗng là qua. Check tài liệu nên đòi tên mục: `doc("docs/auth.md", "login(", "Mã lỗi")`.

Có những thứ máy không kiểm được. Khi đó dùng `manual(key, ghi chú)`: task dừng ở trạng thái chờ người cho tới khi người duyệt đồng ý mục `key`. Ghi chú nên là một việc cụ thể ("đăng nhập sai mật khẩu, đọc thông báo lỗi"), không phải câu chung chung ("kiểm tra chất lượng").

Toàn bộ loại check ở [Các loại check](08-reference-checks.md).

### Kiểm dữ liệu

```
> run validate
4 task, 1 phase, 0 ý tưởng, 0 lỗi dữ liệu
> run missing
0 tiêu chí chưa có check (0 thuộc phase đã armed)
```

`validate` in từng lỗi kèm mã task. `missing` liệt kê tiêu chí chưa có check. Phase có `"armed": True` mà còn tiêu chí thiếu check thì không task nào trong phase mở được. Bạn có thể phác trước một phase với `"armed": False`, viết tiêu chí trước rồi điền check sau.

Sửa xong file task thì commit với tiêu đề bắt đầu bằng `harness:`.

## 3. Giao việc

### Mở task

```
> run next --phase AUTH
đang chạy: không; còn 1 chỗ
  mở được: T-AUTH-01  [AUTH/1, S]  Lưu người dùng, băm mật khẩu
> run start T-AUTH-01
T-AUTH-01 đang chạy từ edc8aaf1
```

`start` từ chối khi task chưa đủ điều kiện, và nói lý do: còn chờ task khác, phase chưa armed, task đang mở khác đụng cùng file, hoặc cây git chưa sạch. `edc8aaf1` là commit gốc: mọi thay đổi sau commit này được tính cho T-AUTH-01. `start` ghi vào `state.json`. Nên commit file đó trước khi giao việc (`git commit -am "harness: start T-AUTH-01"`) để người thi hành bắt đầu từ cây sạch.

### Lấy lời dặn

```
> run prompt T-AUTH-01
## Vai trò

Bạn thi hành đúng một task: T-AUTH-01, trong project Bookshelf ...
```

`prompt` in ra một bản dặn đầy đủ: việc cần làm, tiêu chí và check, file được sửa và được tạo, file cấm đụng, file kết quả phải viết, các bài học đã ghi, khi nào phải dừng và báo. Mẫu nằm ở `harness/prompts/task.md.tmpl`, sửa được.

Đưa bản dặn này cho người thi hành. Với Claude Code, cách gọn nhất là:

> Làm task T-AUTH-01. Chạy `powershell -File harness/run.ps1 prompt T-AUTH-01` rồi làm đúng theo đó. Tự chạy `post --dry` tới khi xanh, commit, không integrate.

### Cho agent biết luật của repo

Thêm đoạn sau vào `CLAUDE.md` ở gốc repo (hoặc file hướng dẫn tương ứng của agent bạn dùng). Agent đọc nó mỗi lần mở repo:

```markdown
## Harness

Việc đi qua `harness/`. Đọc `harness/PLAN.md` và chạy `powershell -File harness/run.ps1 status` trước khi làm.

- Mỗi lần một task: `run.ps1 next` → `start <ID>` → làm → `post <ID> --dry` → `post <ID>` → `bash harness/tools/fin.sh <ID> "mô tả"`.
- Chỉ sửa file trong phạm vi của task (`run.ps1 prompt <ID>` in ra phạm vi). Cần file khác thì dừng và hỏi.
- Không bao giờ tạo, sửa hay commit `harness/approvals/`. Không sửa `harness/thresholds.json`.
- Không nới tiêu chí cho xanh. Thấy check sai thì dừng và báo.
- Sửa harness (task, check, lib) thì commit riêng, tiêu đề bắt đầu bằng `harness:`.
- Đỏ 3 lần thì task kẹt: ghi `harness/logs/<ID>/DIAGNOSIS.md` rồi báo, không tự `reopen`.
```

Các dòng này là quy ước cho agent. Phần nào được code chặn thật, xem [Harness chặn gì và không chặn gì](05-core-concepts.md#harness-chặn-gì-và-không-chặn-gì).

### Người thi hành nộp gì

Ngoài code, người thi hành viết `harness/results/<ID>.md` với bốn mục. Harness chỉ tìm các dòng tiêu đề (bắt đầu bằng `#`) có chứa những chữ sau, không phân biệt hoa thường:

```markdown
# T-AUTH-01

## Đã làm
create_user và check_password, băm bằng pbkdf2.

## Kiểm tra
python -m pytest -v tests/test_users.py: 2 passed.

## Lệch so với task
Không.

## Chưa xong
Chưa lưu xuống đĩa, user chỉ nằm trong bộ nhớ.
```

Bốn chữ bắt buộc là "Đã làm", "Kiểm tra", "Lệch", "Chưa xong". Viết thêm phần tiếng Anh vào tiêu đề cũng được, ví dụ `## Kiểm tra (Checks)`. Harness không kiểm nội dung bên dưới có đúng sự thật không. Đó là việc người đọc file.

Commit với tiêu đề bắt đầu bằng mã task: `T-AUTH-01: lưu người dùng, băm mật khẩu`.

## 4. Chấm kết quả

### Tự kiểm với `--dry`

Lần đầu Claude chạy `post --dry`, nó chưa viết file kết quả:

```
> run post T-AUTH-01 --dry
T-AUTH-01: RED
  ĐẠT  #1     C-CMD[users]      thoát 0, có 'test_wrong_password_rejected PASSED'
  ĐẠT  chung  C-SCOPE           2 file đổi, đều trong phạm vi
  ĐỎ   chung  C-RESULT          chưa có harness/results/T-AUTH-01.md
log: harness\logs\T-AUTH-01\dry-20261207T113002
```

Cột thứ hai cho biết dòng đó thuộc tiêu chí số mấy (`#1`) hay là check chung. Viết xong file kết quả, Claude tiện tay để lại một file ghi chú:

```
> run post T-AUTH-01 --dry
T-AUTH-01: RED
  ĐẠT  #1     C-CMD[users]      thoát 0, có 'test_wrong_password_rejected PASSED'
  ĐỎ   chung  C-SCOPE           1 file ngoài phạm vi của task
           - notes.txt
  ĐẠT  chung  C-RESULT          harness/results/T-AUTH-01.md đủ mục
```

`--dry` không ghi trạng thái, không tính lượt, nên tự kiểm bao nhiêu lần cũng được.

### Chấm thật

Xoá file thừa, commit, rồi chấm:

```
> run post T-AUTH-01
T-AUTH-01: GREEN
  ĐẠT  #1     C-CMD[users]      thoát 0, có 'test_wrong_password_rejected PASSED'
  ĐẠT  chung  C-SCOPE           3 file đổi, đều trong phạm vi
  ĐẠT  chung  C-RESULT          harness/results/T-AUTH-01.md đủ mục
log: harness\logs\T-AUTH-01\1
```

Mã thoát của lệnh: 0 xanh, 1 đỏ hoặc kẹt, 3 chờ người. Log đầy đủ ở thư mục in ra: `verdict.json` là kết quả từng check, `cmd_<tên>.log` là toàn bộ output của lệnh.

### Khi đỏ

T-AUTH-02 lần đầu post bị đỏ vì test kỳ vọng sai mã lỗi:

```
> run post T-AUTH-02
T-AUTH-02: RED
  ĐỎ   #1     C-CMD[login]          thoát 1
           - E       assert 401 == 403
           - tests\test_login.py:12: AssertionError
  CHỜ  #2     C-MANUAL[login-msg]   chờ Lan duyệt (chưa có file duyệt)
           - Đăng nhập sai mật khẩu, đọc thông báo lỗi
  ĐẠT  chung  C-SCOPE               3 file đổi, đều trong phạm vi
  ĐẠT  chung  C-RESULT              harness/results/T-AUTH-02.md đủ mục
```

Harness in mấy dòng cuối của output ngay dưới check đỏ (`verdict.json` giữ 15 dòng), nên thường không cần mở log. Có ba hướng xử lý:

1. Việc sai: sửa, commit, post lại.
2. Check sai (sai tên test, sai đường dẫn): người thi hành dừng và báo. Người điều phối sửa file task, commit `harness: sửa check T-AUTH-02`, rồi post lại.
3. Cần sửa file ngoài phạm vi: người điều phối thêm file đó vào `owns` hay `new` (cũng commit `harness:`). Không lách.

Mỗi lần post đỏ tính một lượt. Đỏ do check lỗi (mã 2, ví dụ thiếu công cụ) thì không tính. Hết `max_attempts` lượt (mặc định 3), task chuyển sang **escalated**:

```
T-AUTH-02 escalated: đã đỏ 3 lượt. Ghi chẩn đoán vào harness\logs\T-AUTH-02\DIAGNOSIS.md
```

Task kẹt không giữ chỗ của task khác, nhưng task phụ thuộc nó phải chờ. Ghi nguyên nhân gốc vào `DIAGNOSIS.md`, sửa gốc rễ, rồi người quyết định mới cho thêm lượt:

```
run reopen T-AUTH-02 --reason "test kỳ vọng sai mã lỗi, đã sửa ở harness: commit 1a2b3c"
```

Task kẹt lâu mới mở lại thì thêm `--base HEAD`, để những commit của task khác làm trong lúc chờ không bị tính vào phạm vi của nó.

## 5. Tích hợp

```
> bash harness/tools/fin.sh T-AUTH-01 "lưu người dùng"
T-AUTH-01 đã tích hợp ở ca15b31b
caf991b harness: state after T-AUTH-01
ca15b31 T-AUTH-01: lưu người dùng
```

`fin.sh` làm ba việc: commit những gì còn lại của task, gọi `run integrate`, rồi commit `state.json` với tiêu đề `harness: state after ...`. Commit do `fin.sh` tạo có dòng `Co-Authored-By` của Claude. Đặt biến `HARNESS_COAUTHOR` để đổi dòng đó, đặt rỗng để bỏ hẳn.

`integrate` chỉ nhận task xanh hoặc chờ người, và cây git phải sạch. Task thường đang chờ người vẫn tích hợp được: mục chưa duyệt thành **nợ duyệt**, công việc phía sau không bị chặn.

```
> bash harness/tools/fin.sh T-AUTH-02 "API đăng nhập"
T-AUTH-02 đã tích hợp ở 874522b4, còn nợ duyệt: login-msg
> run status
AUTH Đăng nhập                            2/4   chưa 2  nợ duyệt 1
```

## 6. Duyệt

Phần này dành cho người duyệt, ở đây là Lan.

`run status`, `STATUS.md` (mục "Đang chờ bạn") và báo cáo cổng liệt kê mọi mục đang chờ. Mỗi lần post có mục chờ người, harness để sẵn một mẫu ở `harness/logs/<ID>/<n>/approval-request.json`:

```json
{
 "_huong_dan": "Điền reviewer là Lan, date, và note cho từng mục đồng ý; xoá mục không đồng ý. ...",
 "reviewer": "",
 "date": "",
 "items": {
  "login-msg": {"_can_kiem": "Đăng nhập sai mật khẩu, đọc thông báo lỗi", "note": ""}
 }
}
```

Lan chạy thử, đăng nhập sai mật khẩu, thấy thông báo ổn, rồi tạo `harness/approvals/T-AUTH-02.json`:

```json
{
  "reviewer": "Lan",
  "date": "2026-12-07",
  "items": {
    "login-msg": {"note": "Thông báo rõ, không lộ email nào tồn tại"}
  }
}
```

và tự commit:

```
git add harness/approvals/T-AUTH-02.json
git commit -m "duyệt T-AUTH-02"
```

File duyệt chỉ được tính khi đủ các điều kiện sau. Thiếu điều kiện nào, harness in lý do ngay trên dòng CHỜ:

- `reviewer` đúng từng chữ với config.
- `date` dạng `YYYY-MM-DD`.
- Mỗi mục đồng ý có `note` không rỗng. Mục chưa ổn thì bỏ ra khỏi `items` và báo người làm.
- File đã commit và không bị sửa sau commit.
- Commit cuối chạm vào file không chứa dòng đồng tác giả của AI (mặc định là chữ `noreply@anthropic.com`, đổi ở `ai_trailer`). Vì vậy đừng nhờ agent commit hộ.

Duyệt xong thì cho harness đọc lại. Task còn mở (chưa tích hợp, hoặc là cổng) thì `run post <ID>`. Task đã tích hợp với nợ duyệt thì chạy audit:

```
> run audit --phase AUTH
audit: 2 task, 0 hồi quy, 0 task còn nợ duyệt
```

## 7. Audit và cổng phase

### Audit

`run audit` chạy lại check của mọi task đã tích hợp (không kiểm phạm vi file), cập nhật nợ duyệt, và báo task nào trước xanh giờ đỏ (`HỒI QUY ...`). Chạy nó sau mỗi nhóm task, hoặc bất cứ lúc nào nghi có gì vừa làm hỏng việc cũ.

### Cổng

T-AUTH-GATE là buổi nghiệm thu phase. Cổng tự phụ thuộc vào mọi task của phase, nên chỉ mở được khi chúng đã xong.

```
> run start T-AUTH-GATE
> run gate AUTH
đã ghi harness\gates\AUTH\REPORT.md
```

`REPORT.md` có trạng thái từng task kèm commit, tiêu chí của cổng, mọi mục cần người xem trong phase, và cách duyệt. Người điều phối viết file kết quả của cổng, commit, rồi post:

```
> run post T-AUTH-GATE
T-AUTH-GATE: PENDING-HUMAN
  ĐẠT  #1     C-AUDIT[AUTH]         audit AUTH: 3 task xanh
  CHỜ  #2     C-MANUAL[gate]        chờ Lan duyệt (chưa có file duyệt)
```

Khác task thường, cổng không tích hợp được khi còn chờ:

```
> run integrate T-AUTH-GATE
T-AUTH-GATE là cổng và còn chờ duyệt; người duyệt commit harness/approvals/T-AUTH-GATE.json rồi post lại
```

Lan đọc báo cáo, thử đăng ký và đăng nhập, rồi duyệt mục `gate` trong `harness/approvals/T-AUTH-GATE.json` như ở bước 6. Sau đó:

```
> run post T-AUTH-GATE
T-AUTH-GATE: GREEN
  ĐẠT  #1     C-AUDIT[AUTH]         audit AUTH: 3 task xanh
  ĐẠT  #2     C-MANUAL[gate]        Lan đã duyệt: Đã thử đăng ký, đăng nhập đúng và sai
> bash harness/tools/fin.sh T-AUTH-GATE "cổng AUTH"
T-AUTH-GATE đã tích hợp ở 256bdff0
```

Phase AUTH xong.

## 8. Giao nhiều task cho agent

Có ba mức tự động.

**Bạn điều phối, agent làm từng task.** Bạn `start`, đưa lời dặn cho Claude, xem diff, rồi `post` và `fin.sh`. Chậm nhưng bạn thấy hết.

**Một phiên Claude điều phối cả phase.** Giao cho nó: "Chạy phase AUTH qua harness tới cổng. Mỗi task: start, làm (hoặc giao subagent với lời dặn từ `run prompt`), post, fin.sh. Dừng ở cổng để mình duyệt." Phiên điều phối giữ thứ tự, sửa check sai bằng commit `harness:` và ghi bài học. Bạn chỉ quay lại ở các mục chờ duyệt và ở cổng.

**Chạy không người trông** với `auto.ps1` (chỉ Windows PowerShell, cần Claude Code CLI và API key):

```powershell
$env:ANTHROPIC_API_KEY = "<key của bạn>"
powershell -File harness/auto.ps1 -Phase AUTH -TaskBudget 10 -TotalBudget 40
```

Script làm một task: kiểm trần tiền theo sổ chi tiêu `harness/logs/auto/spend.json`, chọn task đầu tiên mở được (hoặc task ở `-Id`), `start`, gọi `claude -p` với lời dặn của harness và trần tiền cho task đó. Agent không được chạy `git push` hay `ssh` và không được sửa `approvals/` hay `thresholds.json`. Xong lượt, script kiểm lại hai thư mục đó, rồi `post`. Xanh hoặc chờ người thì gọi `fin.sh`, đỏ thì dừng.

`autoloop.ps1` gọi `auto.ps1` lặp lại cho tới khi hết task mở được, chỉ còn cổng, có task đỏ, hoặc tiền còn dưới mức tối thiểu:

```powershell
powershell -File harness/autoloop.ps1 -Phase AUTH -StartBalance 50 -MinLeft 4 -TaskCap 15
```

Báo cáo ghi ở `harness/logs/auto/REPORT.md`. Cổng không bao giờ tự qua, vì nó luôn chờ người duyệt. Số tiền là số `claude` tự báo sau mỗi lượt, không phải số dư thật trên tài khoản. Tham số đầy đủ ở [Bảng lệnh](07-reference-commands.md#autops1-và-autoloopps1).

## 9. Ghi bài học

Khi một lỗi tốn hơn 20 phút hoặc lặp lại lần hai, ghi nó lại:

```powershell
python harness/lib/rules.py add --task T-AUTH-02 --check C-SCOPE --kind scope `
  --symptom "Commit dính file .env.local" `
  --cause "Script dev tạo .env.local mà .gitignore chưa có" `
  --fix "Thêm .env.local vào .gitignore; task không bao giờ commit file .env"
```

Lệnh thêm một dòng vào `harness/lessons.md` và sinh lại `harness/rules.gen.md`. Mọi lời dặn từ `run prompt` về sau đều chép các luật trong `rules.gen.md`, nên agent sau không lặp lỗi cũ. Bài học chỉ để nhớ, không cần thành luật, thì ghi `--check -`. `lessons.md` chỉ thêm dòng, không sửa dòng cũ.

## 10. Phase tiếp theo

Bookshelf thêm phase BOOKS trong `harness/tasks/20_books.py`. Một vài công cụ cho lúc này:

- `"after": ["AUTH"]` trong `PHASE`: task của BOOKS chỉ mở được khi AUTH đã xong. Mặc định chỉ cần cổng AUTH đã post tới mức chờ duyệt, chưa cần được duyệt. Thêm `"gate_blocks": True` vào phase AUTH nếu muốn phase sau chờ tới khi cổng được duyệt hẳn.
- `"armed": False` để phác phase trước: viết task và tiêu chí bằng `brief(...)`, chưa cần check. Không task nào của phase mở được cho tới khi bạn viết đủ check và đổi thành `True`.
- `PATCH` sửa một task đã có mà không viết lại nó: nối thêm việc, thêm tiêu chí, thêm file, hoãn task.
- Thêm hay bỏ task sau khi đã `init` thì chạy `run sync` để cập nhật `state.json`.

Chi tiết ở [Các loại check](08-reference-checks.md) và [Bảng lệnh](07-reference-commands.md).
