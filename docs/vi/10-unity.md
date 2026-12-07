# Dự án Unity (và SpacetimeDB)

Harness tách ra từ một game Unity VR có server SpacetimeDB, nên còn giữ các check cho Unity, .NET và SpacetimeDB. Dự án không dùng những thứ này thì bỏ qua trang này: mọi thứ ở các trang trước chạy được với `cmd`.

## Cài thêm

1. Chép các file trong `extras/unity/` vào `harness/tools/`: `ut.sh`, `lt.sh`, `lt_read.py`, `ram_guard.sh`, `dismiss_dialog.ps1`.
2. Muốn chạy test ngay trong Editor đang mở (nhanh hơn nhiều so với mở Unity batch mỗi lần): chép `extras/unity/HarnessTests.cs` vào một thư mục `Editor` của dự án, ví dụ `Assets/_Project/Editor/`. Lớp nằm trong namespace `HarnessKit.EditorTools`. Đổi namespace thì ghi tên đầy đủ vào `live_tests.runner`. Cách này cần Unity CLI và package Unity Pipeline trong dự án.
3. Thêm vào `config.json`:

```json
{
  "unity": "C:/Program Files/Unity/Hub/Editor/6000.3.10f1/Editor/Unity.exe",
  "unity_cli": "%LOCALAPPDATA%/Unity/bin/unity.exe",
  "unity_code": ["Assets/**/*.cs", "Assets/**/*.asmdef", "Packages/**/*.cs"],
  "gameplay_code": ["Assets/_Project/Game/**"],
  "regression": {"platform": "PlayMode", "assembly": "Game.Tests", "category": "!Playtest"},
  "test_sources": {"roots": ["Assets/_Project"], "ext": [".cs"]},
  "live_tests": {"categories": ["Network"], "assemblies": ["Game.Tests"], "runner": "HarnessKit.EditorTools.HarnessTests"},
  "task_tests_only": true,
  "scope_ignore": ["Assets/ThirdParty/**/*.mat"]
}
```

4. `run bootstrap`: có khoá `unity` thì harness kiểm thêm Unity.exe có tồn tại không và có Editor nào đang giữ dự án không. Có khoá `spacetime` thì kiểm thêm .NET SDK 10 và SpacetimeDB CLI. `--stage device` kiểm thiết bị Android nối qua adb và đang thức.
5. `run baseline`: chạy bộ test cũ (khoá `regression`), mọi test phải đạt, rồi ghi danh sách vào `harness/baseline/suite.json`. C-REGRESS so với danh sách này.

## Viết check

```python
from dsl import ut, et, dt, regress

ut("Game.Tests", "HudTests.ShowsHealth", "HudTests.HidesOnDeath")   # PlayMode, hai test cụ thể
ut("Game.Tests", "HudTests")                                         # mọi test của lớp HudTests
et("Game.Editor.Tests", "BuildTests.SceneListComplete")             # EditMode
ut("Game.Tests", category="Network")                                 # cả category
dt("Server.Tests", "LoginTests.WrongPasswordFails", server=True)     # dotnet test, cần server chạy
regress()                                                            # bộ test cũ không mất, không hỏng test nào
```

Cách harness đọc tên test:

- Tên khớp phần cuối của tên đầy đủ: `"HudTests.ShowsHealth"` khớp `Game.Tests.HudTests.ShowsHealth` và cả các biến thể có tham số.
- Tên lớp nghĩa là mọi test trong lớp. Một test của lớp đỏ là check đỏ.
- Tên khai mà không có trong kết quả, hoặc đỏ, thì check đỏ.
- Test khác cùng lần chạy mà đỏ: mặc định chỉ cảnh báo và ghi vào `harness/logs/other_red.md`. Đặt `"other_red": "fail"` để làm check đỏ.
- Test đang đỏ vì một task khác đã kẹt thì được ghi là "đỏ đã biết", không tính cho task đang chấm.
- Không khai tên nào (chỉ assembly hay category) thì mọi test chạy phải đạt.

Lưu ý khi viết test:

- Đừng gắn `[Explicit]` cho test mà task khai: Unity batch bỏ qua test đó.
- Task có file khớp `unity_code` thì tự có thêm C-COMPILE (biên dịch sạch). Khớp `gameplay_code` thì thêm C-REGRESS.
- Nhiều check cùng assembly và cùng bộ lọc trong một lần post chỉ chạy Unity một lần.

## Editor đang mở

Unity chỉ cho một tiến trình trên mỗi dự án.

- Check cần Unity batch mà Editor đang mở: harness đóng Editor bằng `unity_cli`, chạy, rồi mở lại. Không có `unity_cli` thì check lỗi (mã 2) và nhắc bạn đóng Editor. `"unity_headless": true` mở lại Editor không cửa sổ.
- Lượt chạy thuộc `live_tests` (theo category hoặc assembly) đi vào Editor đang mở qua `HarnessTests.cs`. Editor có cửa sổ nên đo khung hình và quay clip giống máy thật. `run post ID --batch` buộc chạy batch.
- Trong Editor đang mở, test category Network đỏ thì được chạy lại một lần riêng, khi số test đỏ không quá `live_retry_max` (mặc định 3). Kết quả ghi rõ "chạy lại mới đạt" và lưu vào `harness/logs/flaky.jsonl`.
- Unity treo sau khi đã ghi kết quả: file kết quả đứng yên `hang_after_results` giây (mặc định 90) thì harness tắt tiến trình đó.

## Khi bộ test lớn

Mỗi lần post phải đóng Editor, chạy cả assembly ở batch, rồi mở lại Editor, có thể mất cả chục phút. Một test đỏ sẵn ở chỗ khác cũng làm task không liên quan trượt. Cách đang dùng:

1. `"task_tests_only": true`: task thường chỉ chạy test nó khai, lọc bằng `-testFilter`. Cổng vẫn chạy cả bộ.
2. Khai tên lớp thay vì từng test khi muốn cả lớp.
3. Test đỏ ngoài tiêu chí chỉ cảnh báo, vào `other_red.md`. Dọn chúng bằng một task riêng.
4. Người điều phối tự chạy cả bộ sau mỗi 3 hoặc 4 task: `bash harness/tools/ut.sh PlayMode "Game.Tests"`.
5. Có `HarnessTests.cs` thì bật `"live_named": true` để test có tên chạy luôn trong Editor đang mở.
6. File Unity tự ghi lại khi mở dự án (material của pack cũ, settings) đưa vào `scope_ignore`.

C-REGRESS và cổng không đổi: test nào đỏ là đỏ.

## Công cụ chạy tay

```bash
bash harness/tools/ut.sh PlayMode "Game.Tests" "!Network;!Playtest"   # batch, in từng test đỏ kèm lời báo
bash harness/tools/lt.sh HudTests                                      # trong Editor đang mở
bash harness/tools/lt.sh Clip18 playmode explicit                      # test [Explicit], ví dụ quay clip
```

| Biến | Dùng cho | Nghĩa |
|---|---|---|
| `UNITY_EXE` | `ut.sh` | đường dẫn Unity.exe, thay cho khoá `unity` |
| `UNITY_HEADLESS=1` | `ut.sh` | mở lại Editor không cửa sổ |
| `UT_NEED_GB`, `LT_NEED_GB` | `ut.sh`, `lt.sh` | số GB RAM trống cần trước khi chạy (mặc định 16 và 12) |
| `RAM_GUARD=0` | cả hai | bỏ bước chờ RAM |
| `LT_STALL` | `lt.sh` | số giây Editor.log đứng yên thì coi lượt chạy là chết (mặc định 900) |
| `UNITY_EDITOR_LOG` | `lt.sh` | đường dẫn Editor.log nếu không ở chỗ mặc định |

- `ram_guard.sh` chờ tới khi đủ RAM trống. Hết giờ chờ mà vẫn thiếu thì thoát 3 và in các tiến trình tốn RAM nhất. Nó không tắt tiến trình nào.
- `lt.sh` gặp hộp thoại "Scene(s) Have Been Modified" của scene test tạm thì bấm "Don't Save". Scene thật đang sửa dở thì không bấm, chỉ báo để bạn tự trả lời.
- `lt.sh` thấy test runner văng lỗi trong Editor.log (thường do compile giữa lượt chạy) hoặc log đứng yên quá `LT_STALL` giây thì huỷ lượt, thoát 4.

## SpacetimeDB

Thêm các khoá `spacetime`, `server_uri`, `cli_server`, `database`, `module`, `server_data`, `server_code`, `bindings` (xem [Cấu hình](06-reference-config.md#khoá-của-unity-và-spacetimedb)). Sau đó:

- `run server start|status|publish`. `publish` xoá dữ liệu cũ trên server local rồi đăng module mới, sau đó nạp `seed_config`.
- Task có file khớp `server_code` thì thêm C-SERVER-BUILD (module build được) và C-BINDINGS (code client đã commit khớp code sinh từ module).
- Code sinh ra nằm ở `bindings.out`. Thêm thư mục đó vào `always_allowed`.

## Lỗi đã gặp

| Triệu chứng | Nguyên nhân | Cách tránh |
|---|---|---|
| Lần chạy Unity thứ hai thoát ngay, không có kết quả | một Editor khác đang giữ `Temp/UnityLockfile` | đóng Editor hoặc đặt `unity_cli` |
| Test đã khai mà báo "chưa có test" | test có `[Explicit]` | bỏ `[Explicit]` |
| Máy đơ khi chạy test | hai Editor cùng mở, cộng test mạng, hết RAM | để `ram_guard.sh` chờ; đừng mở hai Editor |
| `lt.sh` đứng mãi, Editor không trả lời | hộp thoại lưu scene đang chờ | `dismiss_dialog.ps1` (tự gọi); scene thật thì tự trả lời |
| `lt.sh` báo "running" rất lâu | sửa script giữa lượt chạy làm lượt đó chết | không sửa gì khi test đang chạy; `lt.sh` tự huỷ, thoát 4 |
| Script build đổi tên sản phẩm | PlayerSettings không được trả lại | trả lại trong `finally`. `ProjectSettings/**` ngoài phạm vi của mọi task không khai nó |
| Sinh lại code client đổi GUID của mọi file | xoá cả thư mục kèm `.meta` | sinh ra thư mục tạm rồi đồng bộ từng file |
