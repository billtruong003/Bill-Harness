# Bill Harness

[English](README.md) · Tài liệu: https://billtruong003.github.io/Bill-Harness/

Bill Harness là một thư mục `harness/` bạn chép vào repo git. Nó giữ việc của dự án thành danh sách task, và mỗi task có sẵn lệnh kiểm tra xem việc đã xong chưa. Người làm có thể là bạn, đồng nghiệp hay một agent AI như Claude Code. Harness mới là bên quyết định: nó tự chạy check, ghi kết quả, rồi mới cho task vào trạng thái xong.

## Vì sao cần

Giao việc cho agent AI thì nhanh. Cái khó là biết việc đã xong thật chưa. Harness tách ra từ một dự án game Unity, nơi những chuyện dưới đây xảy ra nhiều lần:

| Chuyện hay gặp | Harness xử lý thế nào |
|---|---|
| Agent báo "xong rồi, test qua hết" trong khi chưa chạy test, hoặc test đó không tồn tại | Harness tự chạy lệnh kiểm tra và đọc kết quả. Lời báo của agent không được tính. Check có thể đòi output phải có đúng tên test. |
| Agent tiện tay sửa thêm vài file không liên quan | Mỗi task khai trước những file nó được đụng. Đổi file ngoài danh sách thì task đỏ. |
| Agent tự sửa tiêu chí, hoặc tự ghi là "đã duyệt" | Dữ liệu task và file duyệt nằm ngoài phạm vi của mọi task. File duyệt chỉ được tính khi commit không mang dòng đồng tác giả của AI. |
| Sửa đi sửa lại mãi một chỗ | Đỏ 3 lần thì task bị khoá và phải ghi chẩn đoán. Chỉ người mới mở thêm lượt. |
| Làm xong task sau thì task trước hỏng | `audit` chạy lại check của mọi task đã xong. Task cuối mỗi phase (cổng) chỉ qua khi cả phase vẫn xanh. |
| Có thứ chỉ người mới đánh giá được (câu chữ có dễ hiểu không, game chơi có đã tay không) | Check kiểu "chờ người": task dừng lại tới khi người duyệt ghi nhận xét vào một file và tự commit. |

Không server, không tài khoản, không dịch vụ ngoài. Chỉ vài script Python (thư viện chuẩn) và file dữ liệu nằm ngay trong repo, lịch sử nằm trong git.

## Thử trong hai phút

Cần git, Python 3.9+ và pytest (`pip install pytest`). Trên Windows, chạy trong Git Bash.

```bash
git clone https://github.com/billtruong003/Bill-Harness.git
cd Bill-Harness
bash examples/demo.sh
```

Script tạo một repo tạm, chép harness vào và chạy trọn một phase nhỏ: một hàm có test, một tài liệu cần người duyệt, rồi cổng phase. Dọc đường nó cố tình phạm vài luật (thiếu file kết quả, sửa file ngoài phạm vi, file duyệt do AI commit, tích hợp cổng khi chưa duyệt) để bạn thấy harness bắt chúng.

## Gắn vào dự án của bạn

1. Chép `harness/` vào gốc repo.
2. Sửa `harness/config.json` (tên dự án, người duyệt, lệnh test).
3. Đổi tên `harness/tasks/10_example.py` và viết phase đầu tiên vào đó.
4. `run validate`, `run init`, commit, rồi `run start <ID>`.

Hướng dẫn đầy đủ với một dự án ví dụ nằm ở [Bắt đầu nhanh](docs/vi/03-getting-started.md).

## Tài liệu

| Phần | Trang |
|---|---|
| Là gì, vì sao | [Bill Harness là gì](docs/vi/01-what-and-why.md) |
| Cách hoạt động | [Cách hoạt động](docs/vi/02-how-it-works.md) |
| Bắt đầu | [Bắt đầu nhanh](docs/vi/03-getting-started.md) |
| Hướng dẫn sử dụng | [Lên kế hoạch, viết task, giao việc, chấm, duyệt](docs/vi/04-user-guide.md) |
| Khái niệm | [Khái niệm cốt lõi](docs/vi/05-core-concepts.md) |
| Tra cứu | [Cấu hình](docs/vi/06-reference-config.md), [Bảng lệnh](docs/vi/07-reference-commands.md), [Check](docs/vi/08-reference-checks.md), [Mở rộng](docs/vi/09-extending.md), [Unity và SpacetimeDB](docs/vi/10-unity.md), [Sự cố](docs/vi/11-troubleshooting.md) |

## Cần gì

- Git và Python 3.9+.
- Windows: PowerShell 5.1 và Git Bash (có sẵn trong Git for Windows). macOS hoặc Linux: `sh` và `bash`.
- Một branch, các task tích hợp lần lượt. Harness không dành cho kiểu làm song song nhiều branch rồi gộp bằng pull request.

## Kiểm chính harness

```powershell
powershell -File harness/test.ps1
```

Chạy 105 test của harness trên các repo git tạm. Không cần Unity hay server.

## Thư mục

```
README.md, README.vi.md   file này, bản tiếng Anh và tiếng Việt
docs/                     trang tài liệu (docs/en, docs/vi, index.html)
examples/demo.sh          chạy thử trọn vòng trên repo tạm
extras/unity/             phần thêm cho Unity (chạy test batch, chạy trong Editor đang mở)
harness/                  thư mục chép vào repo của bạn (tên phải đúng là "harness")
```
