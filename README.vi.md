# Bill Harness

[English](README.md) · Tài liệu: https://billtruong003.github.io/Bill-Harness/

Bill Harness là thư mục `harness/` bạn chép vào repo git để cho AI agent (Claude Code, Codex, Gemini CLI, hoặc CLI tự cấu hình) **chạy dự án xuyên đêm nhiều giờ không cần người canh** mà vẫn giữ chất lượng đầu ra ngang hoặc hơn có người kèm.

## Bill Harness v2 giải quyết những gì

| Vấn đề khi thả AI chạy dài | Cách Bill Harness v2 chặn |
|---|---|
| Agent báo "xong" dù chưa chạy test, hoặc sửa thêm code sau khi xanh | Harness tự chạy check và **khoá `tree_sha`** lúc `post`. `integrate`/`finish` từ chối nếu cây file thay đổi sau khi xanh. |
| Agent lách test (hardcode giá trị trả về, mock giả, viết hàng trăm dòng test rác) | **Adversarial Reviewer Agent** đọc `git diff base..HEAD` trên phiên độc lập và reject ngay nếu phát hiện xanh giả hoặc vượt Test Budget. |
| Agent quên kiến trúc, tự bịa tên file/hàm sau khi compact | **Hybrid Memory (`harness/memory/index.db`)**: Pin Memory gọn (`core.md`) + SQLite FTS5 + Vector Embedding tùy chọn + tự động `superseded` thông tin cũ, khóa trần ~900 token/task. |
| Chạy lại vài nghìn test chậm và đốt token | **Fail-fast + Ratchet 3 tầng + cache `tree_sha`**: chạy `C-SCOPE`/`C-RESULT` trước (0.2s), tái sử dụng kết quả `post --dry` cho `post`, task thường chỉ chạy test nhanh, `audit` chạy theo group, `GATE` mới chạy full suite. |
| Chạy đêm bị chết ngay ở task đỏ đầu tiên hoặc test chập chờn | **Autopilot tự phục hồi**: tự retry kèm tóm tắt lỗi nén ≤ 30 dòng, tự backoff khi gặp 429, cách ly flaky test vào `quarantine.json`, rollback sạch task kẹt (lưu `failed.patch`) rồi **nhảy sang nhánh độc lập chạy tiếp**, xuất `MORNING_BRIEF.md`. |
| Agent đụng file cấm hoặc tự duyệt bài | `C-SCOPE` chặn cứng phạm vi (commit `harness:` chỉ miễn file trong `harness/`). Provenance đa-AI chặn file duyệt có trailer của bất kỳ AI nào. |

Không server ngoài, không tài khoản, không database nặng. Chỉ Python stdlib + Git + 1 file SQLite cục bộ (`harness/memory/index.db`), mở rộng dễ dàng qua hệ thống **Adapter** (`unity`, `spacetimedb`, `playwright`…).

## Thử trong 10 giây

Cần git và Python 3.9+.

```bash
git clone https://github.com/billtruong003/Bill-Harness.git
cd Bill-Harness
python examples/demo_autopilot.py
```

Script chạy mô phỏng trọn vòng Autopilot v2 trên repo tạm: `preflight` → Worker viết code hardcode lách test → Adversarial Reviewer bắt và reject → Worker sửa đúng → `finish` tích hợp → Hybrid Memory tự lưu tóm tắt & bài học → sinh `MORNING_BRIEF.md`.

Để thử quy trình chạy tay + duyệt cổng cổ điển (cần `pytest` và Git Bash trên Windows):

```bash
bash examples/demo.sh
```

## Quy trình chạy xuyên đêm

1. **Tối (Lên kế hoạch & soi plan):** Viết task ở `harness/tasks/*.py`, chạy `run preflight --phase P1` và `run init`.
2. **Đêm (Chạy tự động):** `run autopilot --phase P1 --budget 50 --runner claude` (hỗ trợ `claude`, `codex`, `gemini`, `custom`).
3. **Sáng (Duyệt 15 phút):** Mở `harness/MORNING_BRIEF.md`, duyệt nhanh bằng `run approve <ID>`, xem `DIAGNOSIS.md` + `failed.patch` nếu có task kẹt.

## Tài liệu

| Phần | Trang |
|---|---|
| Là gì, vì sao | [Bill Harness là gì](docs/vi/01-what-and-why.md) |
| Cách hoạt động | [Cách hoạt động](docs/vi/02-how-it-works.md) |
| Bắt đầu | [Bắt đầu nhanh](docs/vi/03-getting-started.md) |
| Hướng dẫn sử dụng | [Lên kế hoạch, viết task, giao việc, chấm, duyệt](docs/vi/04-user-guide.md) |
| Khái niệm | [Khái niệm cốt lõi](docs/vi/05-core-concepts.md) |
| Tra cứu | [Cấu hình](docs/vi/06-reference-config.md), [Bảng lệnh](docs/vi/07-reference-commands.md), [Check](docs/vi/08-reference-checks.md), [Mở rộng](docs/vi/09-extending.md), [Unity và SpacetimeDB](docs/vi/10-unity.md), [Sự cố](docs/vi/11-troubleshooting.md) |

## Kiểm chính harness

```bash
python -m unittest discover -s harness/tests -t harness -v
```

Chạy trọn bộ **144 test tự động** (unit, bảo mật, fail-fast/cache/quarantine, Hybrid Vector Memory, Adversarial Reviewer, Chaos Autopilot và các adapter Unity/SpacetimeDB/Playwright) trên repo git tạm.

## Thư mục

```text
README.md, README.vi.md       file này (EN / VI)
docs/                         trang tài liệu song ngữ (docs/en, docs/vi, index.html)
examples/demo_autopilot.py    demo 10 giây cho Autopilot v2 (mọi hệ điều hành)
examples/demo.sh              demo quy trình tay + cổng phase
extras/unity/                 script phụ trợ cho Unity
harness/                      thư mục chép vào repo dự án của bạn
  lib/                        lõi gọn + adapters/ (unity, spacetimedb, playwright)
  memory/core.md              Pin memory gọn (index.db tự tạo khi chạy)
  tests/                      144 test tự động
```
