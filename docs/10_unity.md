# 10. Project Unity (và SpacetimeDB)

Harness sinh ra từ một game Unity VR, nên có sẵn các check cho Unity, .NET và SpacetimeDB. Project không dùng mấy thứ này thì bỏ qua trang này.

## Cài thêm

1. Chép `extras/unity/ut.sh`, `lt.sh`, `lt_read.py`, `ram_guard.sh`, `dismiss_dialog.ps1` vào `harness/tools/`.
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
  "live_tests": {"categories": ["Network"], "assemblies": ["Game.Tests"], "runner": "HarnessKit.EditorTools.HarnessTests"},
  "task_tests_only": true,
  "scope_ignore": ["Assets/ThirdParty/**/*.mat"]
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

## Khi project nhiều test

Bộ test lớn dần thì mỗi `post` (đóng Editor, mở Unity batch chạy cả assembly, mở lại Editor) mất cả chục phút, và một test đỏ sẵn ở chỗ khác làm trượt task chẳng liên quan. Cách đã dùng ở Animals Survival:

1. `"task_tests_only": true`: task thường chỉ chạy test nó khai (gộp theo assembly và category). Cổng vẫn chạy cả bộ.
2. Khai tên lớp khi muốn cả lớp: `ut("Game.Tests", "HudTests")`.
3. Test đỏ ngoài tiêu chí chỉ cảnh báo và vào `harness/logs/other_red.md`. Dọn chúng một lần bằng một task riêng.
4. Người điều phối tự chạy cả bộ sau mỗi 3–4 task: `bash harness/tools/ut.sh PlayMode "Game.Tests"`.
5. `"live_named": true` nếu có `HarnessTests.cs`: test có tên chạy luôn trong Editor đang mở, không đóng/mở Editor.
6. `scope_ignore` cho file Unity tự ghi lại khi mở project (material của pack cũ, settings), để C-SCOPE không bắt task gánh.

C-REGRESS và cổng không đổi: đỏ là trượt.

## Công cụ tay

```bash
bash harness/tools/ut.sh PlayMode "Game.Tests" "!Network;!Playtest"   # batch, in từng test đỏ
bash harness/tools/lt.sh HudTests                                      # trong Editor đang mở
bash harness/tools/lt.sh Clip18 playmode explicit                      # test [Explicit], ví dụ quay clip
```

- `ut.sh` đọc đường dẫn Unity từ `config.json`, hoặc từ biến `UNITY_EXE`. Có `"unity_headless": true` (hoặc `UNITY_HEADLESS=1`) thì Editor được mở lại không cửa sổ.
- Cả hai chờ RAM trống trước khi chạy (`ram_guard.sh`: 16 GB cho batch, 12 GB cho Editor đang mở; `UT_NEED_GB`, `LT_NEED_GB` đổi, `RAM_GUARD=0` bỏ qua). Không đủ thì thoát mã 3 và in các process tốn RAM nhất. Nó không tắt process nào.
- `lt.sh` gặp hộp thoại "Scene(s) Have Been Modified" của scene test tạm thì bấm "Don't Save" (`dismiss_dialog.ps1`). Scene thật đang sửa dở thì không bấm, chỉ báo.
- `lt.sh` thấy test runner văng lỗi trong Editor.log (compile giữa lượt chạy) hoặc log đứng yên `LT_STALL` giây (mặc định 900) thì huỷ lượt, thoát mã 4. Trước đây nó chờ tới cả giờ.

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
| Máy đơ khi chạy test | hai Editor cùng lúc cộng test mạng hết RAM | `ram_guard.sh` chờ RAM; đừng mở hai Editor |
| `lt.sh` đứng mãi, Editor không trả lời | hộp thoại lưu scene đang chờ | `dismiss_dialog.ps1` (tự gọi); scene thật thì tự trả lời |
| `lt.sh` báo "running" cả giờ | sửa script giữa lượt chạy, domain reload làm chết lượt | không sửa gì khi test chạy; `lt.sh` giờ tự huỷ, mã 4 |
| `bootstrap` văng lỗi ở project chỉ có Unity | bản cũ luôn kiểm .NET và SpacetimeDB | đã sửa: chỉ kiểm khi config có `spacetime` |
