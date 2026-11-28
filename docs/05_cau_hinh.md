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

## Biến môi trường

| Biến | Nghĩa |
|---|---|
| `HARNESS_STATE` (hoặc `GR_STATE`) | dùng file state khác, để thử mà không đụng state thật |
| `HARNESS_COAUTHOR` | dòng đồng tác giả trong commit của `fin.sh`. Đặt rỗng thì không ghi |
| `PYTHON` | python dùng cho `run.sh` và `fin.sh` |
