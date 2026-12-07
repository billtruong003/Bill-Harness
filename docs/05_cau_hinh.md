# 5. Cấu hình: `harness/config.json`

Khoá thiếu thì dùng giá trị mặc định. Khoá bắt đầu bằng `_` bị bỏ qua, dùng để ghi chú.

## Khoá chung

| Khoá | Mặc định | Nghĩa |
|---|---|---|
| `project_name` | `"Project"` | tên in ở đầu STATUS.md, TASKS.md, lời dặn |
| `reviewer` | `"Owner"` | chữ duy nhất được nhận ở `"reviewer"` trong file duyệt |
| `ai_trailer` | `"noreply@anthropic.com"` | commit cuối của file duyệt chứa chữ này thì file duyệt không tính. Dùng agent khác thì đổi theo dòng đồng tác giả của agent đó |
| `device_name` | `"thiết bị"` | tên thiết bị trong check `device(...)` (kính, điện thoại...) |
| `branch` | `"main"` | branch ghi trong lời dặn |
| `max_attempts` | `3` | số lần post đỏ trước khi task kẹt |
| `always_allowed` | `[]` | đường dẫn task nào cũng được ghi (file lock, code sinh tự động). Glob được |
| `generic_checks` | `[]` | check tự thêm cho mọi task đụng file khớp (xem dưới) |
| `test_sources` | xem dưới | nơi tìm tên test để cảnh báo check "không có răng" |
| `bootstrap` | `{}` | mục kiểm môi trường theo giai đoạn (xem dưới) |
| `scope_ignore` | `[]` | glob: file một công cụ tự ghi lại mỗi lần mở (material của pack, settings của editor) không tính vào C-SCOPE. Tên cũ `scope_unity_rewrites` vẫn đọc |
| `other_red` | `"warn"` | test **ngoài** tiêu chí của task mà đỏ cùng lần chạy: `"warn"` chỉ cảnh báo và ghi vào `harness/logs/other_red.md`; `"fail"` đánh trượt như bản cũ |

## `generic_checks`

```json
"generic_checks": [
  {"name": "lint", "when": ["src/**/*.ts", "src/**/*.tsx"], "check": {"kind": "cmd", "run": "npm run lint"}},
  {"name": "typecheck", "when": ["src/**"], "check": {"kind": "cmd", "run": "npx tsc --noEmit", "timeout": 600}},
  {"name": "unit", "when": ["src/**", "tests/**"], "check": {"kind": "cmd", "run": ["python", "-m", "pytest", "-q"], "expect": "passed"}}
]
```

- `when`: glob so với `owns`, `new`, `removes` của task.
- `check`: một check như trong file task (xem [06_loai_check.md](06_loai_check.md)). Viết dạng JSON.
- Check này chạy sau check của tiêu chí, ghi là `chung` trong kết quả.

## `test_sources`

```json
"test_sources": {"roots": ["tests", "src"], "ext": [".py"], "skip": ["node_modules", ".venv"]}
```

Chỉ dùng cho check có tên test (`ut`, `et`, `dt`). Lúc `start`, harness tìm `TenTest(` trong các file này. Gặp thì cảnh báo check có thể xanh sẵn. Mặc định `roots` rỗng, tức là không tìm.

## `bootstrap`

```json
"bootstrap": {
  "env": [
    {"name": "node 20", "run": "node --version", "expect": "^v2[0-9]", "fix": "cài Node 20 LTS"},
    {"name": "docker chạy", "run": ["docker", "info"], "fix": "mở Docker Desktop"}
  ],
  "server": [
    {"name": "API local trả lời", "run": "curl -sf http://127.0.0.1:3000/health", "fix": "npm run dev"}
  ],
  "device": [
    {"name": "điện thoại nối adb", "run": "adb devices", "expect": "\\tdevice$", "fix": "cắm cáp, bật USB debugging"}
  ]
}
```

- Mục đạt khi lệnh thoát 0 và (nếu có) `expect` là regex khớp output.
- `run bootstrap --stage env|server|device`. Stage `server` và `device` gồm cả các mục của `env`.
- Check `env("server")` trong task dùng đúng danh sách này.

## Khoá của adapter Unity và SpacetimeDB

Chỉ cần khi project là Unity hay có server SpacetimeDB. Xem [10_unity.md](10_unity.md).

| Khoá | Nghĩa |
|---|---|
| `unity` | đường dẫn `Unity.exe` |
| `unity_cli` | đường dẫn Unity CLI (`unity.exe`), để đóng/mở Editor và chạy test trong Editor đang mở |
| `unity_code`, `gameplay_code` | glob: task đụng thì thêm C-COMPILE, C-REGRESS |
| `regression` | `{platform, assembly, category}` của bộ test cũ cho C-REGRESS |
| `live_tests` | `{categories, assemblies, runner}`: chạy test trong Editor đang mở |
| `network_smoke`, `live_settle_seconds`, `hang_after_results` | tinh chỉnh lượt chạy Unity |
| `spacetime`, `server_uri`, `cli_server`, `database`, `module`, `server_data` | server SpacetimeDB local |
| `server_code` | glob: task đụng thì thêm build server và kiểm bindings |
| `bindings` | `{out, namespace}` của code client sinh từ module |
| `bots_dll` | công cụ đo tải cho check `bots` |
| `seed_config`, `seed_sql`, `server_probe_sql` | dữ liệu mồi sau `server publish` |

## Chạy nhanh khi project nhiều test

Project càng lớn thì mỗi lần `post` chạy cả bộ test càng lâu, và một test đỏ sẵn ở chỗ khác làm trượt task không liên quan. Mấy khoá này sinh ra từ đúng chuyện đó (Animals Survival, 01/12):

| Khoá | Mặc định | Nghĩa |
|---|---|---|
| `task_tests_only` | `false` | task thường chỉ chạy đúng các test nó khai. Mọi check của task cùng assembly và category gộp vào một lần chạy. Cổng (`gate=True` hoặc mã `-GATE`) vẫn chạy cả bộ |
| `live_named` | `false` | khi có tên test, chạy ngay trong Editor đang mở thay vì mở Unity batch (cần `live_tests.runner`) |
| `other_red` | `"warn"` | xem bảng trên. Tên test khai mà đỏ hay không chạy thì vẫn trượt |
| `scope_ignore` | `[]` | xem bảng trên |
| `unity_headless` | `false` | lúc mở lại Editor sau lượt batch thì mở không cửa sổ (`--batchmode --until-ready`) |

Quy trình đi kèm: người điều phối tự chạy cả bộ test một lần sau mỗi 3–4 task, và cổng phase chạy cả bộ. Test đỏ ghi trong `other_red.md` thì dọn bằng một task riêng, không bắt task đang làm gánh. C-REGRESS và cổng không nới gì: đỏ là trượt.

## Biến môi trường

| Biến | Nghĩa |
|---|---|
| `HARNESS_STATE` (hoặc `GR_STATE`) | dùng file state khác, để thử mà không đụng state thật |
| `HARNESS_COAUTHOR` | dòng đồng tác giả trong commit của `fin.sh`. Đặt rỗng thì không ghi |
| `PYTHON` | python dùng cho `run.sh` và `fin.sh` |
| `UNITY_HEADLESS` | `1`: `ut.sh` mở lại Editor không cửa sổ (giống khoá `unity_headless`) |
| `RAM_GUARD` | `0`: bỏ qua bước chờ RAM của `ut.sh` / `lt.sh` |
| `UT_NEED_GB`, `LT_NEED_GB` | số GB RAM trống cần trước khi chạy (mặc định 16 và 12) |
| `LT_STALL` | số giây Editor.log đứng yên thì `lt.sh` coi lượt chạy là chết (mặc định 900) |
| `UNITY_EDITOR_LOG` | đường dẫn Editor.log nếu không ở chỗ mặc định |
