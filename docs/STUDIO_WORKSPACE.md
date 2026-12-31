# Làm việc bằng yêu cầu

Trang đầu **Sáng tạo cùng Mầm** là nơi làm việc chính. Nhập điều muốn làm; bản nháp và bước cần bạn chọn hiện ngay trong cùng màn hình. **Video của tôi** giữ các kết quả; **Công cụ chi tiết** mở thư viện, thiết lập và màn hình sửa chuyên sâu khi cần.

Mở **Nhân vật** ngay phía trên ô chat, chọn một mẫu và bấm **bút chì** để đặt tên riêng. Các gợi ý sẽ dùng tên của mẫu đang chọn. Bạn cũng có thể chọn mẫu rồi nhắn “Đổi tên nhân vật này thành Minh”. Tên lưu theo mã nhân vật trên máy, còn hình, giọng đã khóa và nội dung các tập cũ giữ nguyên. Tên cũ được giữ làm tên gọi trước đây để trợ lý hiểu hội thoại; hai nhân vật đang dùng không được trùng tên.

## Ví dụ

- “Làm một tập 60–90 giây về Bình học cách kiên nhẫn khi chăm cây.”
- “Tạo thêm hai nhân vật mới, một nam một nữ, cùng phong cách. Chưa đặt danh tính.”
- “Tạo tư thế vui, vẫy tay cho Bình, giữ nguyên ngoại hình.”
- Chọn bản nháp, nhắn “Sửa lời cảnh 2 ngắn hơn” hoặc “Đổi nền cảnh 3 sang phòng đã có trong thư viện”.

## Truyện cổ tích và phân vai tự động

Nhắn “Làm truyện Tấm Cám, tự chọn mẫu phù hợp trong thư viện và gán tên vai theo truyện” hoặc bấm **Kể truyện cổ tích** để studio chọn một truyện dân gian Việt Nam quen thuộc. Creative nhận diện các vai, chọn đúng ID/phiên bản mẫu đang có và trả bảng `script.cast` cùng kịch bản. Tên vai như Tấm, Cám chỉ dùng cho tập đó; cùng một mẫu có thể đóng vai khác ở tập sau. Tên thư viện và giọng cố định không đổi.

Bản nháp hiển thị ảnh và tên dưới **Dàn vai trong truyện**. Nút duyệt kịch bản đồng thời duyệt dàn vai; storyboard và các lần điều chỉnh thời lượng phải giữ bảng này. Lời thoại dùng mã người nói của mẫu đã chọn, giao diện hiển thị tên vai. Timeline và metadata lưu bảng vai để mở lại tập cũ không bị đổi theo tên thư viện hiện tại. Các tập cũ chưa có bảng vai vẫn dùng cách hiển thị trước đây.

Studio nhận diện truyện quen thuộc từ yêu cầu; bước này không tự duyệt web hoặc xác minh một ấn bản cụ thể. Nếu không xác định chắc tên truyện, trợ lý hỏi lại. Chọn các vai chính phù hợp với tài nguyên hiện có; vai phụ ngoài hình có thể được kể bằng lời. Hình mới, phục trang hoặc bối cảnh còn thiếu vẫn cần quy trình tạo và duyệt tài nguyên; phân vai không tự biến đổi ngoại hình.

Studio đọc yêu cầu bằng vai trò Creative đang có và skill project `studio-assistant`. Kịch bản/hình ảnh dùng các workflow hiện tại. Màu giọng và ảnh đã chọn vẫn được giữ theo phiên bản; không tự tạo lại toàn bộ thư viện.

Khi tạo tập, studio bắt đầu viết và đọc thử, đưa lời thoại để bạn duyệt, chuẩn bị hình, rồi dựng/QA. Hình mới được xem và chọn theo bộ của đúng tập. Cuối cùng bạn xem video và chọn giữ bản. Các nút duyệt kiểm tra revision/snapshot, không duyệt nhầm một bản đã thay đổi. Yêu cầu sửa cảnh được áp dụng một lần, hủy duyệt kết quả phụ thuộc rồi chuẩn bị bản cập nhật.

Nhân vật hoặc tư thế mới có preview ngay trong cuộc trò chuyện. Bấm **Giữ mẫu này** sau khi xem mới đưa hình vào tài nguyên được duyệt. Không tự gán giọng hoặc danh tính mới cho nhân vật. Chưa chọn sẵn các giọng A/B đã nghe thử.

## Giữ công việc khi đóng trang

Yêu cầu lưu trong SQLite, worker riêng xử lý và phát tiến độ qua SSE. Đóng trang không dừng công việc; mở lại vẫn đọc được cuộc trò chuyện. Khi worker gián đoạn, lease hết hạn sẽ thu hồi; quyết định đã lưu được dùng lại. Tạo tập và xếp hàng ảnh có ID cố định theo yêu cầu; sửa cảnh có receipt ghi cùng transaction với revision để không áp dụng lại sau sự cố.

Người dùng vẫn duyệt kịch bản, hình và video bằng nút rõ ràng. AI không được phát lệnh duyệt, chạy shell, xóa tập hoặc tự đăng kênh. Tác vụ chưa hỗ trợ hoặc thiếu đích sẽ được hỏi lại ngắn gọn. Yêu cầu môi trường mới theo vùng/thời kỳ vẫn cần workflow bối cảnh và nguồn đã kiểm chứng; màn hình chi tiết còn giữ phần này. Một yêu cầu sửa một cảnh tại một thời điểm; tạo tối đa năm mẫu hình trong một yêu cầu.

Lần đầu kết nối Codex/9Router và cài dependency vẫn theo README. Nhập yêu cầu có thể dùng hạn mức AI đang cấu hình; thử lại tạo hình là một hành động riêng. Thư viện, giọng, các điểm duyệt và video cũ được giữ lại.

## API và kiểm thử

Thiếu nền/đạo cụ sau QA được tự chuyển sang `auto_assets`: Art lập danh sách hình cần có, Creative kiểm nguồn thật và ảnh tham chiếu, rồi chạy các phase môi trường hiện có, xếp hàng tạo ảnh và kiểm tra continuity/visual QA. Cùng một lỗi chỉ thử sửa ảnh tự động tối đa một lượt; công việc, nguồn và hình đã hoàn tất được lưu để tiếp tục sau gián đoạn. Mẫu không phù hợp hoặc nguồn chưa xác minh không được tự coi là đạt. Nút duyệt hình hiện một lần cho cả bộ; sau khi người dùng chọn, studio tự dùng các snapshot đó để sửa đúng cảnh và dựng/QA lại. Tối đa hai vòng phục hồi QA tự động cho mỗi lần sản xuất, tránh dùng hạn mức không giới hạn.

Bộ dựng hỗ trợ camera `pull`, cửa sổ xuất hiện/mờ vào/ra của nhân vật và các `prop_tracks` có thời điểm riêng cho chuỗi hóa thân. Phụ đề cân bằng các trang trên audio đã đo, không cắt lời nói hoặc gộp qua người nói khác; tên series có nền tương phản. Mục tiêu thời lượng riêng (ví dụ 75–85 giây) được lưu và đo lại, điều chỉnh lời kể vẫn cần người dùng duyệt kịch bản mới. Nghiên cứu dùng trang nguồn và ảnh thật, không tự đánh dấu verified từ HTTP 200 hoặc metadata giấy phép.

Nếu video đã dựng nhưng không đạt QA, nút **Phân tích và sửa lỗi** (hoặc Thử lại ở màn hình chi tiết) xếp một công việc `qa_repair` dùng vai trò Quality và [skill qa-repair](../.agents/skills/qa-repair/SKILL.md). Studio lưu snapshot của phiên bản trước trong SQLite `episode_history`, giữ file cũ, rồi đọc báo cáo QA để chọn bước cần sửa. Bố cục sửa lại đúng cảnh ở Art; camera/chuyển cảnh sửa ở Production; lỗi xuất hình làm mới cache của các cảnh cần dựng. Lời kể/mô tả bị sửa sẽ quay về duyệt kịch bản, không tự duyệt lại.

Nếu cần hình, nền hoặc tư thế chưa có, màn hình hiển thị từng phần còn thiếu với nút **Bổ sung hình cho truyện** và **Kiểm tra lại sau khi bổ sung**. Nút kiểm tra lại phân tích thư viện mới, không trả lỗi “Hãy sửa cảnh…” hay chạy vòng lặp render y nguyên. Bối cảnh lịch sử/vùng miền tiếp tục theo workflow nguồn và duyệt hiện tại; kết quả QA không được bỏ qua hoặc tự chuyển sang đã duyệt. Tác vụ phục hồi được lưu trước khi xếp bước tiếp theo để khởi động lại worker không áp dụng thay đổi hai lần.

Storyboard và kế hoạch dựng nhận schema riêng theo đúng các cảnh cần xử lý. Kết quả phải đủ cảnh, mỗi mã xuất hiện một lần; thứ tự được khôi phục theo mã, không đổi mã theo vị trí. Nếu thiếu cảnh, studio lưu những cảnh đã hợp lệ vào SQLite rồi tự gọi AI bổ sung đúng các mã còn thiếu một lần. Lời kể, storyboard nguồn và thời lượng gửi cho lượt bù chỉ gồm các cảnh còn thiếu; các cảnh đã xong được cung cấp làm tham chiếu và không bị ghi đè. Cảnh sai dữ liệu hoặc trùng mã chưa xác định được cũng được yêu cầu tạo lại riêng. Chỉ công nhận kế hoạch hoàn chỉnh khi đã đủ tất cả cảnh. Nếu bổ sung chưa xong hoặc gặp lỗi mạng, Thử lại/khởi động lại worker tiếp tục từ phần đã lưu khi đầu vào không đổi. Sửa đầu vào tạo phần tiến độ mới; kịch bản và audio đã duyệt giữ nguyên.

- `GET/POST /api/studio/requests`: đọc hội thoại hoặc lưu một yêu cầu; POST không gọi model trong tiến trình API.
- `GET /api/character-identities`: tên hiện tại, tên gọi trước đây và revision theo mã nhân vật.
- `PATCH /api/characters/{id}/name`: lưu tên với `name` và `expected_revision`; từ chối chỉnh sửa trên phiên bản tên cũ.
- `POST /api/studio/requests/{id}/retry`: gửi lại yêu cầu đang cần xử lý.
- `GET /api/studio/episodes/{id}/review`: đúng tài nguyên/version cần xem cho tập.
- `POST /api/studio/episodes/{id}/approve-assets`: người dùng duyệt snapshot vừa xem và tiếp tục dựng.
- `POST /api/studio/artwork/approve`: người dùng chọn đúng kết quả của job hình.
- Các hành động tập phim nhận `expected_revision` để từ chối nút duyệt cũ.

`tests/test_studio_assistant.py` kiểm tra idempotency, lease, phục hồi sau lỗi giữa lúc thực thi và lưu phản hồi, receipt sửa cảnh, snapshot duyệt, ranh giới thao tác AI và kết quả hình chờ người dùng. Fixture hình chỉ là PNG tổng hợp cho test, không phải bằng chứng chất lượng ảnh. Chạy bằng `npm test`; TypeScript/build kiểm tra các component mới.

## Viết kịch bản trước khi sản xuất

Mở **Biên kịch** trên thanh chính để viết và biên tập truyện ở không gian riêng. Mở bản thảo chưa gọi AI hay tạo media; chủ động nhờ AI sửa toàn truyện hoặc một cảnh, rồi **Chốt & chuyển sản xuất** khi hài lòng. Xem [quy trình đầy đủ](SCREENWRITING.md).
