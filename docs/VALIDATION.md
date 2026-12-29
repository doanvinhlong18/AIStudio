# Kiểm chứng bản MVP

Kết quả thu thập từ bài kiểm thử và file media thật trên máy này.

- Pytest hiện tại: 28 bài; 0 failures; 0 errors.
- Ruff, TypeScript và Next.js production build đã chạy thành công trong lượt triển khai.
- Bốn vai trò Codex thật qua 9Router: Creative, Art, Production và Quality đều trả dữ liệu đúng schema.
- TTS local: đã tạo 20 câu thử, chưa thay người dùng nghe duyệt.
- CLI nhận ảnh và structured output hoạt động. Probe đọc file báo shell bị policy chặn; không nới sandbox để bỏ chặn. Các vai trò sản xuất trả JSON, Python thực thi media.

| Video kiểm thử | Timeline | Container | Media QA |
|---|---:|---:|---|
| pilot-fixture | 79.27s | 79.42s | Đạt |
| pilot-variant-1 | 79.27s | 79.42s | Đạt |
| pilot-variant-2 | 79.27s | 79.42s | Đạt |

Media QA kiểm tra 1080×1920, H.264/yuv420p, AAC 48 kHz, 30 fps, thời lượng và sai lệch timeline.
Cache cảnh ghi nhận 14 lượt tái sử dụng; hai biến thể giữ nguyên bảy trong tám cảnh.

Các video trên là ba biến thể của cùng một truyện mẫu, không phải ba tập sản xuất đã được người dùng nghiệm thu.
Giọng đọc, bộ nhân vật và video cuối vẫn cần người dùng duyệt trong dashboard. Một bản nháp tập đầu đã được tạo qua giao diện.

Mã nguồn và hướng dẫn vận hành: ../README.md. Báo cáo JSON chi tiết: ../.runtime/validation.json.

## Tích hợp sprite-gen

- Cài sprite-gen 4.8.0 từ archive ghim commit/SHA-256 vào môi trường riêng; `pip check` thành công.
- Hai luồng ảnh thật qua 9Router đã chạy thành công: tạo ảnh Bình đứng nghỉ và tạo tư thế vẫy tay từ PNG tham chiếu. Không dùng OpenAI API key riêng.
- CLI sprite-gen thật tách nền, xuất PNG RGBA 1000×1000 có điểm gắn bàn chân; ảnh gốc, prompt và metadata được giữ lại.
- Clip `spritegen-preview`: video 300 frame, 1080×1920, 30 fps, H.264/yuv420p, AAC 48 kHz. Video stream 10.000s; container 10.121s do đệm audio. Có thumbnail và timeline; âm thanh kiểm thử im lặng.
- Chạy lại probe dùng ảnh/cảnh đã lưu; worker thật xử lý ba mẫu nhập trong thư viện. Các mẫu vẫn chưa duyệt và không thay tài nguyên trong tập phim cũ.
- Năm bài kiểm thử mới kiểm idempotency, version/approval, phục hồi không gọi model lại khi có ảnh, từ chối ảnh/đường dẫn sai và hợp đồng JSON ảnh tham chiếu của 9Router.
- Ruff, TypeScript và Next.js production build thành công. Đã kiểm tra dashboard thật: công cụ báo đã cài, hiển thị ba mẫu chờ duyệt và danh sách ảnh tham chiếu theo phiên bản nhân vật.
- Chưa nghiệm thu mỹ thuật; chưa triển khai atlas nhiều frame hoặc video model. Các bài CI từ xa chưa được xác nhận trong lượt này.

Lệnh và giới hạn tính năng: [SPRITE_ART.md](SPRITE_ART.md).

## Chuyển hoàn toàn sang dàn sticker

- Dàn hiện tại: Bình v3, ảnh chuẩn PNG độc lập, hai tư thế giữ nguyên nội dung và trạng thái đã duyệt.
- Đã gỡ 20 phiên bản nhân vật/chi tiết cũ khỏi thư viện và catalog AI bằng bảng lưu trữ riêng. Các tài liệu phiên bản gốc không bị sửa.
- Đối chiếu sau chuyển đổi: 3 snapshot tập phim và 15 file đầu ra giữ nguyên; có backup SQLite trước chuyển đổi.
- Seed máy mới chỉ có Bình PNG và nền phòng vẽ; khởi động lại không tạo An hoặc các module nhân vật SVG. Các bài kiểm thử mới kiểm tra seed, chuyển đổi có thể chạy lại, chặn fallback và tự chọn ảnh tham chiếu chuẩn.
- Bộ kiểm thử rig cũ dùng fixture lịch sử riêng, không khởi tạo thư viện đang sử dụng. Dữ liệu giọng, cấu hình người xem và quy tắc nội dung của series được giữ nguyên.

## Bộ năm mẫu chưa đặt danh tính

- Thêm Nam 01–03, Nữ 01–02, mỗi mẫu một ảnh chuẩn đứng nghỉ. Tham chiếu từ Bình chỉ để giữ phong cách; không gán danh tính hoặc vai trò.
- Luồng mới tạo nhân vật và sprite trong cùng giao dịch, giữ trạng thái chờ duyệt; không cần nhân vật SVG tạm. Kiểm thử bao gồm công bố đầy đủ, chặn ID trùng, idempotency và phân biệt tạo nhân vật mới với thêm tư thế cho nhân vật cũ.
- Bộ PNG có manifest/checksum, ảnh gốc, prompt và metadata để cài trên máy khác mà không tạo ảnh lại. Khởi tạo mới có sáu nhân vật PNG; cài lại bộ mẫu không thay trạng thái duyệt đã có.
