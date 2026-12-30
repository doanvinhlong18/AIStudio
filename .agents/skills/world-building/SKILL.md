---
name: world-building
description: Lập World Bible và Location Registry cố định cho series từ nghiên cứu đã có; dùng trước khi vẽ layout hoặc mở rộng địa điểm qua nhiều tập.
---

# world-building

Phase `world-building` của AIStudio, do vai trò **creative** hiện có thực hiện. Kích hoạt khi yêu cầu phù hợp description hoặc workflow chỉ định phase này; không tạo agent khác.

## Input / output

- Input: Brief và handoff visual-research; world/location registry phiên bản trước nếu có.
- Trong runtime: `brief`, `handoffs`, `previous`, `visual_input_available`, `image_roles` khi có.
- Output: JSON `WorldBible`, khớp [`world-building.schema.json`](../../../schemas/environment/world-building.schema.json). Không thêm lời giải thích ngoài JSON khi runtime yêu cầu structured output.
- Handoff: đọc các version đầu vào, gửi `PhaseSubmission` với expected_version qua CLI/API; không ghi đè phase khác.

## Quy trình

1. Đọc nghiên cứu và phân biệt điều đã kiểm chứng với giả định. Giữ nguyên phạm vi vùng, thời kỳ và điều kiện sống trong brief.
2. Đặt ID lâu dài cho mỗi địa điểm. Nêu công năng, địa điểm nối kề và invariant kiến trúc/vật dụng; không lấy episode ID làm environment ID.
3. Giữ cửa ra vào, tuyến di chuyển, quan hệ phòng-sân-hành lang hợp lý. Không tạo lại thế giới chỉ vì chuyển tập hoặc đổi góc máy.
4. Dùng địa điểm sẵn có trước khi bổ sung. Thay đổi có chủ ý phải có version và ghi lý do; không sửa lịch sử tài nguyên đã duyệt.
5. Trả Location Registry có kết nối chỉ đến ID tồn tại. Quy tắc văn hóa phải gắn với nghiên cứu; không biến suy đoán thành dữ kiện.

## Kiểm định và lỗi

ID và liên kết địa điểm hợp lệ; đời sống/thiết bị phù hợp thời kỳ; không làm thay đổi ngoại hình nhân vật. Thiếu nghiên cứu thì quay visual-research; thiếu địa điểm liên quan thì bổ sung registry trước khi vẽ.

## Ví dụ

Một lớp học nối với hành lang và sân trường bằng các ID cố định; cửa vẫn dẫn ra cùng hành lang trong các tập tiếp theo.

Bộ đầu vào có cấu trúc: [`northern-house-2000.json`](../../../assets/environments/examples/northern-house-2000.json). Đây là fixture nháp, chưa phải nghiên cứu/ảnh đã nghiệm thu. Xem [contract và lệnh handoff](../../../docs/environment-design/CONTRACTS.md).
