# Kho video và lưu media lên Cloudflare R2

## Kho video hiện tại

Mở **Thiết lập → Lưu trữ R2** để nhập hoặc đổi cặp khóa. Dashboard và CLI dùng chung cấu hình `.env.r2` của nhánh remote, giữ `R2_ACCOUNT_ID`, `R2_BUCKET`, `R2_ENDPOINT`, `R2_REGION`, `R2_KEY_PREFIX` và `R2_PUBLIC_BASE_URL`. Không đưa khóa vào Git. Máy mới cần nhập khóa hoặc tự chuẩn bị file cấu hình riêng.

Video mới dùng hàng đợi riêng: chỉ nhận bản đạt QA và đang chờ duyệt video cuối hoặc đã duyệt. Tải đủ MP4/thumbnail/SRT/metadata/timeline, kiểm tra size và SHA-256 metadata, rồi mới công bố manifest. Các file đặt trong `R2_VIDEO_PREFIX/<video-id>/`; mặc định `R2_KEY_PREFIX/videos`. Một số file rỗng không được nhận vào bundle.

Các tùy chọn thêm trong `.env.r2`: `R2_VIDEO_AUTO_UPLOAD=true`, `R2_PRUNE_LOCAL=true`, `R2_VIDEO_PREFIX=ai-studio/videos`. Khi chưa có `R2_VIDEO_AUTO_UPLOAD`, ứng dụng dùng `STUDIO_R2_AUTO_UPLOAD` từ `.env`. Lưu ở giao diện kiểm tra quyền ghi, đọc và xóa trước khi thay cấu hình. `R2_PRUNE_LOCAL` chỉ dọn MP4, thumbnail, SRT sau khi xác minh; giữ metadata/timeline, script, rig, audio/cache và tài nguyên để chỉnh sửa.

**Kho video** có tìm kiếm, xem một video được chọn, tải từng file, đồng bộ từ máy khác, trạng thái upload và xóa. Xem/tải dùng link ký riêng tư có hạn; không yêu cầu public bucket. Xóa cần xác nhận, dọn từng key của bundle và kiểm tra đã mất trên R2 trước khi ẩn khỏi kho. Lỗi giữ trạng thái để thử lại; tombstone ngăn worker tạo lại bản đã xóa. Dừng worker không làm mất hàng đợi.

Phần **Video lưu bằng phiên bản trước** giữ khả năng đọc/phát/tải các manifest `files/<sha>/...` trên remote. Đây là dữ liệu lưu bằng định dạng cũ, chưa chuyển thành bundle mới; không tự xóa hay đổi key của các file cũ dùng chung với thư viện. API `/api/storage/r2/videos` vẫn phục vụ các bản này. API `/api/video-library` quản lý bundle mới.

Đồng bộ ảnh/audio/scene-preview của nhánh remote vẫn theo `STUDIO_R2_AUTO_UPLOAD` như bên dưới. Video xuất cuối dùng duy nhất hàng đợi bundle, tránh upload kép và tránh tạo lại video đã xóa. Duyệt hình/cảnh/video vẫn là thao tác riêng của người dùng.

## Đồng bộ media nguồn từ phiên bản trước

Studio giữ bản local để dựng/xem media, đồng thời tự tải bản mới lên bucket R2 khi bật tính năng. Dùng khóa S3 có quyền **Object Read & Write** với đúng bucket; có thể dùng khóa đã có.

## Cấu hình

Chạy trong thư mục repo:

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File scripts/setup_r2.ps1
.\.venv\Scripts\python.exe scripts/r2_storage.py configure --account-id YOUR_ACCOUNT_ID --bucket YOUR_BUCKET --public-url https://YOUR_PUBLIC_DOMAIN --prompt-credentials
```

Nhập khóa tại terminal, không truyền trong command line hoặc chat. File `.env.r2` được Git bỏ qua, gồm `R2_ACCOUNT_ID`, `R2_BUCKET`, `R2_ENDPOINT`, `R2_REGION=auto`, `R2_ACCESS_KEY_ID`, `R2_SECRET_ACCESS_KEY`, `R2_PUBLIC_BASE_URL` (tùy chọn), `R2_KEY_PREFIX=ai-studio`. Endpoint là `https://YOUR_ACCOUNT_ID.r2.cloudflarestorage.com`, không chứa bucket. Công cụ không thay đổi thiết lập public của bucket.

Bật `STUDIO_R2_AUTO_UPLOAD=true` trong `.env`, rồi khởi động lại studio. `setup.py` cài SDK theo `requirements-r2.lock` vào `.venv`; `setup_r2.ps1` dành cho máy đã cài studio.

## Nội dung được lưu

- Ảnh mới/ảnh nhập sau xử lý: PNG thư viện, ảnh gốc, provenance, metadata asset/nhân vật.
- Âm thanh lời kể/đối thoại mới và metadata tương ứng.
- Video hoàn tất render: MP4, thumbnail, SRT, timeline; metadata QA và bản ghi tập được thêm khi lưu kết quả QA.
- Thay đổi metadata thư viện qua đường lưu thông thường tạo manifest theo nội dung.

Object nằm dưới `R2_KEY_PREFIX/files/<sha256>/<filename>` và `R2_KEY_PREFIX/manifests/<kind>/<sha256>.json`. Manifest liên kết ID/version, đường dẫn local và key file tương đối với prefix. Hash ngăn các máy ghi đè nội dung khác nhau có cùng tên. Upload giữ nguyên trạng thái duyệt.

Hàng đợi lưu trong SQLite local. File chờ được giữ tại `data/runtime/r2-spool` để render lại cùng revision không đổi nội dung đang chờ. Worker tải nền và tự thử lại khi lỗi, thời gian chờ tối đa 5 phút. S3 phải xác nhận kích thước và SHA-256 metadata trước khi ghi nhận thành công và xóa spool. File local gốc vẫn được giữ. Manifest chờ các file tham chiếu tải thành công.

Tính năng chỉ lưu media mới và metadata liên quan; không tự quét/đẩy toàn bộ lịch sử, không tải `.env`, khóa, model weights hay database nguyên khối. Không tìm hoặc nhập thư viện của máy khác. Khôi phục từ manifest cần luồng import riêng.

## Kiểm tra

```powershell
# Chỉ báo khóa đã có/chưa có, không in giá trị
.\.venv\Scripts\python.exe scripts/r2_storage.py status
# Tạo JSON nhỏ, xác minh quyền ghi/đọc rồi xóa object thử
.\.venv\Scripts\python.exe scripts/r2_storage.py check --write
# Xem đã tải/chờ tải, lỗi gần nhất và URL nếu có
Invoke-RestMethod http://127.0.0.1:8000/api/storage/r2
```

Worker phải đang chạy. Sự kiện `r2.uploaded`/`r2.retry` lưu trong lịch sử studio; lỗi không chứa request/header hay khóa. Tắt `STUDIO_R2_AUTO_UPLOAD` dừng tải và giữ hàng đợi để tiếp tục khi bật lại.

Khi cần tải một object chủ động:

```powershell
.\.venv\Scripts\python.exe scripts/r2_storage.py list --prefix ai-studio/
.\.venv\Scripts\python.exe scripts/r2_storage.py download YOUR_OBJECT_KEY
```

File tải về nằm trong `data/r2-downloads`, có kiểm tra byte count/checksum khi nguồn cung cấp, không ghi đè file đã tồn tại và không tự cập nhật thư viện.

## Màn Video của tôi

Màn hình đọc trạng thái hàng đợi của từng video và danh sách manifest trên R2. Video chỉ có trên R2 vẫn xem/tải được, kể cả từ máy khác; thao tác này không nhập hoặc thay thư viện local. Có tìm kiếm, lọc nơi lưu, chọn nguồn phát Máy này/R2 và nút Lưu lên R2/Thử tải lại cho video còn đủ file local.

Tải MP4, ảnh bìa, phụ đề và metadata từ nguồn đã chọn; nút Sao chép link R2 tạo link ký có hạn 15 phút. Khóa S3 chỉ ở backend. Danh sách R2 được lưu cache local để link vẫn hoạt động sau khi API khởi động lại; dùng Làm mới R2 để cập nhật các bản từ máy khác. Màn hình ban đầu đọc 100 manifest mới nhất, nút Xem thêm đọc tiếp tối đa 1.000 manifest.
