# Dàn nhân vật theo truyện

Chọn **Thiết lập → Hình ảnh & cách dựng → Dàn nhân vật → Thiết kế theo truyện**. Mẫu **Kể chuyện 2D** bật chế độ này cùng nét đen/màu phẳng, khung ngang và diễn xuất nhẹ. Các tập đã có giữ nguyên snapshot hình và giọng.

Luồng mới: ý tưởng → Creative lập thế giới và hồ sơ từng vai → hàng đợi Artwork tạo hình còn thiếu → Quality xem ảnh thật và kiểm tra từng yêu cầu → người dùng xem hình/nghe giọng rồi chọn cả bộ → Creative viết và đo lời kể → duyệt kịch bản → chuẩn bị nền/đạo cụ → storyboard và tư thế → duyệt hình mới → dựng/duyệt cảnh → QA và duyệt video.

Mỗi hồ sơ có thời kỳ, vùng bối cảnh, tuổi/dáng/khuôn mặt/tóc, trang phục và yêu cầu nhìn thấy được. Thư viện có thể tái sử dụng nhân vật đã duyệt khi hồ sơ và phong cách khớp đầy đủ. Nhân vật hiện đại chưa có hồ sơ không được tự gán làm vua/tiều phu hay vai cổ tích. Thế giới cổ tích không nêu triều đại được ghi là cách điệu, không phải bằng chứng tái dựng lịch sử.

`cast_mode=library` giữ dàn cố định xuyên series. `cast_mode=story` dùng dàn theo từng truyện. Tài nguyên mới có ID riêng; không đổi tên, sửa ảnh hay thay giọng của dàn cũ. Script phải trả đúng các tên và ID/version đã duyệt, có kiểm tra bằng schema và backend. Storyboard nhận cùng world/palette; tối đa bốn người hiện hình và hai người nói trong một cảnh.

Đối thoại dùng preset từ danh mục VieNeu đã ghim phiên bản hoặc đề xuất từ giọng nguồn đã duyệt. Mỗi nhân vật mới có mẫu nghe riêng và trạng thái chưa duyệt. Chọn cả bộ sau khi nghe sẽ khóa đúng phiên bản cho tập; không tự đổi giọng của nhân vật tái sử dụng. Mẫu giọng thay đổi làm snapshot duyệt hết hiệu lực.

Mỗi vai lỗi hình được sửa tối đa hai lượt, chỉ tạo lại vai đó. Kế hoạch, job ảnh, QA và các vai đạt lưu trong SQLite. Khởi động lại tiếp tục từ kết quả đã lưu; tạm dừng hoặc thay revision ngăn gắn kết quả cũ vào tập. Nếu hết lượt hoặc lỗi engine, thông báo nêu vai còn lỗi. Thử lại mở lượt mới cho phần chưa đạt, giữ các vai đã xong.

Trong truyện cũ, nút **Thiết kế lại dàn vai theo bối cảnh truyện** giữ tên vai/lời kể và tạo revision mới. Nếu đang sản xuất cần tạm dừng trước. Dàn mới chờ duyệt; sau đó ID người nói được gắn lại theo đúng tên vai, audio và các bước hình ảnh được làm lại. Các file lịch sử không bị ghi đè.

Tư thế/biểu cảm thiếu dùng hàng đợi tạo ảnh với đúng ảnh chuẩn làm tham chiếu. Ảnh mới và cặp miệng nói/nghỉ chờ duyệt. Renderer dùng hoạt động tiếng nói thực tế để chuyển miệng; chưa phải khớp âm vị hoặc hoạt hình khớp tay/chân.

## Hướng nhìn và tương tác

Storyboard có `look_at` (ID bạn diễn), `facing=auto/left/right`, `view=auto/front/three_quarter/profile/back`. Hai người mặc định hướng về nhau; trong nhóm, người nghe hướng về người nói theo lượt thoại. Người nói có thể đổi mục tiêu bằng các mốc `gaze`. `positions` chứa các mốc vị trí theo phần trăm thời gian cảnh để tiến lại gần hoặc lùi ra. Renderer giữ chân ở mặt sân, chuyển hướng ngắn và thêm gật đầu nhẹ cho người nghe; không giả lập hoạt hình bước chân hoặc đầu quay 3D từ ảnh tĩnh.

Góc nghiêng 3/4, nhìn ngang và quay lưng là ảnh tư thế riêng, dùng ảnh chuẩn làm tham chiếu và QA ảnh thật để kiểm tra hướng theo tọa độ màn hình. Miệng đóng/mở phải cùng góc, cùng hướng. Bản vẽ có chi tiết cố định một bên được gắn `mirror_safe=false`; renderer không tự lật các hình đó. Mỗi góc mới có tối đa hai lượt sửa QA, giữ nguyên ảnh gốc và hình đã đạt. Góc `auto` của các cảnh cũ giữ ảnh hiện có; storyboard mới chủ động chọn góc phù hợp.

Trong **Chỉnh sửa tập phim → từng cảnh**, chọn diễn viên rồi chỉnh **Hướng nhìn**, **Nhìn ai** và **Góc nhân vật**. Đổi góc sẽ chuẩn bị hình mới và yêu cầu duyệt; đổi hướng hoặc mục tiêu dùng lại ảnh hiện có. Thay đổi chỉ làm mất hiệu lực bản dựng/duyệt của cảnh liên quan; giữ lời thoại và giọng.

`python scripts/story_pilot.py --interaction` dùng lại ba vai/nền/giọng mẫu, tạo góc nghiêng 3/4 và xuất bản mẫu tương tác riêng. Không ghi đè mẫu cũ hoặc tự duyệt tư thế mới.

## Nhịp thoại và khung miệng

Thời lượng cảnh mẫu lấy từ WAV thật và chỉ thêm hai frame chuyển nhịp ở 30 fps. Không ép câu thoại ngắn thành cảnh 8 giây; không tăng tốc hay cắt bớt lời nói. Bản chỉ có ba lượt thoại trước đây khoảng 15 giây thay vì 24 giây. Bản người dẫn xen thoại dài hơn theo chính các lời dẫn bổ sung, không thêm khoảng chờ rỗng.

Khi tạo bộ miệng nói, Quality xác định vùng miệng trên ảnh nghỉ và ảnh mở miệng bằng skill `mouth-patch`. Backend ghép riêng vùng này lên ảnh nghỉ, giữ nguyên mọi pixel thân/tóc/trang phục và alpha bên ngoài vùng ghép. Tài nguyên ghép có ID mới, chưa duyệt, có nguồn ảnh và vùng ghép để kiểm tra lại; không sửa hình đã duyệt. Nếu chưa đọc được ảnh hoặc không xác định được vùng miệng thì dừng bước này thay vì tự đoán.

Renderer giữ cả hai ảnh trong suốt cảnh và chỉ điều chỉnh độ mở vùng miệng theo tiếng nói với chuyển tiếp ngắn. Không đổi URL ảnh toàn thân liên tục, không nhấp nháy theo chu kỳ cố định và không bật/tắt độ phóng toàn nhân vật theo từng khối âm thanh. Đây là diễn xuất theo hoạt động tiếng nói, chưa phải khớp âm vị.

## Giữ bối cảnh xuyên cảnh

Kịch bản mới bắt buộc có `location_id` cho từng cảnh, ví dụ `village-courtyard-day`. Các câu trong cùng cuộc trò chuyện và lần quay lại cùng nơi/thời điểm dùng chung ID; thay người nói hoặc cắt cảnh không tạo địa điểm mới. Chỉ đổi ID khi truyện thật sự chuyển nơi hoặc thời gian/ánh sáng (ví dụ sân làng ban ngày và ban đêm là hai setting). Creative, Art, Production và QA nhận cùng quy tắc.

Backend gắn các cảnh cùng ID vào đúng một bộ **background ID/version + environment snapshot + layers**, không chỉ dựa vào lời nhắc AI. Sửa lại một cảnh lấy bộ nền từ các cảnh không bị sửa; không thay các clip đã duyệt. Chỉnh nền/lớp của một cảnh qua API sẽ cập nhật cả nhóm cùng ID và bỏ duyệt clip bị ảnh hưởng, giữ các nhóm khác. Muốn tách địa điểm, nhắn rõ trong chat hoặc chỉnh `location_id` qua API, rồi duyệt lại kịch bản trước. Camera có thể zoom/pan/pull; đổi góc bằng một bức vẽ khác trong cùng setting chưa được tự động cho phép.

Kịch bản cũ thiếu ID vẫn đọc được, không tự suy đoán và thay nền của tập đã duyệt. QA được hướng dẫn kiểm tra cả những chuyển nơi không có diễn biến giải thích; kiểm tra ID không thay thế kiểm tra ngữ nghĩa hoặc duyệt hình. Mẫu tương tác ba câu hiện dùng cùng một sân làng, không nhảy sang cung điện.

## Kiểm tra

`pytest tests/test_story_preparation.py` kiểm tra hồ sơ, ảnh mới, chọn lại vai cũ, giới hạn tự sửa, chạy tiếp, snapshot giọng và duyệt nguyên bộ bằng tài nguyên giả trong thư mục tạm. Không dùng kết quả kiểm thử làm chứng cứ chất lượng hình thật.

`python scripts/story_pilot.py` gọi model thật qua engine đang cấu hình để tạo đoạn minh họa gốc ba vai, một sân làng xuyên suốt, thoại và chuyển động. Chạy trong `.runtime/story-pilot`, tái sử dụng job đã lưu, không đặt duyệt sản xuất. File có nhãn **BẢN MẪU · CHƯA DUYỆT** và metadata `human_approved=false`; không nhạc. Lệnh này dùng quota tạo ảnh/Codex, không chạy trong setup hoặc CI.

Khi mẫu đạt kiểm tra file media, các ảnh và mẫu giọng được đưa vào một tập chờ duyệt riêng trong dashboard; trạng thái vẫn chưa duyệt. Video mẫu xuất hiện cạnh bước chọn dàn vai và không được tự công nhận là video hoàn tất hay đưa vào kho R2 thành phẩm. Tài nguyên và tập có sẵn không bị thay thế.
