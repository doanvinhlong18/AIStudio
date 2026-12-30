# Environment & Background Design

Hệ thống dùng Creative, Art và Quality hiện có để thiết kế bối cảnh Việt Nam 2D bán hiện thực, giữ nguyên dàn chibi. Production và quy trình duyệt tập phim tiếp tục hoạt động như trước. Bối cảnh được định danh độc lập với tập phim và tái sử dụng theo version.

## Kiến trúc

Trước đây, `Artwork` nhận prompt, gọi 9Router trực tiếp, xử lý PNG bằng sprite-gen rồi lưu thư viện có version. Storyboard chọn một background và một số prop; chưa có World Bible, layout, nghiên cứu, continuity riêng hay gate môi trường.

Hiện tại:

```text
Brief -> Research -> World -> Art Direction -> Environment -> Props
                                      |                       |
                                      +----> Image adapter <---+
                                              |
                               existing durable Artwork queue
                                              |
                                   actual PNG + provenance
                                              |
                               collect versioned image manifest
                                              |
                                Continuity -> Visual QA -> Human
                                              |
                              immutable environment scene snapshot
                                              |
                           existing episode timeline + Remotion layers
```

`backend/studio/environments.py` sử dụng cùng SQLite với studio, thêm bảng artifact, review và liên kết job ảnh. Không tạo dịch vụ/agent mới. Phiên bản artifact bất biến; chỉnh một phase làm các hậu duệ có đầu vào cũ thành stale. Lịch sử và PNG không bị xóa. Kết quả agent có fence kiểm tra đầu vào/expected_version trước khi công bố.

## Phase / agent / skill / contract

| Phase | Vai trò | Skill | Input | Output |
|---|---|---|---|---|
| 01 Visual Research | Creative | visual-research | Brief, nguồn thật | ResearchManifest, Reference Board |
| 02 World Building | Creative | world-building | Research | WorldBible, Location Registry |
| 03 Art Direction | Art | environment-art-direction | Research, World, chibi | ArtDirectionBible |
| 04 Environment | Art | environment-design | World, Art Direction | EnvironmentSpecification |
| 05 Props | Art | prop-design | Research, World, Environment | PropRegistry |
| 06 Images | Art | sprite-art; imagegen khi có native tool | Art Direction, Environment, Props | PNG thật, EnvironmentImages |
| 07 Continuity | Quality | visual-continuity | World, layout, props, images, baseline đã duyệt | ContinuityReport |
| 08 QA | Quality | visual-qa | Các artifact liên quan, ảnh thật, chibi | EnvironmentQA + gate tính phía server |

Manifest thực thi: [environment-pipeline.yaml](../../workflows/environment-pipeline.yaml), định dạng JSON hợp lệ trong YAML 1.2 để không thêm dependency YAML cho runtime. Schema sinh từ Pydantic vào [schemas/environment](../../schemas/environment/). Runtime đọc skill project trong `.agents/skills/`, sau đó skill cũ ở `skills/`. Mở repository bằng Codex để phát hiện skill project trong lượt làm việc mới; không cần cài global.

Các phase có thể nhận handoff thủ công hoặc chạy bằng Codex. Draft chưa kiểm chứng có thể được lưu để khảo sát contract; không được coi là tài nguyên sản xuất. Gửi yêu cầu sinh ảnh có quota yêu cầu nguồn/nghiên cứu đã được xác minh. Phase Images chỉ nhận thư viện raster có file và checksum đúng; không nhận path tưởng tượng. [Contracts và lệnh sử dụng](CONTRACTS.md).

## Engine ảnh

- `STUDIO_IMAGE_ENGINE=9router` giữ nguyên lựa chọn mặc định của ứng dụng.
- `STUDIO_IMAGE_ENGINE=codex-native` là lựa chọn rõ ràng cho Codex CLI đã đăng nhập ChatGPT và bật image_generation. Adapter dùng workspace riêng trong project và không sửa Codex global.
- `python scripts/environment_pipeline.py engines` kiểm tra cả hai đường mà không gọi sinh ảnh. Với 9Router, cần key, model xuất hiện trong `GET /models/image` và thông tin `GET /models/info`; không suy ra hỗ trợ từ URL hoặc tên gateway. Khả năng reference chỉ được dùng khi metadata xác nhận.
- Một feature flag hay danh sách model chưa chứng minh sinh ảnh thành công. Native adapter đòi ảnh raster lưu thật và event image_gen trong kết quả CLI. 9Router kiểm tra response nhị phân/base64 và PNG thật, không tải URL ảnh bên ngoài.
- Không tự chuyển engine, dùng API key khác hoặc tự phát lại yêu cầu bị gián đoạn. Job đã lưu ảnh có thể tiếp tục xử lý local; yêu cầu chưa rõ có dùng quota không cần thao tác retry rõ ràng của người dùng.
- Native `imagegen` của OpenAI giữ nguyên ranh giới built-in-first; CLI API của skill chỉ dành cho yêu cầu explicit và có dependency/key riêng, không tự cài để fallback.

## Tài nguyên và layer

Nguồn chỉnh sửa được/được phép phân phối có thể đặt trong `assets/environments`, `backgrounds`, `props`, `references`, `lighting`, `style-bible`. PNG chạy thật nằm ở `data/library/images/<sha256>.png`, dùng ID/version và provenance của Artwork. Không commit weights, database, config hoặc key từ máy người dùng.

Flat background là lựa chọn hợp lệ. Multi-layer hỗ trợ sky, far-background, main-environment, interactive-props, character, foreground, lighting-effects. Metadata gồm asset ref, z-index, size, position, anchor, scale, parallax, occlusion, interactive, opacity và blend mode. Tọa độ layer là pixel của khung 1080x1920; anchor là 0..1. Layout vật lý dùng mét và không phụ thuộc camera.

Z=50 dành cho character plane. Ảnh phía trước phải khai báo occlusion; text tiêu đề nằm ở z=90, subtitle ngoài camera group. Character plane dùng actor/sprite sẵn có của tập, không sinh nhân vật mới. Renderer dùng thật z-index, parallax, vị trí/anchor/scale, opacity và blend mode. `interactive` và prop states là metadata lựa chọn tài nguyên; chưa phải mô phỏng vật lý hoặc hoạt hình tương tác tự động.

Một image manifest có thể chứa nhiều cặp camera/ánh sáng, mỗi cặp có layer stack riêng. Apply snapshot vào cảnh chỉ chọn một cặp đã có ảnh. Góc máy chỉ có spec nhưng chưa có ảnh không được ghi nhận là đã kiểm thử thị giác. Thay đổi tập phim không tự sinh lại môi trường.

## Quality gate và duyệt

Trọng số: chi tiết chân thực 25%, nhất quán 25%, không gian/vật lý 15%, văn hóa/thời kỳ 15%, bố cục/ánh sáng 10%, hòa hợp chibi 10%. Ngưỡng 85/100. Server tự tính điểm từ sáu trục, không nhận lời khẳng định passed của model.

Nguồn chưa xác minh, phase stale, thiếu ảnh hoặc thiếu kiểm tra ảnh đều chặn gate. Mọi lỗi major/critical chặn duyệt dù tổng điểm 99. Lỗi layout của đồ vật fixed được đối chiếu metadata với snapshot đã duyệt; không tự cho phép di chuyển cửa, cửa sổ hoặc đổi vật liệu. Issue có phase sửa và asset/object cụ thể, không yêu cầu regenerate-all.

Ảnh thiếu thì scores=null. Continuity/QA chỉ được liệt kê asset thật trong image snapshot, cần kiểm tra đủ các asset/camera đã công bố. Điểm AI không thay thế người duyệt. Environment review là thao tác riêng và còn yêu cầu các part được duyệt qua thư viện. Lịch sử review gắn đúng image version, QA version và toàn bộ phase snapshot. Scene/render tiếp tục kiểm tra part, version, checksum và các gate tập phim hiện có.

## Nguồn mở

Chỉ vendor skill `imagegen` chính thức của OpenAI ở commit `49f948faa9258a0c61caceaf225e179651397431`, Apache-2.0, kèm LICENSE và mọi reference/script gốc. [skills-manifest.json](../../tools/skills-manifest.json) ghi hash từng file. Các adapter, phase và metadata chuyên môi trường được viết riêng cho dự án.

Đã khảo sát trực tiếp OpenAI, Anthropic, Firzus, Codex Image Skill, 9Router và Remotion. Xem [source-audit.json](source-audit.json) để biết URL, stars tại thời điểm khảo sát, commit, giấy phép, dependency và lý do chọn/loại. Không cài canvas-design chỉ vì tên gợi ý Art Direction: nội dung tập trung canvas/poster và không thay cho layout kiến trúc. Không cài skill trùng chức năng hoặc yêu cầu home path/Bash cố định.

## Máy mới sau khi clone

1. Clone repo và chạy setup trong README chính; skill đã nằm trong source, không chạy lệnh cài global.
2. Mở root repo bằng Codex, đọc AGENTS.md. Các skill mới có frontmatter và references nằm trong project.
3. Chạy `python scripts/audit_project_skills.py` và `python scripts/environment_pipeline.py validate-skills` bằng Python của `.venv`.
4. Chạy `python scripts/verify_environments.py` để kiểm tra ba bộ draft trong database cô lập. Đây không phải sinh ảnh/QA thị giác.
5. Cấu hình rõ runtime viết nội dung và image engine, hoàn tất đăng nhập/key của chính máy mới. Chạy `... engines`, không sao chép token từ máy khác.
6. Nghiên cứu nguồn thật, lưu handoff từng phase, tạo/nhập ảnh, collect kết quả, QA và duyệt thủ công trước khi apply vào tập phim.

Dependencies lõi không tăng: Python 3.11/Pydantic/FastAPI/httpx/Pillow, Node/Remotion hiện có. sprite-gen vẫn là môi trường riêng theo manifest cũ khi cần cutout. Native image cần Codex CLI và tài khoản có quyền truy cập. Validator YAML tùy chọn dùng PyYAML ghim riêng trong `requirements-skills-validation.lock`, không phải dependency runtime.

## Kiểm tra

```text
python -m ruff check backend scripts tests
python -m pytest -q
npm run contracts
npm run typecheck
npm run build
python scripts/audit_project_skills.py
python scripts/verify_environments.py
python scripts/verify_environment_layers.py
python scripts/verify_environment_props.py
python scripts/verify_environment_portability.py
```

Trên Windows, nếu thư mục temp pytest cũ bị lỗi ACL, dùng một `--basetemp` mới bên trong `.runtime/` của repo. `verify_environment_layers.py` render bốn fixture RGB bằng Remotion để kiểm tra occlusion/parallax thật, không gọi model và không tạo background nghệ thuật thay thế. `verify_environment_props.py` dùng sprite-gen đã cài để tách nền fixture kỹ thuật và kiểm tra luồng nhập/duyệt thật. `verify_environment_portability.py` kiểm tra bản xuất nguồn sạch với CODEX_HOME rỗng; không tạo commit và không khẳng định đã clone được thay đổi chưa push từ remote.

Ba bộ mẫu là nhà nông thôn Bắc Bộ khoảng năm 2000, lớp học Việt Nam và văn phòng hiện đại. Các file ghi rõ fixture, nguồn uncertain và ảnh blocked. Kết quả thực tế, giới hạn engine/nguồn và danh sách thay đổi nằm trong báo cáo hoàn thành; không được đổi nhãn thành nghiệm thu ảnh nếu chưa thực thi.
