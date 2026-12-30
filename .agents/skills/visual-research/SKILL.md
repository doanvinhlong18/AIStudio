---
name: visual-research
description: Tìm và kiểm chứng ảnh tham chiếu kiến trúc, đời sống Việt Nam theo vùng và thời kỳ trước khi thiết kế bối cảnh; tạo Research Manifest và Reference Board.
---

# visual-research

Phase `visual-research` của AIStudio, do vai trò **creative** hiện có thực hiện. Kích hoạt khi yêu cầu phù hợp description hoặc workflow chỉ định phase này; không tạo agent khác.

## Input / output

- Input: Brief về vùng, thời kỳ, chức năng địa điểm; các nguồn hoặc ảnh được người dùng cung cấp.
- Trong runtime: `brief`, `handoffs`, `previous`, `visual_input_available`, `image_roles` khi có.
- Output: JSON `ResearchManifest`, khớp [`visual-research.schema.json`](../../../schemas/environment/visual-research.schema.json). Không thêm lời giải thích ngoài JSON khi runtime yêu cầu structured output.
- Handoff: đọc các version đầu vào, gửi `PhaseSubmission` với expected_version qua CLI/API; không ghi đè phase khác.

## Quy trình

1. Tách câu hỏi thành kiến trúc, sinh hoạt, vật dụng, vùng miền và thời kỳ. Mỗi kết luận phải có source ID; danh tính máy/ngôn ngữ giao diện không phải bằng chứng.
2. Tìm nguồn bảo tàng, tư liệu có niên đại, ảnh thực tế có tác giả; dùng `scripts/research_environment_references.py` để tìm ứng viên Commons. Một ảnh chụp năm 2020 không tự chứng minh căn nhà năm 2000.
3. Mở trang nguồn, xem ảnh và ghi tác giả, ngày truy cập, giấy phép cùng URL điều khoản. Tách quyền tham khảo khỏi quyền đưa ảnh vào phim. Không đánh dấu verified chỉ vì URL trả 200.
4. Đối chiếu từng chi tiết với địa phương và thời kỳ cụ thể. Khi không đủ căn cứ, giữ confidence=uncertain và ghi unknowns; không bịa trích dẫn, ảnh, tác giả hay giấy phép.
5. Reference Board là danh sách source ID trỏ tới các ảnh/trang thực có thể xem. Chỉ lưu bản sao được phép vào assets/references/ hoặc data/environments/; giữ credit cạnh ảnh.

## Kiểm định và lỗi

Kiểm tra source ID không trùng; mọi claim và board item có nguồn; niên đại và địa phương có căn cứ; quyền dùng ảnh được ghi riêng. Nếu web/ảnh không truy cập được, ghi blocker và chuyển handoff chưa xác minh; không tự duyệt nguồn.

## Ví dụ

Nhà nông thôn Bắc Bộ khoảng năm 2000: kiểm tra mái ngói, cửa, nền sân và đồ gia dụng theo ảnh tư liệu từng địa phương; không gán chung kiến trúc một vùng cho mọi tỉnh.

Bộ đầu vào có cấu trúc: [`northern-house-2000.json`](../../../assets/environments/examples/northern-house-2000.json). Đây là fixture nháp, chưa phải nghiên cứu/ảnh đã nghiệm thu. Xem [contract và lệnh handoff](../../../docs/environment-design/CONTRACTS.md).
