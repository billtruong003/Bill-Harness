# Bill Harness là gì

Bill Harness là một thư mục `harness/` bạn chép vào repo git. Nó giữ danh sách việc của dự án, chia thành từng task, và mỗi task có sẵn cách kiểm tra xem việc đã xong chưa. Người làm task có thể là bạn, đồng nghiệp, hay một agent AI như Claude Code. Dù ai làm, harness mới là bên quyết định task đã xong: nó tự chạy các bước kiểm tra, ghi lại kết quả, rồi mới cho task vào trạng thái hoàn thành.

## Vấn đề nó giải quyết

Giao việc cho agent AI thì nhanh. Cái khó là biết việc đã xong thật chưa. Harness được tách ra từ một dự án game Unity, nơi những chuyện dưới đây xảy ra nhiều lần:

| Chuyện hay gặp | Harness xử lý thế nào |
|---|---|
| Agent báo "xong rồi, test qua hết" trong khi chưa chạy test, hoặc test đó không tồn tại | Harness tự chạy lệnh kiểm tra và đọc kết quả. Lời báo của agent không được tính. Check có thể đòi output phải có đúng tên test. |
| Sửa một tính năng, agent tiện tay sửa thêm vài file không liên quan | Mỗi task khai trước những file nó được đụng. Đổi file ngoài danh sách thì task đỏ. |
| Agent tự sửa tiêu chí, hoặc tự ghi là "đã duyệt" | Dữ liệu task và file duyệt nằm ngoài phạm vi của mọi task. File duyệt chỉ được tính khi commit không mang dòng đồng tác giả của AI. |
| Sửa đi sửa lại mãi một chỗ | Đỏ 3 lần thì task bị khoá và phải ghi chẩn đoán. Chỉ người mới mở thêm lượt. |
| Làm xong task sau thì task trước hỏng | Lệnh `audit` chạy lại check của mọi task đã xong. Task cuối mỗi phase (gọi là cổng) chỉ qua khi cả phase vẫn xanh. |
| Có thứ máy không tự kiểm được, như câu chữ có dễ hiểu không, game chơi có đã tay không | Check kiểu "chờ người": task dừng ở trạng thái chờ cho tới khi người duyệt ghi nhận xét vào một file và tự commit. |

## Nó là gì, không là gì

Harness gồm vài script Python (chỉ dùng thư viện chuẩn) và vài file dữ liệu nằm ngay trong repo. Không có server, không có dịch vụ ngoài, không cần tài khoản. Trạng thái từng task nằm trong `harness/state.json`, lịch sử nằm trong git.

Harness không tự viết code — nó điều phối và kiểm chứng agent AI (`run autopilot` hỗ trợ Claude Code, Codex, Gemini CLI hoặc CLI tự cấu hình) kèm một **Adversarial Reviewer Agent** độc lập chấm diff, bộ nhớ Hybrid (`harness/memory/index.db`) chống quên khi compact, và sổ cách ly flaky test (`quarantine.json`). Harness không thay CI: nó chạy cục bộ trên máy bạn, trên một branch, lần lượt từng task. CI của bạn vẫn chạy như cũ.

Harness không ngăn được người cố tình lách. Nó dựa vào git, mà ai có quyền ghi vào repo cũng có thể sửa `state.json`, viết commit `harness:` hay tự commit file duyệt. Điều harness làm được là khiến những việc đó hiện rõ trong lịch sử git, thay vì lặng lẽ xảy ra. Trang [Khái niệm](05-core-concepts.md#harness-chặn-gì-và-không-chặn-gì) liệt kê cụ thể cái gì được code chặn, cái gì chỉ là quy ước.

## Khi nào nên dùng

Nên dùng khi:

- Bạn giao nhiều task cho agent AI và cần biết chắc task nào đã xong.
- Dự án có nhiều phần phụ thuộc nhau, cần làm theo thứ tự và không giẫm lên nhau.
- Có một người nghiệm thu (bạn, trưởng nhóm, khách hàng) và người đó chỉ muốn xem phần máy không tự kiểm được.

Không đáng dùng khi:

- Việc nhỏ, làm một lần, bạn tự làm và tự kiểm.
- Không nghĩ ra cách kiểm nào cho việc đó. Harness chỉ chặt bằng các check bạn viết.
- Nhóm làm song song trên nhiều branch rồi gộp bằng pull request. Harness giả định mọi task chạy trên cùng một branch và được tích hợp lần lượt.

## Cần gì để chạy

- Git và Python 3.9 trở lên.
- Windows: PowerShell 5.1 và Git Bash (có sẵn trong Git for Windows). macOS hoặc Linux: `sh` và `bash`.
- Thông báo của harness hiện in bằng tiếng Việt.

Tiếp theo: [Cách hoạt động](02-how-it-works.md).
