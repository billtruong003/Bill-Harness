# Bắt đầu nhanh

Có hai cách bắt đầu: chạy bản demo trong hai phút để xem harness làm gì, hoặc gắn thẳng vào dự án của bạn trong khoảng 15 phút.

## Chạy demo

Cần git, Python 3.9+ và pytest (`pip install pytest`).

```bash
git clone https://github.com/billtruong003/Bill-Harness.git
cd Bill-Harness
bash examples/demo.sh
```

Script tạo một repo tạm, chép harness vào, rồi chạy trọn một phase nhỏ: viết một hàm cộng có test, viết tài liệu cần người duyệt, rồi qua cổng phase. Dọc đường nó cố tình gây vài lỗi để bạn thấy harness bắt chúng: thiếu file kết quả, thêm một file ngoài phạm vi, file duyệt do AI commit, tích hợp cổng khi chưa duyệt. Nó không đụng gì ngoài thư mục tạm và in đường dẫn thư mục đó ở cuối.

Trên Windows, chạy lệnh trong Git Bash.

## Gắn vào dự án của bạn

Phần này dùng Bookshelf làm ví dụ. Thay tên, người duyệt và lệnh test bằng của bạn.

### 0. Chuẩn bị

- Repo đã là git, có ít nhất một commit, và `git status` sạch.
- `python --version` chạy được (macOS/Linux có thể là `python3`).

Cả bộ tài liệu viết lệnh harness dưới dạng `run <lệnh>`. Tạo hàm tắt này một lần trong cửa sổ lệnh:

```powershell
# Windows PowerShell
function run { powershell -NoProfile -File harness/run.ps1 @args }
```

```bash
# macOS, Linux, Git Bash
run() { sh harness/run.sh "$@"; }
```

### 1. Chép thư mục `harness`

```bash
cp -r Bill-Harness/harness ./harness          # PowerShell: Copy-Item -Recurse Bill-Harness\harness .\harness
```

Thư mục phải tên đúng là `harness` và nằm ở gốc repo, vì nhiều đường dẫn trong code ghi cứng `harness/...`. Thư mục `harness/tests` là test của chính harness, xoá đi cũng được.

### 2. Bỏ qua file rác

Thêm vào `.gitignore` ở gốc repo:

```
__pycache__/
.pytest_cache/
```

Lý do: khi chấm, harness coi mọi file mới chưa bị `.gitignore` bỏ qua là file task đã tạo. Một thư mục cache lọt vào sẽ làm task đỏ vì "file ngoài phạm vi". `harness/.gitignore` đã bỏ qua `harness/logs/`.

### 3. Sửa `harness/config.json`

```json
{
  "project_name": "Bookshelf",
  "reviewer": "Lan",
  "branch": "main",
  "max_attempts": 3,
  "bootstrap": {
    "env": [
      {"name": "pytest", "run": "python -m pytest --version", "fix": "pip install pytest"}
    ]
  }
}
```

`reviewer` là chữ người duyệt sẽ ghi vào file duyệt, phải khớp từng ký tự. `bootstrap.env` là danh sách công cụ cần có. Mọi khoá khác ở [Cấu hình](06-reference-config.md).

### 4. Kiểm môi trường

```
> run bootstrap
  ĐẠT  git repo
  ĐẠT  pytest
bootstrap env: 2/2 đạt
```

Dòng nào ĐỎ thì làm theo gợi ý in ở cuối dòng. Lệnh này chỉ kiểm, không tự cài gì.

### 5. Viết phase đầu tiên

Đổi tên file ví dụ thành `harness/tasks/10_auth.py` và viết lại. Đây là phase đăng nhập của Bookshelf:

```python
from dsl import T, C, cmd, doc, manual, gate_task

PHASE = {
    "key": "AUTH",
    "order": 1,
    "name": "Đăng nhập",
    "goal": "Người dùng tạo được tài khoản và đăng nhập",
    "gate": "Đăng ký và đăng nhập chạy đúng, Lan thử tay và đồng ý",
    "armed": True,
}

TASKS = [
    T("T-AUTH-01", "Lưu người dùng, băm mật khẩu", "AUTH", 1, "S",
      new=["bookshelf/users.py", "tests/test_users.py"],
      work="Viết bookshelf/users.py với create_user(email, password) và check_password(email, password). "
           "Mật khẩu băm bằng hashlib.pbkdf2_hmac. Test ở tests/test_users.py.",
      avoid="Không lưu hay in mật khẩu dạng thô.",
      criteria=[
          C("Mật khẩu đúng thì qua, sai thì bị từ chối",
            cmd("python -m pytest -v tests/test_users.py", name="users",
                expect="test_wrong_password_rejected PASSED")),
      ]),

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

    T("T-AUTH-03", "Tài liệu đăng nhập", "AUTH", 2, "S", deps=["T-AUTH-01"],
      new=["docs/auth.md"],
      work="Viết docs/auth.md: cách gọi login và bảng mã lỗi.",
      criteria=[
          C("Tài liệu có đủ mục", doc("docs/auth.md", "login(", "Mã lỗi")),
      ]),

    gate_task("AUTH", 3, "Lan thử đăng ký, đăng nhập và đồng ý cho qua phase AUTH"),
]
```

Từng trường có nghĩa gì được giải thích ở [Hướng dẫn sử dụng](04-user-guide.md#2-viết-task). Tạm thời chỉ cần biết: `new` là file task được tạo, `owns` là file có sẵn mà task được sửa, `criteria` là danh sách tiêu chí, mỗi tiêu chí kèm check chứng minh nó.

### 6. Kiểm dữ liệu, ghi trạng thái, commit

```
> run validate
4 task, 1 phase, 0 ý tưởng, 0 lỗi dữ liệu
> run init
state có 4 task
> run report
đã ghi harness\TASKS.md
đã ghi harness\STATUS.md
> git add -A
> git commit -m "harness: thêm harness"
```

- `validate` bắt lỗi dữ liệu: mã trùng, phụ thuộc sai thứ tự, hai task cùng nhóm đụng chung file, file trong `owns` không tồn tại...
- `init` tạo `state.json`.
- `report` sinh `TASKS.md`, `STATUS.md` và `rules.gen.md`. Lệnh `prompt` ở bước sau cần `rules.gen.md`, nên chạy `report` ít nhất một lần.
- Commit sửa harness luôn bắt đầu bằng `harness:`. Khi chấm phạm vi file, harness bỏ qua những commit này.

### 7. Mở task đầu tiên

```
> run next --phase AUTH
đang chạy: không; còn 1 chỗ
  mở được: T-AUTH-01  [AUTH/1, S]  Lưu người dùng, băm mật khẩu
> run start T-AUTH-01
T-AUTH-01 đang chạy từ edc8aaf1
```

Đến đây harness đã chạy. [Hướng dẫn sử dụng](04-user-guide.md) đi tiếp từ chỗ này: giao task cho agent, chấm, duyệt và qua cổng.

### Gỡ harness

Xoá thư mục `harness/` rồi commit. Ngoài thư mục đó, harness chỉ để lại các commit do chính bạn (hoặc `run finish`) tạo.
