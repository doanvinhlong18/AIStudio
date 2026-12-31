# Bàn biên kịch

Mở **Biên kịch** ở thanh điều hướng chính hoặc [đường dẫn local](http://127.0.0.1:3100/?view=writing). Màn này dành cho việc viết trước khi tạo hình và làm video; không yêu cầu đã duyệt giọng hay bộ nhân vật.

1. Nhập ý tưởng, chọn người dẫn xen thoại (đề xuất), lời kể hoặc đối thoại và thời lượng mục tiêu, bấm **Mở bản thảo**. Chưa gọi AI, TTS hay tạo ảnh.
2. Viết tên, câu chuyện trong một câu, mạch truyện và kết thúc. Khai báo tên vai, ngoại hình/tính cách/mong muốn, địa điểm và thời điểm. Đây là tên vai trong truyện, chưa gắn vào một mẫu hình cố định.
3. Dùng **Mạch cảnh** để thêm, xóa hoặc đổi thứ tự cảnh. Mỗi cảnh có mục đích, diễn biến hình ảnh và lời kể/lượt thoại riêng. Các cảnh cùng địa điểm dùng chung mã; đổi người nói không tự đổi nơi chốn. Cảnh chuyển nơi có nhắc để người viết mô tả diễn biến.
4. Có thể nhờ Creative biên tập **toàn kịch bản** hoặc **chỉ cảnh đang chọn**. Bản đang gõ được lưu trước khi xếp hàng. Phạm vi một cảnh không được đổi các cảnh khác, tên vai hay địa điểm. Hàng đợi SQLite/worker hiện có lưu yêu cầu qua lần đóng dashboard/khởi động lại; có tạm dừng, tiếp tục và thử lại. Chỉ dùng Codex, chưa tạo giọng/ảnh/video.
5. **Lưu bản thảo** tạo phiên bản mới. Nội dung chưa lưu còn được giữ trong localStorage của trình duyệt này. Refresh từ SSE không ghi đè chữ đang gõ; nếu bản máy chủ đã đổi, giao diện giữ bản cục bộ và yêu cầu tải lại thay vì tự ghi đè. Lịch sử tối đa 20 bản có thể lấy lại làm nội dung đang sửa rồi lưu thành bản mới. Có tải kịch bản Markdown để đọc/chia sẻ.
6. **Chốt & chuyển sản xuất** xác nhận nội dung và mở bản nháp sản xuất. Bấm **Làm bản nháp** ở màn Sáng tạo để bắt đầu thiết kế/duyệt dàn vai và giọng. Tên vai, địa điểm và nguyên văn lời đã chốt được chuyển vào Script; hệ thống không viết lại lời khi đo thời lượng. Nếu audio lệch mục tiêu, người dùng cần sửa và duyệt lời mới. Các điểm duyệt nhân vật/giọng, kịch bản đo bằng audio, hình mới và video vẫn còn.

Thời lượng trên bàn viết chỉ là ước tính theo số tiếng, không phải kết quả đo TTS. Kiểm tra trường trống/số người nói giúp phát hiện thiếu sót cấu trúc; không thay thế đọc duyệt nội dung, kiểm chứng truyện hoặc đánh giá chất lượng văn học. Bản sản xuất hiện hỗ trợ tối đa tám vai được thiết kế.

Tập có sẵn có thể **Đưa vào bàn viết** thành bản thảo riêng. Tập và video đã duyệt không bị sửa. Bản đã chuyển sản xuất là nguồn tham chiếu; muốn phát triển phiên bản khác dùng **Tạo bản thảo mới từ bản này**.

API: `POST /api/writing`, `PUT /api/writing/{id}`, `POST /api/writing/{id}/rewrite`, `POST /api/writing/{id}/promote`, `GET /api/writing/{id}/history`. Mọi sửa/lần duyệt cần `expected_revision`; tạo mới dùng `request_key`. Job `writing` dùng vai Creative và skill project-local `skills/screenplay/SKILL.md`; không tạo thêm agent hay sửa cấu hình Codex toàn cục.

## Lời dẫn xen đối thoại

Mỗi cảnh kết hợp có các đoạn nói được sắp theo thứ tự, chọn **Người dẫn truyện · ngoài hình** hoặc tên vai. Dùng lời dẫn để mở tình huống, giới thiệu người đến, nối nguyên nhân–kết quả và chuyển cảnh; nhân vật trực tiếp nói phần thoại. Nút **Thêm người dẫn truyện, giữ nguyên lời đã viết** chuyển bản cũ sang kiểu kết hợp mà không mất câu nào. Xem [hướng dẫn kể xen thoại và giọng dẫn](NARRATED_DIALOGUE.md).
