# Kiểm chứng bản MVP

Kết quả thu thập từ bài kiểm thử và file media thật trên máy này.

- Pytest: 11 bài; 0 failures; 0 errors.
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
