# Dàn nhân vật theo truyện

Chọn **Thiết lập → Hình ảnh & cách dựng → Dàn nhân vật → Thiết kế theo truyện**. Mẫu **Kể chuyện 2D** bật chế độ này cùng nét đen/màu phẳng, khung ngang và diễn xuất nhẹ. Các tập đã có giữ nguyên snapshot hình và giọng.

Luồng mới: ý tưởng → Creative lập thế giới và hồ sơ từng vai → hàng đợi Artwork tạo hình còn thiếu → Quality xem ảnh thật và kiểm tra từng yêu cầu → người dùng xem hình/nghe giọng rồi chọn cả bộ → Creative viết và đo lời kể → duyệt kịch bản → chuẩn bị nền/đạo cụ → storyboard và tư thế → duyệt hình mới → dựng/duyệt cảnh → QA và duyệt video.

Mỗi hồ sơ có thời kỳ, vùng bối cảnh, tuổi/dáng/khuôn mặt/tóc, trang phục và yêu cầu nhìn thấy được. Thư viện có thể tái sử dụng nhân vật đã duyệt khi hồ sơ và phong cách khớp đầy đủ. Nhân vật hiện đại chưa có hồ sơ không được tự gán làm vua/tiều phu hay vai cổ tích. Thế giới cổ tích không nêu triều đại được ghi là cách điệu, không phải bằng chứng tái dựng lịch sử.

`cast_mode=library` giữ dàn cố định xuyên series. `cast_mode=story` dùng dàn theo từng truyện. Tài nguyên mới có ID riêng; không đổi tên, sửa ảnh hay thay giọng của dàn cũ. Script phải trả đúng các tên và ID/version đã duyệt, có kiểm tra bằng schema và backend. Storyboard nhận cùng world/palette; tối đa bốn người hiện hình và hai người nói trong một cảnh.

Đối thoại dùng preset từ danh mục VieNeu đã ghim phiên bản hoặc đề xuất từ giọng nguồn đã duyệt. Mỗi nhân vật mới có mẫu nghe riêng và trạng thái chưa duyệt. Chọn cả bộ sau khi nghe sẽ khóa đúng phiên bản cho tập; không tự đổi giọng của nhân vật tái sử dụng. Mẫu giọng thay đổi làm snapshot duyệt hết hiệu lực.

Mỗi vai lỗi hình được sửa tối đa hai lượt, chỉ tạo lại vai đó. Kế hoạch, job ảnh, QA và các vai đạt lưu trong SQLite. Khởi động lại tiếp tục từ kết quả đã lưu; tạm dừng hoặc thay revision ngăn gắn kết quả cũ vào tập. Nếu hết lượt hoặc lỗi engine, thông báo nêu vai còn lỗi. Thử lại mở lượt mới cho phần chưa đạt, giữ các vai đã xong.

Trong truyện cũ, nút **Thiết kế lại dàn vai theo bối cảnh truyện** giữ tên vai/lời kể và tạo revision mới. Nếu đang sản xuất cần tạm dừng trước. Dàn mới chờ duyệt; sau đó ID người nói được gắn lại theo đúng tên vai, audio và các bước hình ảnh được làm lại. Các file lịch sử không bị ghi đè.

Tư thế/biểu cảm thiếu dùng hàng đợi tạo ảnh với đúng ảnh chuẩn làm tham chiếu. Ảnh mới và cặp miệng nói/nghỉ chờ duyệt. Renderer dùng hoạt động tiếng nói thực tế để chuyển miệng; chưa phải khớp âm vị hoặc hoạt hình khớp tay/chân.

## Kiểm tra

`pytest tests/test_story_preparation.py` kiểm tra hồ sơ, ảnh mới, chọn lại vai cũ, giới hạn tự sửa, chạy tiếp, snapshot giọng và duyệt nguyên bộ bằng tài nguyên giả trong thư mục tạm. Không dùng kết quả kiểm thử làm chứng cứ chất lượng hình thật.

`python scripts/story_pilot.py` gọi model thật qua engine đang cấu hình để tạo đoạn minh họa gốc ba vai, hai nền, thoại và chuyển động. Chạy trong `.runtime/story-pilot`, tái sử dụng job đã lưu, không đặt duyệt sản xuất. File có nhãn **BẢN MẪU · CHƯA DUYỆT** và metadata `human_approved=false`; không nhạc. Lệnh này dùng quota tạo ảnh/Codex, không chạy trong setup hoặc CI.

Khi mẫu đạt kiểm tra file media, các ảnh và mẫu giọng được đưa vào một tập chờ duyệt riêng trong dashboard; trạng thái vẫn chưa duyệt. Video mẫu xuất hiện cạnh bước chọn dàn vai và không được tự công nhận là video hoàn tất hay đưa vào kho R2 thành phẩm. Tài nguyên và tập có sẵn không bị thay thế.
