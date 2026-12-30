---
name: environment-art-direction
description: Thiết lập Art Direction Bible cho bối cảnh 2D bán hiện thực Việt Nam, hài hòa nhân vật chibi cố định; không thay thế skill art lập storyboard.
---

# environment-art-direction

Phase `art-direction` của AIStudio, do vai trò **art** hiện có thực hiện. Kích hoạt khi yêu cầu phù hợp description hoặc workflow chỉ định phase này; không tạo agent khác.

Nếu brief/constraints chọn flat_2d, ưu tiên nét viền đen và các mảng màu phẳng thay cho hướng bán hiện thực mặc định. Giữ phối cảnh, chi tiết văn hóa và vùng diễn đáng tin cậy, nhưng hạn chế đổ khối/texture; không thêm viền kem vào nhân vật mới hay bối cảnh. Khung ngang 16:9 dùng một nền phẳng và vùng sàn diễn rộng; không đổi thiết kế của nhân vật cũ.

## Input / output

- Input: Research Manifest, World Bible và phong cách/ảnh nhân vật đã có.
- Trong runtime: `brief`, `handoffs`, `previous`, `visual_input_available`, `image_roles` khi có.
- Output: JSON `ArtDirectionBible`, khớp [`art-direction.schema.json`](../../../schemas/environment/art-direction.schema.json). Không thêm lời giải thích ngoài JSON khi runtime yêu cầu structured output.
- Handoff: đọc các version đầu vào, gửi `PhaseSubmission` với expected_version qua CLI/API; không ghi đè phase khác.

## Quy trình

1. Đọc world, chất liệu ảnh thực và catalog nhân vật. Chốt phong cách vẽ 2D bán hiện thực, không đổi thiết kế nhân vật.
2. Nêu bảng màu có vai trò, chất liệu, độ dày nét và mức texture. Phân biệt chi tiết tiền cảnh với nền sau khuôn mặt; tránh noise và texture phủ đều.
3. Chốt vùng diễn, độ tương phản nền sau nhân vật, đường dẫn mắt, horizon và nguồn sáng chính. Không dùng blur để che sai phối cảnh.
4. Mô tả bóng tiếp xúc, phản xạ và biến thể nhiệt độ màu có cơ sở. Props môi trường không tự nhận viền sticker của nhân vật.
5. Ghi avoid cụ thể: bề mặt nhựa bóng vô cớ, họa tiết lặp, vật dụng vô chức năng, chữ giả, kiến trúc chắp vá. Dùng một bible version qua các cảnh.

## Kiểm định và lỗi

Palette có ít nhất ba màu; vật liệu phản ứng ánh sáng nhất quán; nhân vật vẫn nổi rõ; không hứa ảnh không có dấu hiệu AI khi chưa xem ảnh. Thiếu ảnh nhân vật thì nêu hạn chế; lỗi bố cục/ánh sáng quay phase này.

## Ví dụ

Văn phòng hiện đại: gỗ ép và kim loại mờ, trần sáng dịu, bàn và vách có sắc độ tiết chế để nhân vật chibi không bị chìm.

Bộ đầu vào có cấu trúc: [`northern-house-2000.json`](../../../assets/environments/examples/northern-house-2000.json). Đây là fixture nháp, chưa phải nghiên cứu/ảnh đã nghiệm thu. Xem [contract và lệnh handoff](../../../docs/environment-design/CONTRACTS.md).
