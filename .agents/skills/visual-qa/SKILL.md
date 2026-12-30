---
name: visual-qa
description: Đánh giá lỗi hình ảnh môi trường, điểm chất lượng có trọng số và phase sửa; chỉ chấm khi có ảnh thực, luôn cần duyệt thủ công sau gate.
---

# visual-qa

Phase `visual-qa` của AIStudio, do vai trò **quality** hiện có thực hiện. Kích hoạt khi yêu cầu phù hợp description hoặc workflow chỉ định phase này; không tạo agent khác.

## Input / output

- Input: Research, Art Direction, Environment, Props, Image Manifest và Continuity Report; ảnh và tham chiếu chibi thực.
- Trong runtime: `brief`, `handoffs`, `previous`, `visual_input_available`, `image_roles` khi có.
- Output: JSON `EnvironmentQA`, khớp [`visual-qa.schema.json`](../../../schemas/environment/visual-qa.schema.json). Không thêm lời giải thích ngoài JSON khi runtime yêu cầu structured output.
- Handoff: đọc các version đầu vào, gửi `PhaseSubmission` với expected_version qua CLI/API; không ghi đè phase khác.

## Quy trình

1. Kiểm tra có ảnh thực cho đúng asset versions và coverage. Không có ảnh: visual_input_available=false, scores=null; ghi missing-input, không chấm điểm dựa vào mô tả.
2. Kiểm tra phối cảnh, tỷ lệ, kiến trúc, điểm tựa/trọng lực, bóng/nguồn sáng, hình dạng, chữ, vật thừa hoặc lơ lửng; đối chiếu nguồn Việt Nam và thời kỳ.
3. Kiểm tra nhân vật vẫn nổi rõ, chân chạm nền hợp lý, scale không bị mâu thuẫn và màu/độ chi tiết hài hòa với chibi cố định.
4. Chấm sáu trục 0-100: realism, consistency, spatial_logic, cultural_accuracy, composition_lighting, character_harmony. Server áp trọng số 25/25/15/15/10/10 và ngưỡng 85, không tin trường passed do model tự khai.
5. Mỗi lỗi có category, severity, asset/object ID và evidence. Lỗi nghiêm trọng phải sửa bất kể tổng điểm; trả về đúng phase chịu trách nhiệm. Giữ các asset không bị ảnh hưởng.
6. Điểm AI chỉ là trợ giúp; không tự duyệt, không ghi human_approved=true và không đổi approved của tài nguyên.

## Kiểm định và lỗi

Danh sách ảnh kiểm đúng; điểm đủ sáu tiêu chí; evidence cụ thể, không giả quan sát; mọi lỗi major/critical chặn gate. Thiếu quyền/engine/vision thì ghi blocker, không tự thay engine hoặc bỏ qua human review.

## Ví dụ

Một chân bàn lơ lửng: ghi physics/critical, object_id=desk và asset_id cụ thể. Điểm tổng 99 vẫn không được thông qua; sửa layout/ảnh đúng vị trí trước rồi chạy lại continuity/QA.

Bộ đầu vào có cấu trúc: [`northern-house-2000.json`](../../../assets/environments/examples/northern-house-2000.json). Đây là fixture nháp, chưa phải nghiên cứu/ảnh đã nghiệm thu. Xem [contract và lệnh handoff](../../../docs/environment-design/CONTRACTS.md).
