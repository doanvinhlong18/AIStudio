# Mầm — AI Animation Studio

**Viết trước, dựng sau:** mở **Biên kịch** để phát triển ý tưởng, dàn vai, địa điểm và từng cảnh; sửa cùng AI, lưu các phiên bản rồi chốt sang sản xuất. Bước viết chưa tạo hình hay giọng. [Cách dùng bàn biên kịch](docs/SCREENWRITING.md).

**Cách kể đề xuất:** người dẫn nam kể ngôi thứ ba ngoài hình, xen lời thoại do chính các nhân vật nói. Bàn viết có thứ tự lời dẫn/thoại; giọng dẫn được nghe duyệt và giữ riêng theo phiên bản. [Thiết lập và giới hạn](docs/NARRATED_DIALOGUE.md).

Studio hoạt hình chibi 2D: **nói yêu cầu → xem bản nháp → chọn bản bạn thích**. Màn hình chính là cuộc trò chuyện để tạo tập, thêm nhân vật/tư thế và sửa cảnh. Studio tự nối các bước viết, ghép hình, dựng và QA; bạn duyệt lời thoại, hình mới và video ngay bên cạnh. [Cách dùng màn hình sáng tạo](docs/STUDIO_WORKSPACE.md).

## Cài trên máy Windows mới

Mở PowerShell và chạy:

```powershell
git clone https://github.com/doanvinhlong18/AIStudio.git
cd AIStudio
powershell -NoProfile -ExecutionPolicy Bypass -File scripts/setup.ps1 -InstallPrerequisites
```

Nếu chưa có Git, cài bằng `winget install --id Git.Git --exact`, rồi mở lại PowerShell trước khi clone. Tham số `-InstallPrerequisites` cài những công cụ còn thiếu qua WinGet; trình cài có thể yêu cầu quyền admin hoặc xác nhận điều khoản. Nếu đã có đủ công cụ, chỉ cần `scripts/setup.ps1`.

**Một lệnh setup thực hiện:**

1. Kiểm tra Python **3.11**, Node.js **22–26** (khuyến nghị **24**), npm, FFmpeg và ffprobe.
2. Tạo `.venv` riêng; cài Python theo `requirements-build.lock` và `requirements.lock`.
3. Chạy `npm ci` theo `package-lock.json`, bao gồm Codex CLI **0.169.0** trong dự án.
4. Sinh hợp đồng TypeScript từ Pydantic; tải Chrome Headless Shell cho Remotion.
5. Tải giọng Việt Piper khoảng **63 MB**, kiểm tra kích thước và SHA-256 theo `models/voice-manifest.json`.
6. Tạo `.env` nếu chưa có, build dashboard và chạy kiểm tra công cụ cơ bản.
7. Cài sprite-gen đã ghim phiên bản trong môi trường riêng; không thay dependency của studio.

Cần Internet ở lần cài đầu; các nguồn tải là PyPI, npm, Hugging Face và máy chủ Chrome của Remotion. Piper chạy CPU, không yêu cầu GPU. Không cần tải model vào Git hay cài Codex global.

### Chọn cách kết nối Codex

**9Router — mặc định:** mở `.env` và điền endpoint, key riêng của máy đó và model alias có thật trong 9Router:

```dotenv
STUDIO_RUNTIME=router
STUDIO_ROUTER_URL=http://127.0.0.1:20128/v1
STUDIO_ROUTER_KEY=your-own-key
STUDIO_CODEX_MODEL=cx/gpt-6.3-astra
```

Model trên là ví dụ; dùng đúng alias gateway của bạn cung cấp. Nếu 9Router đã được cài trên cùng máy, có thể dùng:

```powershell
.\.venv\Scripts\python.exe scripts/connect_router.py --list
.\.venv\Scripts\python.exe scripts/connect_router.py --model cx/gpt-6.3-astra
```

Công cụ đọc một key đang tồn tại, đang bật và không bị hạn chế trong dữ liệu 9Router của tài khoản Windows hiện tại; chỉ ghi `.env` của studio, không in key và không thay đổi 9Router. Không chạy tự động trong setup.

**Đăng nhập Codex trực tiếp — không cần 9Router:**

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File scripts/setup.ps1 -Runtime native
npm exec -- codex login
```

Việc đăng nhập do bạn hoàn tất trên máy mới. Setup không sao chép tài khoản, API key hoặc token từ máy khác và không chạy tác vụ AI tính quota. Chế độ router/native được chọn rõ ràng; hệ thống không tự fallback.

### Khởi động và sử dụng

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File scripts/start.ps1 -Production
```

- Dashboard: **http://127.0.0.1:3100**
- API và tài liệu REST: **http://127.0.0.1:8000/docs**
- Dừng: `powershell -NoProfile -ExecutionPolicy Bypass -File scripts/stop.ps1`
- Chạy dev: bỏ `-Production`; đổi cổng web bằng `-WebPort 3101` nếu cần.
- Log: `.runtime/api.log`, `.runtime/worker.log`, `.runtime/web.log` và các file `.error.log`.

`ExecutionPolicy Bypass` ở trên chỉ áp dụng cho tiến trình PowerShell đó; không thay đổi policy toàn hệ thống. `start.ps1` chạy API, worker và web trong ba tiến trình riêng, lưu PID cùng thời điểm khởi tạo. `stop.ps1` kiểm tra cả hai trước khi dừng.

Mở **Sáng tạo cùng Mầm**, nhập điều bạn muốn làm. Ví dụ: “Làm một tập về Bình chăm cây”, “Tạo thêm hai nhân vật cùng phong cách” hoặc chọn tập rồi nhắn “Sửa cảnh 2 ngắn hơn”. Nếu chưa chuẩn bị series, bộ hình và mẫu giọng hiện ngay tại đây để bạn chọn một lần. Bản nháp, hình mới và video có nút duyệt tại chỗ; studio tiếp tục các bước còn lại. Các màn hình thư viện, thiết lập và hàng đợi nằm trong **Công cụ chi tiết**. Kết quả gồm MP4, SRT, thumbnail và metadata; đăng kênh thủ công.

## Tạo nền đẹp hơn, không cần OpenAI API key riêng

Để làm truyện có dàn vai riêng, chọn **Thiết lập → Hình ảnh & cách dựng → Mẫu Kể chuyện 2D**. Studio tạo hồ sơ nhân vật theo bối cảnh, sinh/QA hình thật, cho bạn xem hình và nghe giọng trước khi khóa dàn vai. Truyện cũ có nút **Thiết kế lại dàn vai theo bối cảnh truyện**. [Quy trình và giới hạn](docs/STORY_CAST.md).

Muốn làm video kể chuyện nét vẽ 2D viền đen, màu phẳng, mở **Series & giọng kể → Hình ảnh & cách dựng → Chọn mẫu Kể chuyện 2D**. Mẫu hỗ trợ khung ngang 16:9, thời lượng 1–30 phút, phụ đề tùy chọn và bộ ảnh miệng nói có duyệt. [Cách dùng và giới hạn diễn xuất](docs/STORY_2D.md).

Tập mới chia thành các clip cảnh để xem và duyệt riêng. Sửa/dựng lại cảnh chưa đạt, giữ các cảnh còn lại rồi bấm **Ghép các cảnh thành video** sau khi duyệt đủ. Clip được xếp hàng lưu R2 ngay khi tạo xong nếu đã bật tự lưu.

Mở **Thư viện → Xưởng hình ảnh** để tạo nhân vật mới từ mô tả (vai trò, ngoại hình, trang phục), xem 1–4 bản nháp rồi chọn mẫu; hoặc chuyển sang luồng tư thế cho nhân vật đã có. Mẫu đã chọn được lưu ở trạng thái chờ duyệt; sau khi bạn duyệt mới dùng được trong tập phim. Trong **Nhân vật mới** và **Bối cảnh**, có thể tải ảnh PNG/JPEG/WebP lên để tạo bản nháp dựa theo ảnh hoặc dùng chính ảnh đó, không gọi AI. Bạn cũng có thể tạo nền/đạo cụ qua 9Router hoặc nhập ảnh có sẵn. Sprite-gen tách nền, thư viện giữ version và Remotion dựng PNG cùng SVG. Không cần OpenAI API key riêng; hạn mức tài khoản 9Router vẫn áp dụng. [Cách dùng và cài sprite-gen](docs/SPRITE_ART.md), [nguồn ảnh nền mẫu](docs/IMAGE_ASSETS.md). Tài nguyên mới luôn chờ duyệt, không tự thay hình trong các tập cũ.

Dàn mặc định hiện dùng **Bình dạng sticker PNG** và [năm mẫu chưa đặt danh tính: 3 nam, 2 nữ](output/imagegen/cast-neutral-v1/README.md), viền kem, màu ấm và nền vẽ có chiều sâu. Không tạo lại nhân vật An/Bình SVG hoặc các module tóc/áo cũ. Thư viện cũ chuyển bằng `scripts/adopt_sticker_cast.py`; phiên bản lịch sử vẫn đọc được, còn AI và giao diện chỉ chọn dàn đang dùng.

## Thử giọng nam–nữ local, không cần API key

Có [hai mẫu đối thoại VieNeu](output/voice-review/README.md): Hải Đăng + Trúc Ly, hoặc Adam bựa + Ngọc Huyền. Máy mới sau khi setup studio chỉ cần chạy `.venv/Scripts/python.exe scripts/setup_vieneu.py` để cài môi trường và tải đúng phiên bản model, rồi tạo mẫu offline.

Dashboard hỗ trợ [giọng cố định theo nhân vật và tập đối thoại](docs/CHARACTER_VOICES.md). Trong **Series & giọng kể**, lưu preset cho nhân vật, nghe và khóa giọng, rồi chọn chế độ đối thoại cho tập mới. AI chỉ viết lời thoại/chọn người nói; backend giữ đúng preset và phiên bản model. Tập cũ giữ giọng đã lưu, đổi cấu hình thư viện không tự đổi tiếng của tập. Piper vẫn dùng cho các tập ở chế độ lời kể.

## Chạy lại setup hoặc cập nhật

Dừng ứng dụng trước khi cài lại dependency:

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File scripts/stop.ps1
git pull --ff-only
powershell -NoProfile -ExecutionPolicy Bypass -File scripts/setup.ps1
powershell -NoProfile -ExecutionPolicy Bypass -File scripts/start.ps1 -Production
```

Setup giữ nguyên `.env` đang có và dữ liệu sản xuất; file model đã kiểm tra đúng được dùng lại. Nếu cài bị gián đoạn, sửa lỗi mạng/công cụ được báo rồi chạy lại cùng lệnh. Không tự xóa môi trường Python khác phiên bản hoặc dữ liệu của người dùng.

Các lựa chọn:

```powershell
# Chỉ kiểm tra công cụ, không cài và không sửa file
.\scripts\setup.ps1 -Check
# Dành cho CI/dev; chưa đủ để dựng video nếu bỏ model/browser
.\scripts\setup.ps1 -SkipModel -SkipBrowser -SkipBuild
# Kiểm tra model đã tải, không truy cập mạng
.\.venv\Scripts\python.exe scripts/download_voice.py --check
```

## Linux/macOS

Phần bootstrap Python dùng được ngoài Windows khi máy đã có Python 3.11, Node.js 24/npm và FFmpeg trong PATH:

```sh
git clone https://github.com/doanvinhlong18/AIStudio.git
cd AIStudio
python3.11 scripts/setup.py --runtime native
npm exec -- codex login
```

Mở ba terminal trong thư mục repo và chạy từng dịch vụ:

```sh
.venv/bin/python -m uvicorn studio.api:app --host 127.0.0.1 --port 8000
.venv/bin/python -m studio.worker
npm run start --workspace @studio/web -- --port 3100
```

Windows là nền tảng đã kiểm thử thực tế. Workflow CI kiểm tra code trên Windows/Ubuntu; macOS và render media trên Linux cần kiểm thử thêm. Script WinGet và start/stop PowerShell dành cho Windows.

## Kiểm thử

```powershell
npm test
npm run test:web
node scripts/run_python.mjs -m ruff check backend scripts tests
npm run contracts
npm run typecheck
npm run build
npm run doctor -- --voice
npm run doctor -- --live
```

`--voice` tạo 20 câu thử local. `--live` gọi Codex thật, tiêu thụ quota, kiểm tra JSON Schema, ảnh và đọc file. Kết quả lưu `data/doctor.json`; QA ảnh chỉ bật khi bài nhận ảnh thành công. Probe shell có thể bị policy của môi trường chặn; các vai trò sản xuất trả JSON, Python thực thi media.

Tạo video mẫu kiểm tra media:

```powershell
node scripts/run_python.mjs scripts/render_fixture.py --name pilot-fixture
```

Fixture là truyện gốc về An, Bình và chậu cây; database riêng, không tạo duyệt giả trong series sản xuất. Metadata ghi `fixture: true`, `human_approved: false`. Kiểm tra ffprobe xác nhận H.264/yuv420p, AAC 48 kHz, 1080×1920, 30 fps và 60–90 giây. Báo cáo lần triển khai ban đầu: [docs/VALIDATION.md](docs/VALIDATION.md).

## Thiết kế môi trường và bối cảnh

Pipeline 8 phase dùng các vai trò hiện có: nghiên cứu → world → art direction → layout → props → ảnh → continuity → QA → duyệt thủ công. Skill project nằm trong `.agents/skills/`, cùng skill tập phim ở `skills/`; không cần cài global sau khi clone. Xem [hướng dẫn Environment Design](docs/environment-design/README.md) và [hợp đồng/lệnh handoff](docs/environment-design/CONTRACTS.md).

Trong **Thư viện → Thiết kế bối cảnh**, tạo hồ sơ địa điểm, chạy từng phase khi runtime đã cấu hình, tạo/collect ảnh thật và xem gate trước khi duyệt. Engine ảnh được chọn rõ bằng `STUDIO_IMAGE_ENGINE=9router` hoặc `codex-native`; công cụ kiểm tra khả năng thực tế, không tự fallback. Bối cảnh đã duyệt được tái sử dụng theo version, hỗ trợ flat hoặc nhiều layer với parallax/occlusion.

Kiểm tra offline: `python scripts/audit_project_skills.py` và `python scripts/verify_environments.py`. Ba bộ mẫu chỉ kiểm thử contract/handoff, không phải bằng chứng đã sinh ảnh hay QA thị giác.

## Tự lưu media lên Cloudflare R2

Bật `STUDIO_R2_AUTO_UPLOAD=true` trong `.env`, điền khóa có quyền **Object Read & Write** của bucket vào `.env.r2`, chạy `scripts/setup_r2.ps1` và khởi động lại studio. Ảnh mới (kể cả ảnh nhập), ảnh gốc/provenance, âm thanh, video MP4, thumbnail, phụ đề và metadata sẽ được lưu lên R2 qua hàng đợi bền vững. Mất mạng được tự thử lại, không tạo lại ảnh hoặc render lại video. Bản local vẫn được giữ để studio hoạt động. [Cấu hình và kiểm tra hàng đợi](docs/R2_STORAGE.md).

## Dữ liệu và kiến trúc

- `backend/studio`: FastAPI, Pydantic, SQLite WAL, Codex runtime, workflow, worker và media.
- `apps/web`: Next.js/React; REST + SSE; proxy API tới localhost:8000.
- `packages/renderer`: Remotion và rig SVG; sáu động tác, sáu biểu cảm, camera và phụ đề.
- `contracts/schema.json`, `packages/contracts/index.d.ts`: sinh bằng `npm run contracts`.
- `skills`: skill cho Creative, Art, Production, Quality, diagnostic và sprite-art; `.agents/skills`: bảy skill môi trường và imagegen project-local, có manifest nguồn/giấy phép.
- `models/voice-manifest.json`: nguồn, revision, kích thước và checksum; **không chứa weights**.
- `data/`: database, nhân vật tùy chỉnh, model, audio, video và cache local; **không nằm trong Git**.

Clone repo tạo bộ nhân vật khởi tạo mới; không mang theo các tập và tài nguyên tùy chỉnh trong database của máy cũ. Muốn chuyển công việc đang làm, dừng app rồi sao lưu/chuyển `data/` riêng; giữ key và token ngoài Git.

SQLite là nguồn trạng thái chính. Worker claim công việc có transaction, owner và lease; hết lease sẽ thu hồi sau gián đoạn. Mặc định tối đa hai Codex, một TTS, một render trong worker. Phiên bản tài nguyên được giữ bất biến; sửa cảnh giữ lại những cảnh không đổi và cache theo đầu vào. Các thay đổi ảnh hưởng nội dung sẽ hủy hiệu lực duyệt tương ứng.

Studio hỗ trợ một series, chế độ lời kể Piper hoặc đối thoại với giọng nhân vật đã duyệt. Codex cần mạng; media xử lý local. Muse, nhiều người dùng, lip-sync và tự đăng kênh nằm ngoài bản này.

## Nguồn tài nguyên

SVG khởi tạo được tạo riêng cho dự án. Giọng `rhasspy/piper-voices`, `vi_VN/vais1000/medium`, revision `e929968c3761f1c281875787685a745863db838d`; model card ghi dữ liệu VAIS-1000 theo **CC BY 4.0**. Nguồn, checksum và model card được lưu cùng model khi tải; metadata video có ghi nguồn. Piper, Remotion và các dependency có giấy phép riêng của upstream.
