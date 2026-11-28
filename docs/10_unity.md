# 10. Project Unity (và SpacetimeDB)

Harness sinh ra từ một game Unity VR, nên có sẵn các check cho Unity, .NET và SpacetimeDB. Project không dùng mấy thứ này thì bỏ qua trang này.

## Cài thêm

1. Chép `extras/unity/ut.sh`, `lt.sh`, `lt_read.py` vào `harness/tools/`.
2. (Tuỳ chọn, để chạy test trong Editor đang mở) Chép `extras/unity/HarnessTests.cs` vào một thư mục `Editor` của project, ví dụ `Assets/_Project/Editor/`. Lớp nằm trong namespace `HarnessKit.EditorTools`. Đổi namespace thì ghi tên đầy đủ vào `live_tests.runner`.
3. Thêm vào `config.json`:

```json
{
  "unity": "C:/Program Files/Unity/Hub/Editor/6000.3.10f1/Editor/Unity.exe",
  "unity_cli": "%LOCALAPPDATA%/Unity/bin/unity.exe",
  "unity_code": ["Assets/**/*.cs", "Assets/**/*.asmdef", "Packages/**/*.cs"],
  "gameplay_code": ["Assets/_Project/Game/**"],
  "regression": {"platform": "PlayMode", "assembly": "Game.Tests", "category": "!Playtest"},
  "test_sources": {"roots": ["Assets/_Project"], "ext": [".cs"]},
  "hang_after_results": 90,
  "live_tests": {"categories": ["Network"], "assemblies": ["Game.Tests"], "runner": "HarnessKit.EditorTools.HarnessTests"}
}
```

4. `run bootstrap`: có khoá `unity` thì harness kiểm thêm Unity, .NET SDK và Editor đang giữ project.
5. `run baseline`: ghi danh sách test cũ (mọi test phải đạt) vào `harness/baseline/suite.json`, dùng cho C-REGRESS.

## Check

```python
from dsl import ut, et, dt, regress

ut("Game.Tests", "HudTests.ShowsHealth", "HudTests.HidesOnDeath")   # PlayMode
et("Game.Editor.Tests", "BuildTests.SceneListComplete")             # EditMode
ut("Game.Tests", category="Network")                                 # cả category
dt("Server.Tests", "LoginTests.WrongPasswordFails", server=True)     # dotnet test, cần server
regress()                                                            # bộ test cũ không mất, không hỏng
```

- Harness chạy cả assembly (hay category) một lần rồi đọc file NUnit để tìm từng tên test. Nó không dùng `-testFilter`, vì tên có ngoặc bị hiểu là regex.
- Đừng gắn `[Explicit]` cho test mà task khai: chạy batch thì Unity bỏ qua test đó.
- Task đụng `unity_code` thì tự có thêm C-COMPILE (biên dịch sạch). Đụng `gameplay_code` thì có thêm C-REGRESS.
- Nhiều check cùng assembly trong một lần post chỉ chạy Unity một lần.

## Editor đang mở

- Unity chỉ cho một tiến trình mỗi project. Lúc check cần Unity batch mà Editor đang mở, harness đóng Editor bằng `unity_cli` rồi mở lại sau. Không có `unity_cli` thì báo lỗi môi trường (mã 2).
- Có `live_tests`: test thuộc category hay assembly liệt kê ở đó chạy ngay trong Editor đang mở (qua `HarnessTests.cs`). Cách này nhanh hơn, và Editor có cửa sổ nên đo khung hình và quay clip giống máy thật. `run post ID --batch` buộc chạy batch.
- Network test đỏ thì được chạy lại một lần riêng. Kết quả ghi rõ "chạy lại mới đạt".

## Công cụ tay

```bash
bash harness/tools/ut.sh PlayMode "Game.Tests" "!Network;!Playtest"   # batch, in từng test đỏ
bash harness/tools/lt.sh HudTests                                      # trong Editor đang mở
bash harness/tools/lt.sh Clip18 playmode explicit                      # test [Explicit], ví dụ quay clip
```

`ut.sh` đọc đường dẫn Unity từ `config.json`, hoặc từ biến `UNITY_EXE`.

## SpacetimeDB

Thêm các khoá `spacetime`, `server_uri`, `cli_server`, `database`, `module`, `server_data`, `server_code`, `bindings` (xem [05_cau_hinh.md](05_cau_hinh.md#khoá-của-adapter-unity-và-spacetimedb)). Sau đó:

- `run server start|status|publish`.
- Task đụng `server_code` thì có thêm C-SERVER-BUILD và C-BINDINGS (code client sinh từ module phải khớp).
- Code sinh ra nằm ở `bindings.out`, nên thêm thư mục đó vào `always_allowed`.

## Bẫy đã gặp

| Triệu chứng | Nguyên nhân | Cách tránh |
|---|---|---|
| Lần chạy Unity thứ hai thoát ngay, không kết quả | Editor khác đang giữ `Temp/UnityLockfile` | đóng Editor hoặc đặt `unity_cli` |
| Test khai mà "không chạy" | `[Explicit]` hoặc tên có ngoặc | bỏ `[Explicit]`; harness tự tìm tên trong XML |
| Unity treo sau khi ghi kết quả | thoát chậm | `hang_after_results` (giây) diệt tiến trình khi file kết quả đứng yên |
| Script build đổi tên sản phẩm của game | PlayerSettings không được trả lại | trả lại trong `finally`. `ProjectSettings/**` nằm ngoài phạm vi của mọi task không khai nó |
| Sinh lại code client đổi GUID mọi file | xoá thư mục kèm `.meta` | sinh ra thư mục tạm rồi đồng bộ từng file |
