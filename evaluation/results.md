# Kết quả đánh giá

Chạy lúc 2026-12-03 18:09 UTC. Model trả lời: `gemini-3.5-flash-lite`, model embedding: `gemini-embedding-001`.
Tài liệu (3 file, tổng 25 đoạn, cùng nằm trong một chỉ mục FAISS): `python_co_ban.pdf` (4 trang, 4 đoạn), `sql_co_ban.pdf` (6 trang, 12 đoạn), `mang_may_tinh.pdf` (6 trang, 9 đoạn).
`python_co_ban.pdf` là tài liệu mẫu ban đầu; `sql_co_ban.pdf` và `mang_may_tinh.pdf` soạn với trợ giúp của AI cho bộ đánh giá, tác giả kiểm tra lại (nguồn HTML trong `evaluation/sources/`).
Tạo lại file này bằng `python -m evaluation.run_eval`. Kết quả có thể khác nhau giữa các lần chạy vì LLM không cố định.

## Tóm tắt

| Chỉ số | Kết quả |
|---|---|
| Tìm kiếm: đoạn đúng tài liệu và trang đứng đầu (hit@1) | 39/40 (98%) |
| Tìm kiếm: đoạn đúng tài liệu và trang trong top 3 (hit@3) | 40/40 (100%) |
| Câu hỏi có trong tài liệu: hệ thống có trả lời | 40/40 (100%) |
| Câu trả lời chứa đủ từ khóa mong đợi | 39/40 (98%) |
| Câu trả lời trích đúng tài liệu và trang | 40/40 (100%) |
| Câu hỏi ngoài tài liệu: hệ thống từ chối | 10/10 (100%) |
| Quiz: câu hợp lệ / câu yêu cầu | 24/24 (100%) |
| Quiz: câu có nguồn đúng tài liệu và trang của chủ đề | 24/24 (100%) |

### Theo từng tài liệu

| Tài liệu | hit@1 | hit@3 | Đủ từ khóa | Trích đúng trang |
|---|---|---|---|---|
| python_co_ban.pdf | 15/16 (94%) | 16/16 (100%) | 15/16 (94%) | 16/16 (100%) |
| sql_co_ban.pdf | 12/12 (100%) | 12/12 (100%) | 12/12 (100%) | 12/12 (100%) |
| mang_may_tinh.pdf | 12/12 (100%) | 12/12 (100%) | 12/12 (100%) | 12/12 (100%) |

## Cách đo

- **Tìm kiếm**: mỗi câu hỏi có một tài liệu và trang chứa đáp án. Cả 3 tài liệu nằm chung một chỉ mục, nên hệ thống phải chọn đúng tài liệu (một số từ trùng giữa các tài liệu, ví dụ "khóa" trong SQL và trong dictionary Python).
- **Từ khóa**: câu trả lời (chữ thường) phải chứa mọi từ khóa trong `dataset.json`. Đây là phép đo thô, không chứng minh câu trả lời đúng hoàn toàn.
- **Trích nguồn**: tài liệu và trang mong đợi phải nằm trong các nguồn câu trả lời trích dẫn.
- **Ngoài tài liệu**: câu hỏi không có trong tài liệu, gồm cả câu gần chủ đề (ví dụ FULL OUTER JOIN, 3NF, cổng FTP khi tài liệu không nói tới). Hệ thống phải trả lời là không đủ thông tin.
- **Quiz**: mỗi chủ đề ứng với một trang. Đếm câu qua được bước kiểm tra và câu có đoạn nguồn thuộc đúng tài liệu, đúng trang. Tính đúng đắn của đáp án quiz chưa được đo tự động, cần đọc bảng bên dưới.
- Câu bị lỗi API (Google quá tải) sau 3 lần thử không được tính vào tỷ lệ và được liệt kê ở cuối.

Giới hạn: tài liệu vẫn ngắn (mỗi trang khoảng 1.000 ký tự) và câu hỏi soạn với trợ giúp của AI (tác giả kiểm tra lại), nên số liệu này chưa đại diện cho giáo trình dài hay câu hỏi tự do của người học.

## Chi tiết hỏi đáp

| Tài liệu | Câu hỏi | Trang đúng | Đoạn tìm được (top 3) | Từ khóa | Trích nguồn | Câu trả lời |
|---|---|---|---|---|---|---|
| python_co_ban.pdf | Hàm nào cho biết kiểu của một giá trị trong Python? | 1 | python_co_ban tr.1, python_co_ban tr.2, python_co_ban tr.4 | ✅ | ✅ | Hàm `type()` cho biết kiểu của một giá trị trong Python [1]. |
| python_co_ban.pdf | List trong Python được viết trong loại ngoặc nào? | 1 | python_co_ban tr.1, python_co_ban tr.3, python_co_ban tr.2 | ✅ | ✅ | List trong Python được viết trong ngoặc vuông [1]. |
| python_co_ban.pdf | Dictionary trong Python được viết trong loại ngoặc nào? | 1 | python_co_ban tr.1, python_co_ban tr.3, python_co_ban tr.2 | ✅ | ✅ | Dictionary trong Python được viết trong ngoặc nhọn [1]. |
| python_co_ban.pdf | Kiểu bool có những giá trị nào? | 1 | python_co_ban tr.1, python_co_ban tr.2, sql_co_ban tr.3 | ✅ | ✅ | Kiểu dữ liệu logic (bool) chỉ có hai giá trị là True và False [1]. |
| python_co_ban.pdf | Python dùng những từ khóa nào cho cấu trúc điều kiện? | 2 | python_co_ban tr.2, python_co_ban tr.3, python_co_ban tr.1 | ✅ | ✅ | Python dùng các từ khóa `if`, `elif` và `else` cho cấu trúc điều kiện [1]. |
| python_co_ban.pdf | Trong Python, khi so sánh bằng phải dùng ký hiệu gì? | 2 | python_co_ban tr.2, python_co_ban tr.1, python_co_ban tr.3 | ✅ | ✅ | Trong Python, khi so sánh bằng phải dùng hai dấu bằng (==) [1]. |
| python_co_ban.pdf | Nên dùng bao nhiêu dấu cách cho mỗi cấp thụt lề trong Python? | 2 | python_co_ban tr.2, python_co_ban tr.1, python_co_ban tr.4 | ✅ | ✅ | Quy ước phổ biến là dùng 4 dấu cách cho mỗi cấp thụt lề trong Python [1]. |
| python_co_ban.pdf | Thụt lề không nhất quán thì Python báo lỗi gì? | 2 | python_co_ban tr.2, python_co_ban tr.1, python_co_ban tr.3 | ✅ | ✅ | Python sẽ báo lỗi IndentationError [1]. |
| python_co_ban.pdf | range(5) tạo ra những số nào? | 3 | python_co_ban tr.3, python_co_ban tr.1, sql_co_ban tr.5 | ❌ | ✅ | range(5) tạo các số từ 0 đến [1]. |
| python_co_ban.pdf | Từ khóa continue trong vòng lặp làm gì? | 3 | python_co_ban tr.3, sql_co_ban tr.3, python_co_ban tr.4 | ✅ | ✅ | Từ khóa continue bỏ qua phần còn lại của lần lặp hiện tại và chuyển sang lần tiếp theo [1]. |
| python_co_ban.pdf | Phương thức nào lấy cả khóa và giá trị khi duyệt dictionary? | 3 | python_co_ban tr.3, python_co_ban tr.1, python_co_ban tr.4 | ✅ | ✅ | Phương thức `items()` cho phép lấy cả khóa và giá trị khi duyệt dictionary [1]. |
| python_co_ban.pdf | Vòng lặp while lặp lại khi nào? | 3 | python_co_ban tr.3, python_co_ban tr.4, python_co_ban tr.2 | ✅ | ✅ | Vòng lặp while lặp lại chừng nào điều kiện còn đúng [1]. |
| python_co_ban.pdf | Hàm Python không có return trả về giá trị gì? | 4 | python_co_ban tr.4, python_co_ban tr.3, python_co_ban tr.1 | ✅ | ✅ | Hàm không có return sẽ trả về giá trị đặc biệt None [1]. |
| python_co_ban.pdf | Dùng từ khóa nào để định nghĩa hàm trong Python? | 4 | python_co_ban tr.4, python_co_ban tr.1, python_co_ban tr.2 | ✅ | ✅ | Để định nghĩa hàm trong Python, bạn dùng từ khóa `def` [1]. |
| python_co_ban.pdf | Gọi luy_thua(5) thì kết quả là bao nhiêu? | 4 | sql_co_ban tr.5, python_co_ban tr.4, python_co_ban tr.3 | ✅ | ✅ | Khi gọi `luy_thua(5)`, kết quả là 25 [2]. |
| python_co_ban.pdf | Biến tạo bên trong hàm được gọi là gì? | 4 | python_co_ban tr.4, python_co_ban tr.1, sql_co_ban tr.5 | ✅ | ✅ | Biến được tạo bên trong hàm được gọi là biến cục bộ [1]. |
| sql_co_ban.pdf | SQLite lưu toàn bộ cơ sở dữ liệu ở đâu? | 1 | sql_co_ban tr.1, sql_co_ban tr.1, sql_co_ban tr.4 | ✅ | ✅ | SQLite lưu toàn bộ cơ sở dữ liệu trong một file duy nhất trên máy [1]. |
| sql_co_ban.pdf | Trong mô hình quan hệ, mỗi hàng của bảng còn được gọi là gì? | 1 | sql_co_ban tr.1, sql_co_ban tr.2, sql_co_ban tr.2 | ✅ | ✅ | Trong mô hình quan hệ, mỗi hàng của bảng còn được gọi là bản ghi [1]. |
| sql_co_ban.pdf | Khóa chính trong cơ sở dữ liệu phải thỏa mãn những điều kiện gì? | 2 | sql_co_ban tr.2, sql_co_ban tr.6, sql_co_ban tr.1 | ✅ | ✅ | Khóa chính (primary key) phải thỏa mãn các điều kiện sau: - Dùng để xác định duy nhất mỗi hàng trong bảng [1]. - Giá trị không được trùng nhau giữa hai hàng [1]. - Không được để trống (NULL) [1]. |
| sql_co_ban.pdf | Quan hệ nhiều-nhiều giữa hai bảng cần thêm gì? | 2 | sql_co_ban tr.2, sql_co_ban tr.2, sql_co_ban tr.6 | ✅ | ✅ | Quan hệ nhiều-nhiều cần thêm một bảng trung gian chứa hai khóa ngoại [1][2]. |
| sql_co_ban.pdf | Trong toán tử LIKE, ký tự % có ý nghĩa gì? | 3 | sql_co_ban tr.3, sql_co_ban tr.3, sql_co_ban tr.5 | ✅ | ✅ | Trong toán tử LIKE, ký tự % thay cho một chuỗi bất kỳ (kể cả rỗng) [1]. |
| sql_co_ban.pdf | Muốn sắp xếp kết quả truy vấn giảm dần thì dùng từ khóa nào? | 3 | sql_co_ban tr.3, sql_co_ban tr.5, sql_co_ban tr.5 | ✅ | ✅ | Muốn sắp xếp kết quả giảm dần thì dùng từ khóa DESC [1]. |
| sql_co_ban.pdf | Điều gì xảy ra nếu chạy lệnh UPDATE mà quên mệnh đề WHERE? | 4 | sql_co_ban tr.4, sql_co_ban tr.1, sql_co_ban tr.3 | ✅ | ✅ | Nếu quên mệnh đề WHERE, lệnh UPDATE sẽ sửa tất cả các hàng trong bảng [1]. |
| sql_co_ban.pdf | Lệnh nào hủy bỏ các thay đổi chưa được xác nhận của một giao dịch? | 4 | sql_co_ban tr.4, sql_co_ban tr.4, sql_co_ban tr.3 | ✅ | ✅ | Lệnh ROLLBACK hủy bỏ các thay đổi chưa được xác nhận của một giao dịch [1][2]. |
| sql_co_ban.pdf | COUNT(*) khác COUNT(tên_cột) như thế nào? | 5 | sql_co_ban tr.5, sql_co_ban tr.3, sql_co_ban tr.3 | ✅ | ✅ | - `COUNT(*)` đếm tất cả các hàng [1]. - `COUNT(tên_cột)` chỉ đếm những hàng mà cột đó không phải NULL [1]. |
| sql_co_ban.pdf | HAVING khác WHERE ở điểm nào? | 5 | sql_co_ban tr.5, sql_co_ban tr.5, sql_co_ban tr.3 | ✅ | ✅ | Sự khác nhau giữa HAVING và WHERE là: - WHERE lọc từng hàng trước khi gộp nhóm [1][2]. - HAVING lọc các nhóm sau khi gộp [1][2]. - Không thể dùng hàm gộp trong WHERE, nhưng có thể dùng trong HAVING [1][2]. |
| sql_co_ban.pdf | LEFT JOIN xử lý thế nào với hàng của bảng trái không có hàng khớp? | 6 | sql_co_ban tr.6, sql_co_ban tr.3, sql_co_ban tr.3 | ✅ | ✅ | LEFT JOIN trả về toàn bộ hàng của bảng bên trái; với những hàng không có hàng khớp ở bảng bên phải, các cột của bảng phải sẽ nhận giá trị NULL [1]. |
| sql_co_ban.pdf | Nhược điểm của chỉ mục (index) trong cơ sở dữ liệu là gì? | 6 | sql_co_ban tr.6, sql_co_ban tr.1, sql_co_ban tr.3 | ✅ | ✅ | Nhược điểm của chỉ mục (index) là tốn thêm dung lượng lưu trữ và làm cho các thao tác thêm, sửa, xóa chậm hơn vì mỗi khi dữ liệu thay đổi thì chỉ mục cũng phải được cập nhật [1]. |
| mang_may_tinh.pdf | Băng thông của đường truyền mạng được đo bằng đơn vị gì? | 1 | mang_may_tinh tr.1, mang_may_tinh tr.1, mang_may_tinh tr.3 | ✅ | ✅ | Băng thông của đường truyền mạng được đo bằng bit trên giây (ví dụ 100 Mbps) [1][2]. |
| mang_may_tinh.pdf | Mô hình ngang hàng (peer-to-peer) khác mô hình khách – chủ thế nào? | 1 | mang_may_tinh tr.1, sql_co_ban tr.1, sql_co_ban tr.1 | ✅ | ✅ | Trong mô hình ngang hàng (peer-to-peer), các máy vừa đóng vai trò khách vừa đóng vai trò chủ [1]. Ngược lại, trong mô hình khách – chủ (client – server), máy khách gửi yêu cầu còn máy chủ xử lý yêu cầu và gửi lại kết quả [1]. |
| mang_may_tinh.pdf | Mô hình OSI có bao nhiêu tầng? | 2 | mang_may_tinh tr.2, mang_may_tinh tr.6, mang_may_tinh tr.3 | ✅ | ✅ | Mô hình OSI gồm 7 tầng [1]. |
| mang_may_tinh.pdf | Mô hình TCP/IP gồm những tầng nào? | 2 | mang_may_tinh tr.2, mang_may_tinh tr.4, mang_may_tinh tr.6 | ✅ | ✅ | Mô hình TCP/IP gồm 4 tầng: - Tầng liên kết (truy cập mạng) [1] - Tầng Internet [1] - Tầng giao vận [1] - Tầng ứng dụng [1] |
| mang_may_tinh.pdf | Địa chỉ IPv4 dài bao nhiêu bit? | 3 | mang_may_tinh tr.3, mang_may_tinh tr.3, mang_may_tinh tr.6 | ✅ | ✅ | Địa chỉ IPv4 dài 32 bit [1]. |
| mang_may_tinh.pdf | Một mạng /24 gán được cho bao nhiêu thiết bị? | 3 | mang_may_tinh tr.3, mang_may_tinh tr.3, mang_may_tinh tr.6 | ✅ | ✅ | Một mạng /24 gán được cho 254 thiết bị [1][2]. |
| mang_may_tinh.pdf | Quá trình bắt tay ba bước của TCP gồm những bước nào? | 4 | mang_may_tinh tr.4, mang_may_tinh tr.2, mang_may_tinh tr.5 | ✅ | ✅ | Quá trình bắt tay ba bước của TCP gồm: SYN, SYN-ACK và ACK [1]. |
| mang_may_tinh.pdf | Số cổng (port) có giá trị trong khoảng nào? | 4 | mang_may_tinh tr.4, mang_may_tinh tr.5, mang_may_tinh tr.3 | ✅ | ✅ | Số cổng (port) là một số 16 bit, có giá trị từ 0 đến 65535 [1]. |
| mang_may_tinh.pdf | HTTPS mặc định dùng cổng nào? | 5 | mang_may_tinh tr.5, mang_may_tinh tr.4, mang_may_tinh tr.6 | ✅ | ✅ | HTTPS mặc định dùng cổng 443 [1]. |
| mang_may_tinh.pdf | Mã trạng thái HTTP 404 có nghĩa là gì? | 5 | mang_may_tinh tr.5, mang_may_tinh tr.5, mang_may_tinh tr.3 | ✅ | ✅ | Mã trạng thái HTTP 404 nghĩa là không tìm thấy tài nguyên [1]. |
| mang_may_tinh.pdf | Switch chuyển dữ liệu dựa trên loại địa chỉ nào? | 6 | mang_may_tinh tr.6, mang_may_tinh tr.3, mang_may_tinh tr.2 | ✅ | ✅ | Switch chuyển dữ liệu dựa trên địa chỉ MAC [1]. |
| mang_may_tinh.pdf | NAT trên router gia đình dùng để làm gì? | 6 | mang_may_tinh tr.6, mang_may_tinh tr.3, mang_may_tinh tr.5 | ✅ | ✅ | Router gia đình thường dùng kỹ thuật NAT để nhiều thiết bị trong mạng nội bộ dùng chung một địa chỉ IP công cộng khi truy cập Internet [1]. |

## Câu hỏi ngoài tài liệu

| Câu hỏi | Kết quả |
|---|---|
| Thủ đô của nước Pháp là gì? | ✅ từ chối |
| Làm sao kết nối Python với cơ sở dữ liệu MySQL? | ✅ từ chối |
| Lớp (class) trong Python dùng để làm gì? | ✅ từ chối |
| Cách xử lý ngoại lệ bằng try except như thế nào? | ✅ từ chối |
| Python được phát hành lần đầu vào năm nào? | ✅ từ chối |
| FULL OUTER JOIN trong SQL trả về những hàng nào? | ✅ từ chối |
| Lệnh ALTER TABLE dùng để làm gì? | ✅ từ chối |
| Dạng chuẩn thứ ba (3NF) yêu cầu điều gì? | ✅ từ chối |
| Giao thức FTP mặc định dùng cổng nào? | ✅ từ chối |
| Chuẩn Wi-Fi 6 có tốc độ tối đa là bao nhiêu? | ✅ từ chối |

## Quiz đã sinh

| Chủ đề | Câu hỏi | Đáp án đúng | Trang nguồn | Đúng tài liệu và trang |
|---|---|---|---|---|
| Biến và kiểu dữ liệu | Điểm khác biệt cơ bản giữa cấu trúc dữ liệu List và Dictionary trong Python là gì? | List là danh sách có thứ tự và có thể thay đổi, trong khi Dictionary lưu các cặp khóa và giá trị. | 1 | ✅ |
| Biến và kiểu dữ liệu | Cách đặt tên biến nào sau đây tuân theo quy ước được đề cập trong tài liệu? | so_luong_sinh_vien | 1 | ✅ |
| Biến và kiểu dữ liệu | Kiểu dữ liệu và hàm nào dùng để kiểm tra kiểu của một giá trị trong Python? | Các kiểu cơ bản (int, float, str, bool) và hàm type() | 1 | ✅ |
| Biến và kiểu dữ liệu | Đặc điểm của Dictionary được mô tả như thế nào trong tài liệu? | Lưu cặp khóa và giá trị, viết trong ngoặc nhọn, truy cập giá trị thông qua khóa. | 1 | ✅ |
| Vòng lặp | Theo tài liệu, Python có mấy loại vòng lặp chính? | Hai loại chính là for và while | 3 | ✅ |
| Vòng lặp | Hàm range() khi được gọi với tham số range(5) sẽ tạo ra các số nào? | Các số từ 0 đến 4 | 3 | ✅ |
| Vòng lặp | Sự khác biệt giữa từ khóa break và continue trong vòng lặp là gì? | Break dừng vòng lặp ngay lập tức, còn continue bỏ qua phần còn lại của lần lặp hiện tại và chuyển sang lần tiếp theo | 3 | ✅ |
| Vòng lặp | Khi duyệt qua một dictionary trong vòng lặp, phương thức nào cho phép lấy cả khóa và giá trị? | items() | 3 | ✅ |
| Khóa chính và khóa ngoại | Khóa chính (primary key) trong bảng có đặc điểm nào sau đây? | Dùng để xác định duy nhất mỗi hàng trong bảng | 2 | ✅ |
| Khóa chính và khóa ngoại | Khóa tổ hợp là gì theo tài liệu? | Khóa chính gồm nhiều cột | 2 | ✅ |
| Khóa chính và khóa ngoại | Vai trò chính của khóa ngoại là gì? | Tham chiếu tới khóa chính của một bảng khác để liên kết hai bảng | 2 | ✅ |
| Khóa chính và khóa ngoại | Quan hệ giữa hai bảng nào được tài liệu nêu là phổ biến nhất? | Quan hệ một-nhiều | 2 | ✅ |
| Hàm gộp và GROUP BY | Sự khác biệt giữa COUNT(*) và COUNT(tên_cột) là gì? | COUNT(*) đếm tất cả các hàng, còn COUNT(tên_cột) chỉ đếm những hàng mà cột đó không phải NULL. | 5 | ✅ |
| Hàm gộp và GROUP BY | Điểm khác nhau quan trọng giữa mệnh đề WHERE và HAVING trong câu truy vấn là gì? | WHERE lọc từng hàng trước khi gộp nhóm, còn HAVING lọc các nhóm sau khi gộp. | 5 | ✅ |
| Hàm gộp và GROUP BY | Phát biểu nào sau đây chính xác về việc sử dụng hàm gộp trong WHERE và HAVING? | Không thể dùng hàm gộp trong WHERE, nhưng có thể dùng trong HAVING. | 5 | ✅ |
| Hàm gộp và GROUP BY | Thứ tự viết các mệnh đề GROUP BY, HAVING và ORDER BY trong một câu truy vấn chuẩn là gì? | GROUP BY, rồi đến HAVING, cuối cùng là ORDER BY. | 5 | ✅ |
| Địa chỉ IP và mặt nạ mạng con | Sự khác biệt cơ bản giữa địa chỉ IPv4 và IPv6 về độ dài và cách viết là gì? | IPv4 dài 32 bit viết bằng bốn số thập phân, IPv6 dài 128 bit viết bằng các nhóm số thập lục phân. | 3 | ✅ |
| Địa chỉ IP và mặt nạ mạng con | Tại sao một mạng con ký hiệu /24 với 256 địa chỉ tổng cộng nhưng chỉ có 254 địa chỉ gán được cho thiết bị? | Vì địa chỉ đầu tiên là địa chỉ mạng và địa chỉ cuối cùng là địa chỉ quảng bá (broadcast). | 3 | ✅ |
| Địa chỉ IP và mặt nạ mạng con | Mặt nạ mạng con (subnet mask) có vai trò như thế nào đối với một địa chỉ IP? | Cho biết phần nào của địa chỉ IP là phần mạng và phần nào là phần máy. | 3 | ✅ |
| Địa chỉ IP và mặt nạ mạng con | Giao thức DHCP có vai trò gì khi một thiết bị tham gia vào mạng? | Giúp cấp địa chỉ IP tự động để người dùng không phải tự cấu hình bằng tay. | 3 | ✅ |
| TCP, UDP và cổng | Điểm khác biệt chính giữa giao thức TCP và UDP là gì? | TCP là giao thức hướng kết nối có quá trình bắt tay ba bước, trong khi UDP là không kết nối. | 4 | ✅ |
| TCP, UDP và cổng | Tại sao giao thức UDP lại được ưu tiên sử dụng cho các ứng dụng như gọi video và game trực tuyến? | Vì UDP nhanh hơn, có độ trễ thấp hơn, phù hợp khi tốc độ quan trọng hơn việc mất vài gói tin. | 4 | ✅ |
| TCP, UDP và cổng | Cấu trúc nào sau đây định nghĩa một socket? | Một cặp gồm địa chỉ IP và số cổng. | 4 | ✅ |
| TCP, UDP và cổng | Khoảng giá trị nào của số cổng được gọi là cổng phổ biến dành cho các dịch vụ quen thuộc? | Từ 0 đến 1023 | 4 | ✅ |

Câu bị loại: không có.

Lỗi API không đo được: không có.

<!-- wiki-eval:start -->
## Bộ đánh giá Wikipedia: tài liệu dài, có bảng và hình

Tài liệu (cùng một chỉ mục FAISS): `he_mat_troi.pdf` (31 trang), `kinh_te_viet_nam.pdf` (20 trang), `khi_hau.pdf` (25 trang). Ghép từ Wikipedia tiếng Việt, nguồn và giấy phép trong [wiki/SOURCES.md](wiki/SOURCES.md). 100 câu hỏi trong [wiki/questions.json](wiki/questions.json), gắn nhãn loại câu. Số đoạn trong chỉ mục: Mốc: 394 đoạn; (a) Gemini đọc trang có bảng, hình: 460 đoạn.
Tạo lại bằng `python -m evaluation.run_wiki_eval <nhãn>`. Model trả lời: `gemini-3.5-flash-lite`, embedding: `gemini-embedding-001`, chấm điểm: `gemini-3.5-flash`.

Cách đo:
- **hit@3**: 3 đoạn tìm được đầu tiên có trang chứa đáp án (đúng tài liệu). Câu ghép 2 trang chỉ tính trúng khi có đủ cả hai trang. Không tính cho câu ngoài tài liệu.
- **Trả lời đúng**: Gemini chấm câu trả lời so với đáp án tham khảo (đủ ý chính, không sai số liệu). Câu ngoài tài liệu đúng khi hệ thống nói tài liệu không có thông tin. Kết quả có thể lệch vài câu giữa các lần chạy vì LLM không cố định.
- Từ bước (a), trang có hình lớn hoặc từ 4 dòng số liệu được `gemini-3.5-flash-lite` đọc từ ảnh trang (bảng thành markdown, mô tả hình), mỗi lần 3 trang. Cách hỏi được chọn bằng cách thử trên các trang không có câu hỏi về hình. Bản đọc được lưu lại, các bước sau dùng lại đúng bản đó.

### hit@3 theo loại câu

| Loại câu | Số câu | Mốc | (a) Gemini đọc trang có bảng, hình |
|---|---|---|---|
| Chữ thường | 30 | 29/30 (97%) | 29/30 (97%) |
| Cần đọc bảng | 20 | 20/20 (100%) | 20/20 (100%) |
| Cần đọc hình | 15 | 12/15 (80%) | 15/15 (100%) |
| Ghép 2 trang | 15 | 11/15 (73%) | 11/15 (73%) |
| **Tổng** | 80 | **72/80 (90%)** | **75/80 (94%)** |

### Tỷ lệ trả lời đúng theo loại câu

| Loại câu | Số câu | Mốc | (a) Gemini đọc trang có bảng, hình |
|---|---|---|---|
| Chữ thường | 30 | 30/30 (100%) | 30/30 (100%) |
| Cần đọc bảng | 20 | 19/20 (95%) | 20/20 (100%) |
| Cần đọc hình | 15 | 0/15 (0%) | 8/15 (53%) |
| Ghép 2 trang | 15 | 10/15 (67%) | 11/15 (73%) |
| Ngoài tài liệu | 20 | 20/20 (100%) | 20/20 (100%) |
| **Tổng** | 100 | **79/100 (79%)** | **89/100 (89%)** |

### Câu sai điển hình: Mốc (chạy lúc 2026-12-06 16:07 UTC)

| Loại | Câu hỏi | Đáp án | Hệ thống trả lời | 3 đoạn tìm được | Lý do chấm |
|---|---|---|---|---|---|
| Cần đọc bảng | Tàu Pioneer 11 tiếp cận Sao Mộc gần nhất vào ngày nào và ở khoảng cách bao nhiêu? | Ngày 4 tháng 12 năm 1974, ở khoảng cách 34.000 km. | Tàu Pioneer 11 bay qua Sao Mộc gần nhất vào ngày 4 tháng 4 năm 1974 ở khoảng cách 34.000 km [1]. | he_mat_troi.pdf tr.28, he_mat_troi.pdf tr.28, he_mat_troi.pdf tr.29 | Sai thời gian: câu trả lời nêu ngày 4 tháng 4 năm 1974 thay vì ngày 4 tháng 12 năm 1974. |
| Cần đọc hình | Theo biểu đồ tỷ lệ lạm phát của Việt Nam giai đoạn 1980–2010, năm nào lạm phát cao nhất và khoảng bao nhiêu phần trăm? | Năm 1986, khoảng 453,5%. | Lạm phát đầu những năm 80 là cao với 50%, đến năm 1985 là 587,2% [1]. Siêu lạm phát xuất hiện và kéo dài từ năm 1985 đến 1988 là từ 500% đến 800% [2]. | kinh_te_viet_nam.pdf tr.5, kinh_te_viet_nam.pdf tr.5, kinh_te_viet_nam.pdf tr.6 | Câu trả lời không chỉ ra đúng năm lạm phát cao nhất (1986) và con số tương ứng (khoảng 453,5%). |
| Cần đọc hình | Hình minh họa quỹ đạo các hành tinh trong hệ Mặt Trời (phần nói về quỹ đạo) được lấy từ công cụ nào của NASA? | Eyes on the Solar System của NASA. | Tài liệu đã tải không có đủ thông tin để trả lời câu hỏi này. | he_mat_troi.pdf tr.4, he_mat_troi.pdf tr.2, he_mat_troi.pdf tr.25 | Hệ thống trả lời là tài liệu không đủ thông tin. |
| Ghép 2 trang | Năm 2014 Việt Nam đứng thứ mấy về GDP theo IMF, và năm 2022 GDP danh nghĩa của Việt Nam xếp hạng mấy? | Năm 2014 đứng thứ 32; năm 2022 xếp hạng 36. | Dựa trên các tài liệu được cung cấp: - Năm 2014, Việt Nam đứng thứ 32 về xếp hạng GDP theo thống kê của IMF [2]. - Tài liệu không cung cấp thông tin về việc năm 2022 GDP danh nghĩa của Việt Nam xếp hạng mấy. | kinh_te_viet_nam.pdf tr.7, kinh_te_viet_nam.pdf tr.20, kinh_te_viet_nam.pdf tr.1 | Trả lời thiếu xếp hạng GDP năm 2022 (hạng 36) do bảo tài liệu không cung cấp. |
| Ghép 2 trang | Tàu Voyager 1 chụp ảnh Vết Đỏ Lớn vào ngày nào, và nó tiếp cận Sao Mộc gần nhất vào ngày nào? | Chụp Vết Đỏ Lớn ngày 25 tháng 2 năm 1979; tiếp cận gần nhất ngày 5 tháng 3 năm 1979 (349.000 km). | Tài liệu đã tải không có đủ thông tin để trả lời câu hỏi này. | he_mat_troi.pdf tr.20, he_mat_troi.pdf tr.28, he_mat_troi.pdf tr.28 | Hệ thống trả lời là tài liệu không đủ thông tin. |

Lỗi API không đo được: không có.

### Câu sai điển hình: (a) Gemini đọc trang có bảng, hình (chạy lúc 2026-12-06 17:06 UTC)

| Loại | Câu hỏi | Đáp án | Hệ thống trả lời | 3 đoạn tìm được | Lý do chấm |
|---|---|---|---|---|---|
| Cần đọc hình | Hình minh họa quỹ đạo các hành tinh trong hệ Mặt Trời (phần nói về quỹ đạo) được lấy từ công cụ nào của NASA? | Eyes on the Solar System của NASA. | Tài liệu đã tải không có đủ thông tin để trả lời câu hỏi này. | he_mat_troi.pdf tr.4, he_mat_troi.pdf tr.10, he_mat_troi.pdf tr.4 | Hệ thống trả lời là tài liệu không đủ thông tin. |
| Cần đọc hình | Trong biểu đồ khu vực ở được của các hành tinh, hành tinh nào của hệ Mặt Trời nằm ngoài khu vực ở được? | Sao Kim (Trái Đất và Sao Hỏa nằm trong khu vực ở được). | Tài liệu đã tải không có đủ thông tin để trả lời câu hỏi này. | he_mat_troi.pdf tr.12, he_mat_troi.pdf tr.12, he_mat_troi.pdf tr.10 | Hệ thống trả lời là tài liệu không đủ thông tin. |
| Ghép 2 trang | Tàu Voyager 1 chụp ảnh Vết Đỏ Lớn vào ngày nào, và nó tiếp cận Sao Mộc gần nhất vào ngày nào? | Chụp Vết Đỏ Lớn ngày 25 tháng 2 năm 1979; tiếp cận gần nhất ngày 5 tháng 3 năm 1979 (349.000 km). | Tài liệu đã tải không có đủ thông tin để trả lời câu hỏi này. | he_mat_troi.pdf tr.20, he_mat_troi.pdf tr.20, he_mat_troi.pdf tr.21 | Hệ thống trả lời là tài liệu không đủ thông tin. |
| Ghép 2 trang | Năm 2014 Việt Nam đứng thứ mấy về GDP theo IMF, và năm 2022 GDP danh nghĩa của Việt Nam xếp hạng mấy? | Năm 2014 đứng thứ 32; năm 2022 xếp hạng 36. | Tài liệu đã tải không có đủ thông tin để trả lời câu hỏi này. | kinh_te_viet_nam.pdf tr.7, kinh_te_viet_nam.pdf tr.20, kinh_te_viet_nam.pdf tr.1 | Hệ thống trả lời là tài liệu không đủ thông tin. |

Lỗi API không đo được: không có.
<!-- wiki-eval:end -->
