# Mục tiêu chất lượng thoại

Hai mẫu VieNeu A/B hiện là bài thử kỹ thuật, **chưa đạt yêu cầu về độ tự nhiên/nhấn nhá của người dùng**. Không dùng kết quả kiểm tra định dạng hoặc cache làm bằng chứng chất lượng nghe; không tự chọn chúng làm mặc định cho nhân vật.

Giữ giọng nhất quán và diễn xuất là hai yêu cầu cùng cần đạt. Khóa preset/model giúp nhân vật không đổi tiếng giữa các tập; engine còn phải thể hiện được ý câu, điểm nhấn, ngập ngừng, cười nhẹ và nhịp đáp lời. Chỉnh pitch/tốc độ hậu kỳ hoặc thêm dấu câu không bảo đảm giải quyết được ngữ điệu máy đọc. VieNeu v3 Turbo lấy style từ preset, không có lệnh style riêng hiệu lực để điều khiển các yếu tố này.

## Ứng viên để nghe thử tiếp: VoxCPM2

Đã đọc tài liệu chính thức, chưa cài/chạy model này trong studio:

- [Model card OpenBMB/VoxCPM2](https://huggingface.co/openbmb/VoxCPM2): hỗ trợ 30 ngôn ngữ gồm tiếng Việt, tạo giọng từ mô tả và điều khiển cảm xúc/tốc độ/cách nói bằng hướng dẫn; Apache-2.0.
- Model 2B, đầu ra 48 kHz. Model card nêu khoảng 8 GB VRAM cho đường PyTorch; số đo tốc độ upstream dùng RTX 4090, không áp dụng cho máy Intel UHD 630 hiện tại.
- [Repo chính thức](https://github.com/OpenBMB/VoxCPM) có lựa chọn CPU. Bản C++ [llama.cpp-omni](https://github.com/tc-mb/llama.cpp-omni) được upstream dẫn cho GGUF CPU/Vulkan/CUDA. Chưa benchmark CPU/Windows của studio.
- Bộ GGUF được upstream dẫn: [DennisHuang648/VoxCPM2-GGUF](https://huggingface.co/DennisHuang648/VoxCPM2-GGUF), revision đã đọc `169f64d8b98bbaab1761e4ca3a83e6af653456cc`: BaseLM Q8 khoảng 1.73 GB và Acoustic F16 khoảng 1.83 GB. Chưa tải weights hoặc cài ứng dụng Comni; release hiện tìm thấy là bộ cài desktop, không phải một CLI Windows độc lập đã kiểm chứng.
- Hướng dẫn tạo giọng/cảm xúc là khả năng được upstream công bố, **chưa phải xác nhận chất lượng tiếng Việt hoặc độ giống phong cách video tham chiếu**.
- Đã thử gọi demo chính thức ẩn danh với câu thoại gốc và hướng dẫn diễn xuất, không có audio tham chiếu. Demo trả `Queue is full` trước khi sinh audio; chưa có mẫu VoxCPM2 hợp lệ để nghe đánh giá.

Qwen3-TTS và CosyVoice3 cũng có điều khiển ngữ điệu, nhưng danh sách ngôn ngữ công bố trong model card đã đọc không có tiếng Việt. Không chọn chỉ vì demo tiếng Anh/Trung nghe tự nhiên.

## Bài nghe cần vượt qua trước khi đổi engine

1. Cùng một giọng nói ba cách: nói bình thường, thắc mắc và trêu nhẹ. Nhận diện nhân vật phải giữ nguyên.
2. Cùng một câu hỏi/đáp nam–nữ: nhấn đúng ý, không đều đều, không nói cả chỉ dẫn diễn xuất, không nuốt chữ cuối và không ngắt giữa cụm từ.
3. Duyệt riêng màu giọng và khả năng diễn xuất. Sau khi chốt mới lưu mẫu giọng chuẩn/preset cùng model revision vào hồ sơ cố định.
4. Thử cảnh dài hơn và chạy lại từ cache, rồi mới dùng cho tập sản xuất. Không tự ghi trạng thái người dùng đã duyệt.

Nếu dùng voice design, cần lưu mẫu chuẩn đã duyệt để neo giọng cho nhân vật, thay vì tạo lại một giọng mới từ mô tả mỗi lượt. Chỉ dẫn diễn xuất gắn với từng lượt thoại; danh tính giọng gắn với nhân vật. Dùng mẫu giọng tổng hợp gốc hoặc audio do người dùng cung cấp/được phép dùng; chưa sao chép giọng từ video tham chiếu.
