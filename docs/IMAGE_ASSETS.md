# Tạo ảnh qua 9Router, không cần OpenAI API key riêng

## Hướng đã kiểm chứng

9Router trên máy triển khai cung cấp `GET /v1/models/image`, có model `cx/gpt-image-2`. Một ảnh nền mẫu đã tạo thành công qua `POST /v1/images/generations?response_format=binary` bằng provider Codex đang kết nối. Xác thực bằng key 9Router trong `.env`; không gửi key đó thẳng tới api.openai.com.

Đây là khả năng của provider/gateway đang cài, không phải bảo đảm mọi phiên bản 9Router hoặc mọi tài khoản đều hỗ trợ. Tài liệu skill yêu cầu ChatGPT Plus/Pro cho provider Codex. Việc tạo ảnh vẫn chịu hạn mức tài khoản; không nên coi là không giới hạn.

Skill đáng dùng: [decolua/9router — 9router-image](https://skills.sh/decolua/9router/9router-image). Đây là skill trong repo gốc của 9Router. Lệnh cài nếu muốn nạp vào agent:

```sh
npx skills add decolua/9router@9router-image
```

Chỉ đọc danh sách và thông số model trước khi chọn:

```text
GET /v1/models/image
GET /v1/models/info?id=cx/gpt-image-2
```

Request tạo một ảnh có các trường `model`, `prompt`, `n`, `size`, `quality` và `output_format`. Chỉ dùng thông số gateway/model báo hỗ trợ. Cần kiểm tra định dạng và kích thước ảnh thực tế; chúng có thể khác kích thước yêu cầu.

## Nền mẫu để duyệt mỹ thuật

- [Ảnh gốc](../output/imagegen/vietnamese-room-v2.png): ảnh được model trả về, 1051×1496.
- [Bản xem trước 9:16](../output/imagegen/vietnamese-room-v2-portrait.png): crop giữa và resample thành 1080×1920, không gọi model thêm.
- [Prompt đầy đủ](../output/imagegen/vietnamese-room-v2.prompt.txt).
- [Metadata](../output/imagegen/vietnamese-room-v2.metadata.json): model, chất lượng, kích thước thực tế và trạng thái duyệt.

Mục tiêu mỹ thuật: căn phòng kiểu Việt Nam, phối cảnh sàn và tỷ lệ đồ đạc hợp lý, màu vàng ấm/xanh trầm/gỗ tự nhiên, chất liệu có chọn lọc, ánh sáng một hướng và vùng sàn trống để nhân vật diễn. Ảnh không có chữ hoặc nhân vật.

Đây là mẫu **chờ duyệt**, chưa thay nền trong các tập cũ. Renderer hiện hỗ trợ background PNG, sprite trong suốt và bóng tiếp xúc; thư viện giữ phiên bản cụ thể. [Hướng dẫn tích hợp sprite-gen](SPRITE_ART.md) mô tả cách nhập/tạo, duyệt và chọn ảnh cho từng cảnh. Lớp che khuất và chu kỳ hoạt hình nhiều frame là phần mở rộng sau.

## Skill dựng video

[remotion-best-practices](https://skills.sh/remotion-dev/skills/remotion-best-practices) là bộ hướng dẫn chính thức của Remotion, hữu ích cho bố cục, chuyển động, caption và preview. Skill này không tự tạo tranh nền.

```sh
npx skills add remotion-dev/skills@remotion-best-practices
```

Skill là hướng dẫn cho agent. Model/provider thực hiện tạo ảnh; cài skill không tự cấp tài khoản, quota hoặc quyền truy cập. Chưa cần cài ComfyUI vào máy đang dùng Intel UHD Graphics 630 để giải quyết nhu cầu này; 9Router đã có đường tạo ảnh phù hợp hơn với cấu hình hiện có.
