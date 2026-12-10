# Cấu hình: `harness/config.json`

Khoá không ghi thì dùng giá trị mặc định. Khoá bắt đầu bằng `_` không được đọc, dùng để ghi chú.

## Khoá chung

| Khoá | Mặc định | Nghĩa |
|---|---|---|
| `project_name` | `"Project"` | tên in ở đầu `STATUS.md`, `TASKS.md` và lời dặn |
| `reviewer` | `"Owner"` | tên duy nhất được nhận ở trường `reviewer` của file duyệt |
| `ai_trailer` | `"noreply@anthropic.com"` | commit cuối của file duyệt chứa chữ này thì file không được tính. Dùng agent khác thì đổi thành chữ có trong dòng đồng tác giả của agent đó |
| `device_name` | `"thiết bị"` | tên thiết bị trong lời báo của check `device(...)`, ví dụ "kính VR", "điện thoại" |
| `branch` | `"main"` | branch ghi trong lời dặn |
| `max_attempts` | `3` | số lần post đỏ trước khi task kẹt |
| `always_allowed` | `[]` | đường dẫn mọi task được ghi, ví dụ file lock hay code sinh tự động. Dùng được glob |
| `generic_checks` | `[]` | check tự thêm vào task đụng loại file nhất định (xem dưới) |
| `bootstrap` | `{}` | mục kiểm môi trường theo giai đoạn (xem dưới) |
| `test_sources` | `{"roots": [], "ext": [".cs"], ...}` | nơi tìm tên test có sẵn để cảnh báo check không có răng. Chỉ dùng cho check `ut`, `et`, `dt` |
| `scope_ignore` | `[]` | glob của file mà công cụ tự ghi lại mỗi lần chạy (material của pack, settings của editor). C-SCOPE bỏ qua chúng và ghi rõ số file đã bỏ qua |

## `generic_checks`

Gắn một check cho mọi task có file khớp mẫu. Bookshelf muốn mọi task đụng code Python phải qua lint:

```json
"generic_checks": [
  {
    "name": "lint",
    "when": ["bookshelf/**/*.py"],
    "check": {"kind": "cmd", "run": "python -m ruff check bookshelf", "name": "ruff"}
  }
]
```

- `when` so với `owns`, `new`, `removes` của task, không so với file thật đã đổi.
- `check` viết ở dạng dict, các trường giống hàm cùng tên trong [Các loại check](08-reference-checks.md). Hay dùng nhất là `cmd`.
- Check chung hiện trong kết quả ở cột `chung`.

## `bootstrap`

Danh sách công cụ và dịch vụ cần có, chia ba giai đoạn. `run bootstrap --stage <giai đoạn>` kiểm và in cách sửa, không tự sửa gì.

```json
"bootstrap": {
  "env": [
    {"name": "pytest", "run": "python -m pytest --version", "fix": "pip install pytest"},
    {"name": "node 20", "run": "node --version", "expect": "^v20", "fix": "cài Node 20"}
  ],
  "server": [
    {"name": "API local", "run": "curl -fs http://localhost:8000/health", "fix": "chạy: make dev"}
  ],
  "device": []
}
```

- Một mục đạt khi lệnh thoát 0 và, nếu có `expect`, output khớp biểu thức chính quy đó.
- `run` là chuỗi thì chạy qua shell (`cmd /c` trên Windows, `sh -c` nơi khác). Là danh sách thì chạy thẳng.
- `timeout` (giây, mặc định 60) tuỳ chọn.
- `env` luôn có thêm mục "git repo". `server` và `device` chạy cả mục của `env` trước.
- Task dùng check `env("server")` để đòi môi trường đạt.

## Chạy nhanh khi nhiều test

Các khoá này sinh ra khi bộ test của một dự án lớn làm mỗi lần post mất cả chục phút. Hiện chúng chỉ tác động tới check test Unity và .NET (`ut`, `et`, `dt`).

| Khoá | Mặc định | Nghĩa |
|---|---|---|
| `task_tests_only` | `false` | task thường chỉ chạy đúng các test nó khai. Mọi check cùng assembly và category của task gộp vào một lần chạy. Cổng vẫn chạy cả bộ |
| `other_red` | `"warn"` | test không thuộc tiêu chí mà đỏ cùng lần chạy: `"warn"` chỉ cảnh báo và ghi vào `harness/logs/other_red.md`; `"fail"` làm check đỏ |
| `live_named` | `false` | check có tên test thì chạy trong Unity Editor đang mở thay vì mở Unity batch |
| `unity_headless` | `false` | sau lượt batch, mở lại Editor không cửa sổ |

Tên test khai trong tiêu chí mà đỏ hoặc không chạy thì check vẫn đỏ. Check không khai tên (chạy cả bộ, như C-REGRESS) vẫn đỏ khi có bất kỳ test nào đỏ.

## Khoá của Unity và SpacetimeDB

Chỉ cần khi dự án dùng Unity hoặc server SpacetimeDB. Ý nghĩa và cách dùng ở [Dự án Unity](10-unity.md).

| Khoá | Nghĩa |
|---|---|
| `unity` | đường dẫn `Unity.exe` |
| `unity_cli` | đường dẫn Unity CLI, để đóng và mở Editor, chạy test trong Editor đang mở |
| `unity_code`, `gameplay_code` | glob: task đụng thì tự thêm check biên dịch (C-COMPILE), bộ test cũ (C-REGRESS) |
| `regression` | `{platform, assembly, category}` của bộ test cũ cho C-REGRESS |
| `live_tests` | `{categories, assemblies, runner}`: những lượt test chạy trong Editor đang mở |
| `network_smoke`, `live_settle_seconds`, `live_retry_max`, `live_retry_waits`, `hang_after_results` | tinh chỉnh lượt chạy Unity |
| `spacetime`, `server_uri`, `cli_server`, `database`, `module`, `server_data` | server SpacetimeDB chạy trên máy |
| `server_code` | glob: task đụng thì thêm build server và kiểm code client sinh ra |
| `bindings` | `{out, namespace}` của code client sinh từ module |
| `bots_dll` | công cụ đo tải cho check `bots` |
| `seed_config`, `seed_sql`, `server_probe_sql` | dữ liệu mồi sau `run server publish` |

## Biến môi trường & Khoá v2 (Adapter, Hybrid Memory, Autopilot, Test Budget)

| Khoá config | Mặc định | Nghĩa |
|---|---|---|
| `adapters` | `[]` | danh sách adapter bật (`"unity"`, `"spacetimedb"`, `"playwright"`). Tự phát hiện `unity`/`spacetimedb` nếu config có khoá tương ứng |
| `ai_trailers` | 4 trailer phổ biến | danh sách trailer AI (Claude, OpenAI, Google, GitHub) bị chặn trong file duyệt |
| `reviewer_email` | `""` | nếu đặt, email commit file duyệt phải khớp chính xác |
| `test_budget` | `{"S":150,"M":300,"L":500}` | ngưỡng dòng test mới theo cỡ task; đặt `test_budget_mode: "fail"` để bắt cứng |
| `flaky_threshold` | `2` | số lần flake để tự động đưa test vào `harness/quarantine.json` |
| `memory` | `{"embedder":"auto","max_prompt_tokens":850}` | cấu hình Hybrid Memory (`embedder`: `auto`/`fastembed`/`ollama`/`http`/`none`) |
| `autopilot` | `{}` | cấu hình runner (`models`: routing theo `S`/`M`/`L`/`retry`/`reviewer`, `allow_login`, `custom_cmd`) |
| `playwright` | `{}` | cấu hình adapter Playwright (`cmd`, `cwd`, `base_url`, `smoke_when`, `smoke_spec`) |

| Biến môi trường | Nghĩa |
|---|---|
| `HARNESS_STATE` | dùng file state khác để thử lệnh mà không đụng `state.json` thật |
| `HARNESS_COAUTHOR` | dòng đồng tác giả cho `run finish` (để trống thì không ghi) |
| `PYTHON` | python mà `run.sh` dùng, ví dụ `python3` |

Tiếp theo: [Bảng lệnh](07-reference-commands.md).
