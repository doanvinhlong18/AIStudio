# Kể chuyện 2D

Mở **Công cụ chi tiết → Series & giọng kể → Hình ảnh & cách dựng**, bấm **Chọn mẫu Kể chuyện 2D**, chỉnh thời lượng rồi **Lưu cách dựng cho tập mới**. Mẫu dùng nét viền đen, màu phẳng, khung ngang 1920×1080 và diễn xuất tiết chế. Thời lượng mục tiêu từ 60 đến 1800 giây; mặc định của mẫu là 300 giây. Thời lượng thực được đo từ giọng đã tạo và phải nằm trong khoảng mục tiêu trước khi duyệt kịch bản.

Trong **Thư viện → Xưởng hình ảnh**, chọn **Hoạt hình 2D · viền đen, màu phẳng** để tạo nhân vật mới từ mô tả hoặc ảnh tải lên. Bối cảnh có thêm lựa chọn **Ngang 16:9**. Mẫu định hướng kỹ thuật vẽ, không sao chép nhân vật, nội dung hay âm nhạc của một video tham khảo. Các nhân vật cũ giữ đúng ngoại hình; chọn mẫu không tự vẽ lại thư viện.

Pipeline vẫn dùng Creative → Art → Production → Quality và các điểm duyệt hiện có. Với nhân vật thực sự nói trên hình, studio chuẩn bị hai ảnh miệng đóng/mở từ **đúng phiên bản tư thế** qua hàng đợi artwork. Ảnh mới hiện trong bộ hình của tập và cần bạn kiểm tra, duyệt trước khi dựng. Với lời kể ngoài hình, nhân vật hành động không tự đổi miệng. Có thể chọn **Nhân vật này dẫn chuyện trên hình** trong chỉnh sửa cảnh nếu muốn một nhân vật đọc lời kể. Mỗi cảnh chỉ có một nhân vật dẫn chuyện.

Renderer dùng vùng có tiếng đo từ file WAV để đổi ảnh miệng, đồng thời thêm cử động nhẹ của cả tư thế. Đây là hoạt hình 2D tiết chế: chưa có khớp miệng từng âm vị, chu kỳ bước chân hay khớp tay chuyển động độc lập. Biểu cảm/cử chỉ khác nhau cần các tư thế PNG riêng đã duyệt. Kiểm tra độ khớp thân, mặt và vị trí giữa hai ảnh miệng; yêu cầu tạo lại nếu chưa khớp. Lỗi tạo ảnh giữ nguyên các kết quả đã có; chỉ nút thử lại mới gửi lại yêu cầu thất bại.

Video ngang dùng nền phẳng. Snapshot bối cảnh nhiều lớp hiện có dùng tọa độ dọc; hệ thống báo cần chọn nền phẳng 16:9 thay vì kéo méo snapshot đã duyệt. Có thể bật/tắt phụ đề trong video; file SRT vẫn được xuất. Khung hình, nét vẽ, chế độ diễn xuất, phụ đề và khoảng thời lượng được lưu theo tập khi tạo; thay đổi series áp dụng cho tập mới. Tập cũ mặc định giữ khung dọc và tư thế tĩnh.

Các kiểm thử hàng đợi dùng ảnh fixture và HTTP giả lập, không gọi model hoặc duyệt dữ liệu thật. Dựng kỹ thuật qua Remotion xác minh kích thước và chuyển ảnh miệng, không thay thế việc duyệt mỹ thuật của một tập thật.

## Chia cảnh, duyệt clip rồi ghép

Tập mới mặc định bật **Xem và duyệt từng cảnh trước khi ghép video** trong thiết lập series. AI được hướng dẫn chia mỗi nhịp kể/động tác thành một cảnh khoảng 5–20 giây; video dài hỗ trợ tối đa 180 cảnh. Thời lượng thật của mỗi cảnh lấy từ giọng đã tạo, không cắt ngang câu để ép số giây.

Sau khi duyệt lời kể và hình ảnh, studio dựng clip MP4 riêng cho từng cảnh và dừng ở **Duyệt từng cảnh**. Clip hoàn tất hiện dần trong màn sáng tạo và màn chỉnh sửa tập. Bạn xem clip, mở lời nói/mô tả và bấm **Duyệt cảnh**. Có thể tải riêng clip hoặc bấm **Dựng lại cảnh**; sửa nội dung/ảnh/giọng trong chỉnh sửa tập sẽ dựng lại các phần bị ảnh hưởng. Các cảnh không đổi giữ clip và trạng thái duyệt khi nội dung, khung hình, phụ đề và file video còn khớp.

Chỉ khi tất cả cảnh đã duyệt, nút **Ghép … cảnh thành video** mới cho chạy. Ghép theo thứ tự kịch bản, nối lại phụ đề, chuẩn hóa âm thanh rồi chạy QA và chờ duyệt video cuối như trước. Duyệt cảnh cuối không tự bắt đầu ghép. Thay đổi cảnh hủy duyệt cảnh đó và duyệt video cuối; các file đã có vẫn giữ để bảo toàn lịch sử. Dựng lại cảnh dùng Remotion với hình/giọng đã lưu; tạo mới hình hoặc sửa lời nói vẫn đi qua luồng tạo và duyệt tương ứng.

Clip được đưa vào hàng đợi R2 ngay khi tạo xong nếu đã bật tự lưu; không cần chờ ghép tập. Ứng dụng vẫn xem clip local, R2 tiếp tục đồng bộ nền theo cấu hình hiện có. Tập cũ giữ luồng tự ghép trước đây; cờ duyệt cảnh được lưu khi tạo tập. Kiểm tra kỹ thuật có thể chạy `.venv/Scripts/python.exe scripts/verify_scene_review.py`; fixture và phê duyệt giả lập nằm trong `.runtime`, không phải nghiệm thu ảnh hay tập sản xuất.
