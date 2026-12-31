# Người dẫn truyện xen thoại nhân vật

Chế độ **Người dẫn truyện + thoại nhân vật** (`speech_mode=mixed`) dành cho truyện minh họa: một người kể ở ngôi thứ ba ngoài hình, các nhân vật tự nói những câu thoại trực tiếp. Người dẫn không phải một vai/ảnh trong dàn cast và không làm nhân vật mở miệng theo lời kể.

Trong **Biên kịch**, đây là hình thức đề xuất cho bản mới. Mỗi cảnh có danh sách lời theo thứ tự phát: **Thêm lời dẫn**, **Thêm thoại nhân vật**, đổi người nói hoặc đưa đoạn lên/xuống. Có thể mở bản cũ ở bàn viết rồi chọn **Thêm người dẫn truyện, giữ nguyên lời đã viết**. Việc chuyển đổi giữ ID cảnh/địa điểm và nguyên văn lời, không tự viết thêm câu chuyện.

Người kể nên thiết lập hoàn cảnh và mong muốn, nối hành động với phản ứng/hệ quả, giới thiệu người mới đến và kết thúc nhịp truyện. Không cần thuật lại từng câu thoại. Ví dụ: người dẫn giới thiệu vua vừa thăm làng trở về → hình vua xuất hiện trong nhịp dẫn → vua nói lời của mình. Tránh thêm vua vào khung ngay khi đổi lượt thoại mà không có diễn biến giải thích.

Creative/screenplay được hướng dẫn xây mạch nguyên nhân–kết quả; Art nhận thời gian thật của từng đoạn audio để bố trí xuất hiện; Quality kiểm tra các lần đến/đi không có giải thích. Đây là hướng dẫn và gate nội dung, không bảo đảm mọi bản AI đều có chiều sâu; người dùng đọc duyệt trên bàn viết và xem clip cảnh.

## Giọng cố định

Mở **Thiết lập → Người dẫn truyện** hoặc khối giọng dẫn ngay tại màn Sáng tạo. Chọn preset, lưu, tạo/nghe hết mẫu rồi **Đã nghe, dùng giọng dẫn này**. Thiện Minh là đề xuất nam có nhãn kể chuyện trong danh mục VieNeu local; độ tự nhiên/nhấn nhá cần nghe duyệt. Không tự dùng giọng của vua hoặc người khác thay người kể, không fallback sang Piper khi lỗi.

Giọng dẫn lưu ở `narrator_voices`, tách khỏi `character_voices`. Mỗi tập mixed giữ `narrator_voice` cụ thể cùng dàn giọng nhân vật. Đổi preset tạo phiên bản chưa duyệt; tập đã có bản chụp giữ bản cũ, tập mới phải có giọng dẫn đã duyệt. Mẫu dựng thử vẫn ghi chưa duyệt, không tự khóa giọng cho sản xuất.

## Hợp đồng và media

- `ScriptScene.speech`: chuỗi `{speaker_id:null,text}` cho người kể và `{speaker_id:"ID nhân vật",text}` cho thoại. Trong mixed, `narration=""`, `dialogue=[]`. Một cảnh có thể chỉ gồm lời dẫn hoặc thoại trong tổng thể truyện kết hợp.
- `WritingScene.speech` dùng `role_id:null` hoặc ID vai trong bản thảo; khi chốt, compiler gán đúng tên vai sang ID nhân vật và giữ thứ tự/nguyên văn.
- Các định dạng lời kể hoặc đối thoại cũ vẫn được đọc theo cấu hình của tập. Không tự chuyển nội dung tập đã duyệt.
- Media tổng hợp từng đoạn theo đúng phiên bản giọng qua cùng batch VieNeu, giữ cache nội dung. Audio/phụ đề có `speaker_id=null` cho lời dẫn; renderer chỉ mở miệng theo ID nhân vật thực sự nói. Timeline/metadata giữ giọng dẫn riêng.
- Không có bước tăng tốc hoặc giữ cảnh 8 giây để bù nội dung. Thời lượng và phụ đề lấy từ WAV thật. Cảnh mixed vẫn giới hạn tối đa hai nhân vật nói, ngoài người kể.

API giọng dẫn: `GET/PUT /api/narrator-voice`, `POST /api/narrator-voice/{version}/sample`, `POST /api/narrator-voice/{version}/approve`. Cùng quy tắc kiểm tra phiên bản và mẫu nghe như giọng nhân vật.

`scripts/story_pilot.py --interaction` tạo bản minh họa ngắn có lời dẫn mở đầu, giới thiệu vua đến sân làng trước khi nói và lời kết. Dùng lại ảnh/giọng nhân vật, giữ cùng sân làng, mẫu giọng dẫn mới chưa duyệt. Đây là đoạn thử cách kể, chưa phải nghiệm thu một truyện hoàn chỉnh hoặc chứng cứ chất lượng văn học/giọng nói.
