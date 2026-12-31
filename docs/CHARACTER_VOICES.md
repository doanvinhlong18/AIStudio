# Giọng cố định theo nhân vật

Giọng gắn với **ID nhân vật**, độc lập với phiên bản ảnh hoặc tư thế. AI chỉ trả `speaker_id` và lời thoại. Backend chọn preset từ hồ sơ giọng đã lưu; không tự đổi giọng, engine hoặc dịch vụ khi lỗi.

## Dùng trong dashboard

1. Vào **Series & giọng kể → Giọng cố định của nhân vật**.
2. Chọn preset cho từng nhân vật và **Lưu phiên bản giọng**.
3. **Tạo mẫu để nghe**, nghe hết, rồi **Đã nghe, khóa giọng này**. Mẫu của phiên bản khác không duyệt thay được.
4. Chọn **Đối thoại — giọng cố định theo nhân vật**, lưu chế độ và tạo tập mới.

Chưa chọn sẵn cặp A/B hoặc tự duyệt thay người dùng; hai mẫu hiện chưa đạt yêu cầu diễn xuất. [Đánh giá chất lượng và hướng thay engine](VOICE_QUALITY.md). Có thể dùng cùng preset cho nhiều nhân vật, hoặc chọn các preset khác nhau để dễ phân biệt. Tên preset không đặt danh tính cho nhân vật.

Mỗi tập lưu bản chụp cấu hình giọng tại lúc tạo. Nếu chưa có cấu hình nào khi tạo bản nháp, lần bắt đầu đầu tiên lấy các giọng đã duyệt. Các nhân vật có giọng mới đang chờ duyệt chưa được chọn cho tập mới. Tập có bản chụp cũ tiếp tục dùng bản đó kể cả khi đã đổi giọng mặc định trong thư viện.

Đổi preset tạo phiên bản mới chờ nghe duyệt. Để cập nhật một tập có sẵn, tạm dừng và chọn **Áp dụng giọng mới — duyệt lại tập**. Thao tác này tăng revision và bỏ duyệt kịch bản/tài nguyên/video; audio và render không đổi đầu vào vẫn được dùng lại. File video/timeline/metadata của revision cũ được giữ trên ổ đĩa.

Các tập cũ thiếu trường `speech_mode` vẫn dùng Piper. Đổi chế độ series chỉ tác động đến tập tạo sau đó. Không tự thay engine cho tập cũ.

## Giữ ổn định và cache

- Hồ sơ giọng lưu preset, phiên bản VieNeu, revision model, revision codec và checksum danh mục preset.
- Danh mục/phiên bản được ghim tại [models/dialogue-voices.json](../models/dialogue-voices.json). `setup_vieneu.py` tải đúng commit vào cache của dự án. Alias `main` bên trong cache riêng được gắn vào commit đã ghim vì upstream dùng alias này khi load codec; không thay cache hoặc cấu hình toàn máy.
- TTS sản xuất chạy offline bằng ONNX fp32 CPU. Thiếu hoặc sai phiên bản model/preset thì báo lỗi; không fallback sang giọng khác.
- Mỗi lượt thoại được đọc liền mạch. Khóa cache gồm nội dung, preset, cấu hình engine và phiên bản thuật toán tổng hợp. Seed được cố định từ khóa nội dung; WAV được dùng lại khi đầu vào không đổi.
- Audio có `speaker_id` và tham chiếu phiên bản giọng. Hai người nói dùng chung preset vẫn giữ đúng danh tính người nói khi dùng chung audio cache.
- File lock chỉ cho một batch VieNeu sản xuất/nghe thử chạy tại một thời điểm trong repo; đóng tiến trình giải phóng lock.
- Phụ đề chia tối đa hai dòng, phân bổ các trang phụ đề trong thời lượng TTS thực tế của lượt thoại. Đây là căn thời gian theo lượt, chưa phải căn từng từ. Nhân vật đang nói có nhấn chuyển động nhẹ; chưa có lip-sync.
- Timeline và metadata đầu ra ghi lại đầy đủ bản chụp giọng.

## Cài trên máy khác

Sau setup studio:

```powershell
.\.venv\Scripts\python.exe scripts/setup_vieneu.py
```

Cài vào `.runtime/vieneu-venv`, dependency theo `requirements-vieneu.lock`, không đổi dependency `.venv` của backend. Model/cache không đưa lên Git. Không cần OpenAI key hoặc HF token. Internet chỉ cần cho bước cài/tải model.

Kiểm tra bằng mẫu ngắn riêng, không tự duyệt dữ liệu sản xuất:

```powershell
.\.venv\Scripts\python.exe scripts/verify_dialogue.py
```

Kết quả trong `.runtime/dialogue-fixture/`: video dọc ngắn, SRT, thumbnail, timeline và `verification.json`. Đây là fixture kiểm tra hai giọng, cache và render, chưa phải nghiệm thu tập 60–90 giây hoặc xác nhận chất lượng nghe.

## API

| API | Tác dụng |
| --- | --- |
| `GET /api/voices/catalog` | Preset đã kiểm tra và trạng thái môi trường local |
| `GET /api/character-voices` | Hồ sơ giọng mới nhất của các nhân vật đang dùng |
| `PUT /api/characters/{id}/voice` | `{preset, expected_version}`; dùng `0` khi chưa có, lưu cấu hình giống hệt không tạo version mới |
| `POST /api/character-voices/{id}/{version}/sample` | Tạo mẫu đúng phiên bản |
| `POST /api/character-voices/{id}/{version}/approve` | Người dùng duyệt sau khi đã có mẫu |
| `PUT /api/series` | Chọn `speech_mode: narration` hoặc `dialogue` cho tập mới |
| `POST /api/episodes/{id}/actions` | `refresh_voices` chủ động cập nhật giọng, hủy các điểm duyệt phụ thuộc |
| `PATCH /api/episodes/{id}/scenes/{scene}` | Sửa `dialogue: [{speaker_id, text}]`; backend từ chối người nói chưa có giọng đã duyệt trong bản chụp tập |

Preset không có trong danh mục, cập nhật bằng version cũ, giả mạo trường duyệt hoặc dùng mẫu của version khác đều bị từ chối. Đổi ảnh/tư thế nhân vật cùng ID không đổi hồ sơ giọng.

## Người dẫn truyện riêng

Chế độ `mixed` kết hợp một giọng dẫn ngoài hình với giọng cố định của từng nhân vật. Hồ sơ người dẫn nằm trong collection riêng và cần nghe duyệt, không lấy một nhân vật làm người kể. Tập giữ snapshot `narrator_voice` độc lập với `voice_cast`. Xem [cách dùng](NARRATED_DIALOGUE.md).
