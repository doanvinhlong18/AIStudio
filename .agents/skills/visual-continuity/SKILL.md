---
name: visual-continuity
description: Đối chiếu môi trường giữa góc máy, ánh sáng và tập phim bằng layout cùng asset version; dùng trước QA hoặc khi sửa một chi tiết đã xuất hiện.
---

# visual-continuity

Phase `visual-continuity` của AIStudio, do vai trò **quality** hiện có thực hiện. Kích hoạt khi yêu cầu phù hợp description hoặc workflow chỉ định phase này; không tạo agent khác.

## Input / output

- Input: World, Environment Specification, Prop Registry, Image Manifest và snapshot đã duyệt nếu có.
- Trong runtime: `brief`, `handoffs`, `previous`, `visual_input_available`, `image_roles` khi có.
- Output: JSON `ContinuityReport`, khớp [`visual-continuity.schema.json`](../../../schemas/environment/visual-continuity.schema.json). Không thêm lời giải thích ngoài JSON khi runtime yêu cầu structured output.
- Handoff: đọc các version đầu vào, gửi `PhaseSubmission` với expected_version qua CLI/API; không ghi đè phase khác.

## Quy trình

1. Xác nhận ảnh nào thực sự được đính kèm; liệt kê đúng id/version đã xem. Không có ảnh thì visual_input_available=false và ghi rõ chưa kiểm chứng thị giác.
2. Dùng object ID và tọa độ thế giới để đối chiếu cửa, cửa sổ, bàn ghế. Tính đến camera trước khi gọi một vật bị đảo vị trí; so màu/chất liệu sau khi xét ánh sáng.
3. Đối chiếu từng camera/variant thực có ảnh với baseline đã duyệt. Không tuyên bố đã xem góc máy chưa sinh hoặc suy ra bằng chứng chỉ từ prompt.
4. Liệt kê camera/object IDs đã kiểm, sai lệch kèm asset ID và bằng chứng cụ thể. Ưu tiên tái sử dụng và sửa một layer/prop; không yêu cầu sinh lại toàn bộ.
5. Trả issue category continuity/perspective/physics/culture phù hợp để server gán phase sửa; không tự phê duyệt hoặc sửa trực tiếp ảnh lịch sử.

## Kiểm định và lỗi

Không claim ảnh chưa xem; không nhầm đổi camera với đổi mặt bằng; material và quan hệ không gian giữ nguyên; ghi coverage chưa kiểm. Nếu baseline thiếu, nêu giới hạn thay vì bịa một baseline.

## Ví dụ

Hai góc lớp học: cửa vẫn ở cùng bức tường trong world layout; đèn đổi nhiệt độ màu nhưng số cửa sổ và vị trí bảng không đổi.

Bộ đầu vào có cấu trúc: [`northern-house-2000.json`](../../../assets/environments/examples/northern-house-2000.json). Đây là fixture nháp, chưa phải nghiên cứu/ảnh đã nghiệm thu. Xem [contract và lệnh handoff](../../../docs/environment-design/CONTRACTS.md).
