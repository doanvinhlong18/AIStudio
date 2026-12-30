# Sprite-gen trong AIStudio

Đã tích hợp `aldegad/sprite-gen` **4.8.0**, commit `594923f5a704735f58bd7d4e7877a57fcd6bff4f`, giấy phép Apache-2.0. Nguồn và SHA-256 archive nằm trong [manifest](../tools/spritegen-manifest.json). Studio dùng CLI để tách nền, chuẩn hóa ảnh và kiểm tra bản nháp; giữ Remotion để dựng video và Piper để đọc lời kể.

## Năm mẫu nhân vật chưa đặt danh tính

Bộ `output/imagegen/cast-neutral-v1` bổ sung **Nam 01, Nam 02, Nam 03, Nữ 01, Nữ 02**. Đây là nhãn thiết kế tạm, không có tên riêng, nghề nghiệp hoặc vai trò trong truyện. Mỗi mẫu có một tư thế đứng nghỉ, PNG nền trong suốt, ảnh gốc, mô tả và metadata nguồn. Nét vẽ lấy tham chiếu từ Bình; ngoại hình là thiết kế mới. Các mẫu mới đều chờ duyệt.

Máy cài mới nhận bộ mẫu từ file đã lưu, không gọi AI. Để thêm vào workspace đã có, chạy `.venv\Scripts\python.exe scripts/create_neutral_cast.py --install`; công cụ không ghi đè thiết kế hay trạng thái duyệt đã tồn tại. `--queue` là thao tác tạo năm ảnh qua 9Router, có dùng hạn mức; `--export` lưu bộ ảnh và bảng xem chung sau khi worker hoàn tất. Yêu cầu được định danh cố định nên chạy lại không tạo thêm lượt gọi hoặc nhân vật trùng.

API tạo nhân vật mới dùng `kind: sprite`, `new_character: {id, name}` và không truyền `sprite`. `reference` ở chế độ này chỉ tham chiếu phong cách. Worker tạo nhân vật và ảnh chuẩn trong cùng một giao dịch sau khi PNG đã được kiểm tra; kết quả chưa được tự duyệt. Các tư thế của nhân vật đã có tiếp tục dùng `sprite.character` và giữ ngoại hình theo ảnh chuẩn.

## Dàn nhân vật hiện tại

Studio khởi tạo Bình dạng sticker PNG: ảnh chuẩn đứng nghỉ và ảnh vui/vẫy tay, cùng năm mẫu chưa đặt danh tính ở trên. Tất cả dùng nét vẽ minh họa, viền kem và bảng màu ấm; không ghép từ body/tóc/áo SVG. Máy mới vẫn cần duyệt bộ mẫu; máy đã duyệt giữ nguyên trạng thái duyệt khi chuyển đổi.

Để chuyển một thư viện SVG cũ sang dàn mới, dừng studio rồi chạy `.venv\Scripts\python.exe scripts/adopt_sticker_cast.py` và khởi động lại. Lệnh tạo backup SQLite trong `data/runtime`, phát hành phiên bản Bình độc lập và lưu phong cách mới cho series. Các nhân vật SVG và chi tiết cơ thể/tóc/áo/biểu cảm được đưa ra khỏi thư viện đang dùng và catalog AI; chạy setup hoặc khởi động lại không đưa chúng trở lại. Phiên bản và video lịch sử được giữ để tham chiếu cũ không hỏng. Lệnh có thể chạy lại, không gọi AI hoặc tạo thêm version trùng.

Trang chủ, preview và danh sách chọn dùng dàn hiện tại. Một bản nháp còn tham chiếu nhân vật đã ngừng sử dụng sẽ lập lại storyboard khi người dùng tiếp tục sản xuất; kịch bản/lời kể đã duyệt được giữ. Trong trình sửa cảnh cũng có thể chọn nhân vật hiện tại và tư thế PNG trực tiếp. Yêu cầu tạo tư thế không chỉ định tham chiếu sẽ tự dùng ảnh chuẩn của nhân vật, giữ nét vẽ và ngoại hình nhất quán.

## Cài và chạy

Setup thông thường cài luôn công cụ vào `.runtime/spritegen-venv`. Đây là môi trường riêng vì sprite-gen cần Pillow 13, còn studio dùng Pillow 12. Không cài global, không sửa Codex global và không cài GPU/video model.

```powershell
# Dành cho máy đã cài studio
.\.venv\Scripts\python.exe scripts/setup_spritegen.py

# Máy mới: setup.ps1 cài cả studio và sprite-gen
.\scripts\setup.ps1 -InstallPrerequisites
```

Archive khoảng 64 MB được ghim commit và kiểm checksum trước khi pip cài. Dependency Python của công cụ được ghim trong `requirements-spritegen.lock`. Có thể bỏ công cụ khi chỉ phát triển phần khác bằng `-SkipSpritegen` / `--skip-spritegen`.

## Tạo nhân vật mới từ mô tả

Mở **Thư viện → Xưởng hình ảnh → Nhân vật mới**. Viết một đoạn mô tả tự nhiên: vai trò hoặc nghề trong câu chuyện, độ tuổi, dáng người, gương mặt, tóc, trang phục, màu sắc, vật dụng cần có và tính cách thể hiện qua ngoại hình. Chọn 1–4 bản nháp rồi bấm **Tạo bản nháp**. Xưởng tạo từng ảnh đầy đủ độc lập; chưa có nhân vật hay tài nguyên nào được thêm vào thư viện ở bước này.

Xem các bản nháp và chọn một mẫu. Xưởng sẽ dùng chính file ảnh đã chọn để tách nền, không gọi model thêm lần nữa. Kiểm tra đường viền, khuôn mặt, bàn chân và vật dụng; sau đó bấm **Duyệt và dùng nhân vật** để cho phép dùng nhân vật PNG mới trong tập phim. Nếu chưa đạt, giữ mẫu ở trạng thái chờ duyệt để xem xét tiếp. Nhân vật mới không bắt buộc phải dựa trên An/Bình. Ảnh tham chiếu tùy chọn chỉ hướng dẫn kỹ thuật minh họa, còn role và ngoại hình trong mô tả của bạn là ràng buộc thiết kế.

## Tạo nhân vật hoặc bối cảnh từ ảnh tải lên

Trong **Nhân vật mới** hoặc **Bối cảnh**, bấm **Tải ảnh lên** để chọn PNG, JPEG hoặc WebP (tối đa 18 MB, 16 megapixel, cạnh tối đa 8192 px). Xem ảnh trước, đổi hoặc bỏ ảnh ngay trong form. Ảnh được chuẩn hóa thành PNG và lưu riêng; thao tác tải lên chưa gọi model hay thêm asset vào thư viện.

- **Tạo bản nháp từ ảnh:** thêm mô tả những gì muốn đổi. Với nhân vật, chọn giữ ngoại hình trong ảnh hoặc chỉ học phong cách. Mỗi bản nháp dùng quota của engine đang cấu hình; ảnh đầu vào được chụp lại theo job để retry không đổi tham chiếu. Không bắt buộc nhập mô tả nếu đã có ảnh.
- **Dùng ảnh này:** nhập chính ảnh đó, không tạo ảnh bằng AI. Với nhân vật, tạo một bản nháp, chọn rồi tách nền/duyệt như luồng thường; nên dùng PNG trong suốt hoặc nền màu phẳng. Với bối cảnh, ảnh được chuẩn hóa và lưu thành asset chờ duyệt, không tách nền.

Ảnh tải lên có mã checksum, không nhận URL/file path tùy ý. Ảnh tham chiếu không buộc phải là nhân vật đã có trong thư viện. Bản gốc, tham chiếu và metadata của kết quả được đưa vào hàng đợi R2 khi tính năng tự lưu đang bật.

## Tạo tư thế cho nhân vật đã có

Chọn **Tư thế & biểu cảm** khi muốn giữ một nhân vật hiện tại. Luồng này yêu cầu nhân vật và ảnh chuẩn cụ thể, rồi mới tạo pose mới theo `sprite.character`.

## Sử dụng trong dashboard

1. Mở **Thư viện → Xưởng hình ảnh**. Chọn bối cảnh, đạo cụ hoặc nhân vật/tư thế PNG.
2. Nhập tên, ID, mô tả mỹ thuật và tag. Với sprite, chọn đúng phiên bản nhân vật, biểu cảm và tư thế.
3. Tạo ảnh đầu tiên qua 9Router hoặc **Nhập ảnh có sẵn**. Ảnh nhập không gọi AI. Sprite/đạo cụ cần nền magenta hoặc xanh lá phẳng, khác màu nhân vật; PNG đã có alpha cũng dùng được.
4. Xem ảnh gốc và ảnh xử lý, kiểm tra bàn tay, nét mặt, viền và vị trí bàn chân. Duyệt tài nguyên trên thẻ thư viện khi đạt yêu cầu.
5. Tạo tư thế tiếp theo bằng cách chọn PNG đã chốt trong **Ảnh tham chiếu**. Mỗi lần tạo khác dùng **Tạo biến thể khác**. Cùng ID tạo version mới, không ghi đè version cũ.
6. Trong storyboard của tập phim, chọn bối cảnh và **Hình nhân vật** cho từng diễn viên rồi **Lưu hình ảnh / diễn xuất**. Sprite cố định biểu cảm/tư thế; chọn sprite khác để đổi. Chọn bản chưa duyệt sẽ đưa tập phim về điểm duyệt tài nguyên.

Mô tả nền nên ghi rõ góc máy, phối cảnh, hướng sáng và vùng sàn trống cho nhân vật. Giữ ảnh tham chiếu và bảng màu chung cho series. Một ảnh đẹp vẫn cần xem lại khi ghép vào cảnh.

## Model và tài khoản

```dotenv
STUDIO_ROUTER_URL=http://127.0.0.1:20128/v1
STUDIO_ROUTER_KEY=your-own-router-key
STUDIO_IMAGE_MODEL=cx/gpt-image-2
```

Đường ảnh dùng riêng 9Router đã cấu hình, kể cả khi runtime viết kịch bản là `native`. Không cần OpenAI API key riêng. Tài khoản provider phải có quyền tạo ảnh; hạn mức vẫn áp dụng. Studio không tự đổi provider hoặc phương thức đăng nhập khi có lỗi.

Request tạo ảnh và ảnh tham chiếu đều dùng `POST /v1/images/generations?response_format=binary`. Tham chiếu là trường JSON `image` dạng data URL; size của request tham chiếu là `auto`. Không dùng endpoint multipart `/images/edits` của OpenAI cho 9Router. Studio kiểm ảnh và kích thước thực tế thay vì tin kích thước yêu cầu. Phản hồi JSON cần `b64_json`; studio không tự tải URL ảnh bên ngoài.

Sprite-gen chỉ nhận file local và môi trường không có key/token. Các lệnh sinh ảnh/video hoặc đăng nhập của upstream không được gọi. Hướng dẫn cho agent dự án: [sprite-art/SKILL.md](../skills/sprite-art/SKILL.md).

## Độ bền và phiên bản

- Hàng đợi ảnh lưu trong SQLite `artwork_jobs`; API và worker vẫn là hai tiến trình riêng.
- Chạy một tác vụ ảnh mỗi lần; lượt gọi ảnh dùng chung semaphore Codex của worker. Đóng dashboard không dừng công việc.
- Mỗi yêu cầu có idempotency key. Gửi lại cùng key/nội dung trả cùng job; đổi nội dung cùng key bị từ chối.
- Ảnh gốc được ghi xong bằng rename trước khi xử lý. Khởi động lại sau bước này tái sử dụng ảnh, không gọi model thêm.
- Nếu bị ngắt lúc đang gọi model và chưa có file, job chuyển lỗi để người dùng chủ động thử lại: gateway có thể đã dùng quota. Không gửi lại mù hoặc chuyển provider.
- PNG cuối lưu theo SHA-256 trong `data/library/images`. Metadata kiểm checksum, kích thước và alpha; bản nháp chưa được phép vào tập phim đã duyệt.
- Công bố version mới và kết quả job trong cùng giao dịch SQLite. Sửa cảnh hủy duyệt video phụ thuộc; các cảnh khác giữ cache.
- `/api/artwork/jobs/{id}/provenance` cung cấp prompt, nguồn, model yêu cầu, kích thước gốc/cuối và bản sprite-gen. File này không chứa key.

## Phạm vi chuyển động

Đợt này hỗ trợ PNG cho background/đạo cụ và sprite toàn thân theo từng tư thế, điểm gắn bàn chân, bóng tiếp xúc và chuyển động thở nhẹ. Các tư thế `wave`, `walk`, `sit` là **ảnh tư thế**, chưa phải chu kỳ chuyển động. Renderer còn đọc rig SVG cho dữ liệu kiểm thử/lịch sử; dàn nhân vật đang dùng không có rig SVG và không tự fallback sang mẫu cũ.

Chưa tích hợp atlas nhiều frame, video Grok/Higgsfield, RIFE hoặc lip sync. Những demo upstream dùng các thành phần đó không đại diện cho phạm vi hiện tại. Không yêu cầu thêm tài khoản/model để dùng các chức năng vừa tích hợp.

## Kiểm thử

```powershell
npm test
npm run typecheck
npm run build

# Dùng ảnh mẫu đã có trong repo; không gọi AI, render clip 10 giây riêng
.\.venv\Scripts\python.exe scripts/verify_artwork.py

# Xếp hai ảnh mẫu chưa duyệt vào thư viện thật
.\.venv\Scripts\python.exe scripts/verify_artwork.py --publish

# Chỉ khi muốn dùng quota tạo ảnh thử lần đầu
.\.venv\Scripts\python.exe scripts/verify_artwork.py --live
.\.venv\Scripts\python.exe scripts/verify_artwork_reference.py --live
```

Probe giữ kết quả trong `.runtime/artwork-validation`; chạy lại tái sử dụng job đã xong. Lệnh reference dùng ảnh đứng nghỉ làm tham chiếu để tạo tư thế vẫy tay. Job lỗi không tự gửi lại; `--retry` là lựa chọn gửi lại rõ ràng. Clip kiểm thử có âm thanh im lặng, 300 frame/30 fps, H.264/AAC 1080×1920; AAC có thể thêm khoảng đệm nhỏ vào thời lượng container.

Các ảnh Bình đứng nghỉ/vẫy tay trong `output/imagegen` là ví dụ **chưa duyệt mỹ thuật**. Kiểm thử kỹ thuật không tự duyệt thư viện hoặc thay hình trong các tập cũ.

Nguồn upstream: [repo](https://github.com/aldegad/sprite-gen), [hướng dẫn công cụ](https://github.com/aldegad/sprite-gen/blob/594923f5a704735f58bd7d4e7877a57fcd6bff4f/SKILL.md), [Apache-2.0](https://github.com/aldegad/sprite-gen/blob/594923f5a704735f58bd7d4e7877a57fcd6bff4f/LICENSE).
