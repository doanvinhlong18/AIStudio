# Năm mẫu nhân vật chưa đặt danh tính

Ba mẫu nam và hai mẫu nữ, dùng chung phong cách sticker viền kem, bảng màu ấm, nét vẽ tay và tỷ lệ chibi của Bình. Chỉ có nhãn tạm; chưa có tên riêng, nghề nghiệp, quan hệ hoặc vai trò trong truyện.

![Bảng xem chung](contact-sheet.png)

| Nhãn tạm | PNG trong suốt | Mô tả phân biệt |
|---|---|---|
| Nam 01 | [male-01.png](male-01.png) | Áo xanh sage, quần kem, tóc ngắn rối nhẹ |
| Nam 02 | [male-02.png](male-02.png) | Kính tròn, sơ mi xanh trầm, quần nâu nhạt |
| Nam 03 | [male-03.png](male-03.png) | Áo khoác vàng nâu, quần xanh rêu, dáng đầy hơn |
| Nữ 01 | [female-01.png](female-01.png) | Tóc bob, cardigan xanh sage, quần nâu |
| Nữ 02 | [female-02.png](female-02.png) | Tóc buộc thấp, áo kem, chân váy đất nung |

Mỗi PNG có khung 1000×1000, điểm đặt chân `(500,950)`, biểu cảm trung tính và tư thế đứng nghỉ. Ảnh mới chờ duyệt trong thư viện; ảnh chuẩn không bị thay thế bằng module SVG.

`*-original.png` giữ ảnh model trả về trước khi tách nền/chuẩn hóa. `*.metadata.json` lưu nguồn, request, ảnh tham chiếu phong cách, model yêu cầu, kích thước và thông tin sprite-gen. [briefs.json](briefs.json) chứa toàn bộ mô tả tạo ảnh. [manifest.json](manifest.json) ghim checksum để máy khác cài lại bộ ảnh mà không gọi model.

Ảnh tạo qua 9Router bằng tài khoản hiện có; sprite-gen xử lý nền local. Không gọi model video, không sinh kịch bản hoặc âm thanh cho các mẫu này. Với workspace đã có, cài bộ ảnh bằng `.venv\Scripts\python.exe scripts/create_neutral_cast.py --install`; máy mới tự nhận bộ mẫu khi khởi tạo thư viện.
