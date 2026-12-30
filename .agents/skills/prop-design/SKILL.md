---
name: prop-design
description: Lập Prop Registry theo địa phương và thời kỳ, công năng, tỷ lệ, vật liệu và trạng thái tương tác; không thiết kế nhân vật hoặc viết storyboard.
---

# prop-design

Phase `prop-design` của AIStudio, do vai trò **art** hiện có thực hiện. Kích hoạt khi yêu cầu phù hợp description hoặc workflow chỉ định phase này; không tạo agent khác.

## Input / output

- Input: Research Manifest, World Bible, Environment Specification và các prop thư viện hiện có.
- Trong runtime: `brief`, `handoffs`, `previous`, `visual_input_available`, `image_roles` khi có.
- Output: JSON `PropRegistry`, khớp [`prop-design.schema.json`](../../../schemas/environment/prop-design.schema.json). Không thêm lời giải thích ngoài JSON khi runtime yêu cầu structured output.
- Handoff: đọc các version đầu vào, gửi `PhaseSubmission` với expected_version qua CLI/API; không ghi đè phase khác.

## Quy trình

1. Liệt kê prop cần thiết theo công năng; đối chiếu ID trong thư viện trước khi tạo mới. Gắn mỗi prop với layout_object_id khi nó chiếm chỗ cố định.
2. Ghi kích thước mét, vật liệu, hình dạng, công dụng, source IDs và sự phù hợp vùng/thời kỳ. Không dùng một món đồ hiện đại chỉ vì model dễ vẽ.
3. Phân biệt tĩnh/tương tác; nêu trạng thái cần dựng (đóng/mở, đầy/rỗng) và điểm tiếp xúc. Không hứa animation khi chỉ có ảnh tĩnh.
4. Giữ tỷ lệ cùng với phòng và chibi; bảo toàn state/asset version đã xuất hiện trong tập trước. Ánh sáng của prop tách lớp phải khớp môi trường.
5. Dùng asset chính xác theo id/version hoặc để null khi chưa tạo; yêu cầu ảnh có nền trong suốt đi qua artwork/cutout và duyệt, không bịa path.

## Kiểm định và lỗi

ID duy nhất; nguồn và object link tồn tại; kích thước dương; material/shape/function có nghĩa; không sao chép logo. Thiếu source quay visual-research; hình dạng sai chỉ sửa prop và cập nhật manifest, giữ các asset khác.

## Ví dụ

Lớp học: bàn học có mặt bàn, chân và chỗ ngồi dùng được; trạng thái kéo ghế không làm đổi ID của bàn; dùng lại cùng bản PNG đã duyệt.

Bộ đầu vào có cấu trúc: [`northern-house-2000.json`](../../../assets/environments/examples/northern-house-2000.json). Đây là fixture nháp, chưa phải nghiên cứu/ảnh đã nghiệm thu. Xem [contract và lệnh handoff](../../../docs/environment-design/CONTRACTS.md).
