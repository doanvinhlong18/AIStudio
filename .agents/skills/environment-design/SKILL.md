---
name: environment-design
description: Thiết kế layout, kiến trúc, camera và biến thể môi trường từ World/Art Bible; dùng khi cần một địa điểm tái sử dụng, phối cảnh hoặc sửa logic không gian.
---

# environment-design

Phase `environment-design` của AIStudio, do vai trò **art** hiện có thực hiện. Kích hoạt khi yêu cầu phù hợp description hoặc workflow chỉ định phase này; không tạo agent khác.

## Input / output

- Input: World Bible, Art Direction Bible và layout/ảnh đã duyệt nếu có.
- Trong runtime: `brief`, `handoffs`, `previous`, `visual_input_available`, `image_roles` khi có.
- Output: JSON `EnvironmentSpecification`, khớp [`environment-design.schema.json`](../../../schemas/environment/environment-design.schema.json). Không thêm lời giải thích ngoài JSON khi runtime yêu cầu structured output.
- Handoff: đọc các version đầu vào, gửi `PhaseSubmission` với expected_version qua CLI/API; không ghi đè phase khác.

## Quy trình

1. Chọn location_id có trong registry. Ghi kích thước theo mét và hệ tọa độ mặt bằng: x từ trái sang phải, y từ trước ra sau, gốc ở góc phòng; không dùng tọa độ ảnh thay cho vị trí thế giới.
2. Gán ID cố định cho cửa, cửa sổ, đồ đạc; ghi footprint, độ cao, vật liệu và gắn sàn/tường/trần. Kiểm tra nằm trong phòng, có lối đi và điểm tựa.
3. Thiết kế camera theo azimuth, chiều cao, horizon và vanishing points. Một vật đổi vị trí trên ảnh khi đổi góc nhìn không đồng nghĩa nó đổi vị trí trong phòng.
4. Giữ vùng diễn tương thích tỷ lệ nhân vật. Với ảnh phẳng, ghi rõ phạm vi camera dùng được; không giả vờ một ảnh có nhiều góc nhìn độc lập.
5. Biến thể ngày/đêm/mưa/mùa chỉ đổi trường ánh sáng/thời tiết; liệt kê object ID phải giữ nguyên. Chọn flat khi không cần parallax; chọn multi-layer khi cần che khuất hoặc độ sâu.
6. actor_area là [x, y, WIDTH, HEIGHT] trong 0..1, không phải hai góc đối diện. Ví dụ [0.15, 0.55, 0.70, 0.35]; phải có x+width≤1 và y+height≤1.

## Kiểm định và lỗi

Footprint và chiều cao hợp lệ; cửa/cửa sổ cố định; camera có ID riêng; vùng diễn không ra ngoài khung; biến thể không làm dịch đồ vật. Lỗi văn hóa quay nghiên cứu, lỗi ánh sáng quay art-direction; không sinh lại ảnh trước khi sửa spec.

## Ví dụ

Nhà Bắc Bộ: thiết kế cùng một cửa đi và cửa sổ trong mặt bằng; góc chính và góc chéo cùng đọc vị trí mét đã khóa.

Bộ đầu vào có cấu trúc: [`northern-house-2000.json`](../../../assets/environments/examples/northern-house-2000.json). Đây là fixture nháp, chưa phải nghiên cứu/ảnh đã nghiệm thu. Xem [contract và lệnh handoff](../../../docs/environment-design/CONTRACTS.md).
