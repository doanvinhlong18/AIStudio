# Báo cáo triển khai Environment & Background Design

Ngày ghi nhận: 2026-12-29T16:26:47.873944+00:00. Thực hiện tại repository root của AIStudio (workspace hiện tại trên ổ D), trên commit gốc `13968a757be3`. Thay đổi đang ở working tree; **chưa commit và chưa push**.

Hệ thống 8 phase đã được triển khai vào kiến trúc hiện có, gồm skill project, handoff có version, image adapter, nối hàng đợi artwork, layer renderer, quality gate, API/CLI và giao diện Thư viện. **Nghiệm thu ảnh thật của ba bối cảnh còn bị chặn** bởi quyền truy cập engine và việc thu thập tư liệu; không có background hay kết quả nhìn ảnh giả được gắn nhãn thành công.

## Kiến trúc trước và sau

Trước: Creative/Art/Production/Quality trả JSON cho workflow tập phim; Artwork gọi 9Router trực tiếp, xử lý ảnh local rồi lưu PNG có version; scene chọn một background và một số prop.

Sau: giữ nguyên các vai trò, FastAPI/Pydantic, SQLite, worker Artwork, version thư viện và Remotion. Thêm Research/World/Art/Layout/Props/Images/Continuity/QA trong `backend/studio/environments.py`; artifact bất biến giữ dependency snapshot và fingerprint. Đầu vào thay đổi làm phase hậu duệ stale; kết quả agent cũ không được công bố. Không dựng lại toàn bộ ứng dụng hoặc thêm agent mới.

`image_engines.py` cung cấp adapter 9Router và codex-native được chọn rõ ràng. 9Router được kiểm tra bằng image model discovery/info, không suy ra từ tên gateway. Native yêu cầu CLI login, feature và ảnh thật kèm event sinh ảnh. Không tự đổi provider hoặc phát lại yêu cầu có thể đã dùng quota. Kết quả đi qua hàng đợi, checksum, provenance và duyệt hiện có.

Environment snapshot được đưa vào catalog của Art để tái sử dụng giữa các tập. Apply một snapshot vào scene giữ background/layers đúng version, làm hết hiệu lực QA/video cũ và vẫn qua gate tài nguyên của tập phim. Baseline layout đã duyệt dùng để phát hiện cửa/cửa sổ/đồ vật fixed thay đổi vị trí, kích thước, điểm gắn hoặc chất liệu.

## Skill mã nguồn mở và khảo sát nguồn

Số stars dưới đây được lấy từ GitHub API tại thời điểm khảo sát, không dùng làm tiêu chí chọn duy nhất. Đã đọc SKILL.md, danh sách tài nguyên/dependency và giấy phép tương ứng trước khi lựa chọn.

| Repository | Stars ghi nhận | Commit khảo sát | Giấy phép được xác định | Quyết định |
|---|---:|---|---|---|
| [Firzus/agent-skills](https://github.com/Firzus/agent-skills) | 6 | `9379b896053a6423a65101023d5d8caaa09098d8` | MIT | not-installed |
| [anthropics/skills](https://github.com/anthropics/skills) | 213,412 | `719bc4d770751e89b8937629f83a2f87bcdef070` | Apache-2.0 (canvas-design/LICENSE.txt) | not-installed |
| [decolua/9router](https://github.com/decolua/9router) | 33,747 | `e6214d74f5830fb8f2301cdf449d471031f0e154` | MIT | existing-integration-reused |
| [openai/skills](https://github.com/openai/skills) | 30,887 | `49f948faa9258a0c61caceaf225e179651397431` | Apache-2.0 (skill-local LICENSE.txt) | vendored |
| [remotion-dev/skills](https://github.com/remotion-dev/skills) | 10,556 | `f5a5c35113cc558a1cadb5c2c1201adbdba368e3` | No skill distribution license identified in audited tree | not-installed |
| [zhaomengxiao/codex-image-skill](https://github.com/zhaomengxiao/codex-image-skill) | 0 | `8c8769cb2650737b5840fd63a9e70c12f5b8e4af` | MIT | not-installed |

Chỉ vendor **OpenAI imagegen** vào `.agents/skills/imagegen`, giữ nguyên LICENSE Apache-2.0, script, reference và hash mỗi file trong `tools/skills-manifest.json`. Đây là skill có workflow built-in-first, không cần key khi runtime thực sự cung cấp image_gen. CLI API tùy chọn vẫn giữ điều kiện explicit của upstream; không tự cài SDK hay cấp key để fallback. Byte gốc được giữ bằng `.gitattributes` khi checkout trên Windows.

Không tích hợp canvas-design vì nội dung là canvas/poster và typography, không thay được mặt bằng hay không gian môi trường. Firzus imagegen trùng chức năng với nguồn OpenAI. Codex Image Skill dùng đường dẫn home/Bash cố định, không phù hợp tính di động của repo. Tận dụng 9Router/sprite-art và Remotion đã có thay vì thêm skill trùng lặp; giấy phép phân phối skill Remotion chưa được xác định trong tree khảo sát nên không vendor skill đó. Chi tiết đầy đủ: `source-audit.json`.

## Custom skill và mapping phase

Đã tạo bảy custom skill trong `.agents/skills/`, có name/description, điều kiện dùng, input/output, quy trình, checklist, xử lý lỗi và ví dụ. Mỗi skill liên kết schema và contract dùng độc lập. Sáu skill cũ giữ nhiệm vụ cũ; bổ sung frontmatter hợp lệ và hướng dẫn tích hợp có liên quan.

| Phase | Agent hiện có | Skill | Input | Output |
|---|---|---|---|---|
| 01 | Creative | visual-research | Brief, nguồn thật, quyền sử dụng | ResearchManifest + Reference Board |
| 02 | Creative | world-building | Research | WorldBible + Location Registry |
| 03 | Art | environment-art-direction | Research + World + chibi | ArtDirectionBible |
| 04 | Art | environment-design | World + Art Direction | Layout mét, camera, lighting variants |
| 05 | Art | prop-design | Research + World + Layout | PropRegistry, asset refs thật |
| 06 | Art | sprite-art + imagegen | Art Direction + Layout + Props | Artwork job, PNG + provenance, image manifest |
| 07 | Quality | visual-continuity | World/Layout/Props/Images + approved baseline | Coverage + sai lệch theo asset/object |
| 08 | Quality | visual-qa | Các handoff, ảnh thật, tham chiếu chibi | Điểm hỗ trợ, issue, phase sửa + human review |

Không có skill trùng phase image-generation mới: dùng sprite-art của project và imagegen chính thức theo engine/tool thực có. Các skill mới được phát hiện từ `.agents/skills`; skill vai trò cũ ở `skills/` được runtime của ứng dụng đọc.

## Layer, tái sử dụng và quality gate

Hỗ trợ flat hoặc sky/far background/main environment/interactive props/character/foreground/lighting-effects. Layer có asset ID/version, z-index, size, position, anchor, scale, parallax, occlusion, interactive, opacity và blend mode. Renderer thực thi bố cục và parallax/occlusion; interactive và prop states hiện là metadata lựa chọn tài nguyên, chưa là mô phỏng vật lý/tương tác tự động.

Trọng số: 25% chi tiết chân thực, 25% nhất quán, 15% không gian/vật lý, 15% văn hóa/thời kỳ, 10% bố cục/ánh sáng, 10% hòa hợp chibi. Ngưỡng 85/100. Major/critical, dữ liệu stale, nguồn chưa kiểm chứng, thiếu ảnh hoặc thiếu coverage đều chặn duyệt. Điểm do AI đưa ra không tự trở thành phê duyệt. Server tính điểm; người dùng còn phải xem ảnh và thực hiện review riêng cho đúng snapshot.

Lỗi có object/asset và phase sửa. Collect ảnh sửa chỉ cập nhật asset liên quan, giữ các asset còn lại; image manifest, phase và review cũ vẫn còn. Tập phim mới ưu tiên tái sử dụng snapshot đã duyệt, không tự sinh lại môi trường.

## Kết quả kiểm thử đã thực thi

| Hạng mục | Kết quả và giới hạn |
|---|---|
| pytest toàn repo | **44 passed**, một cảnh báo deprecation TestClient từ dependency hiện có |
| Ruff | Passed |
| Sinh contracts/schema | Passed, tám schema phase được sinh từ Pydantic |
| TypeScript web + renderer | Passed |
| Build production Next.js | Passed |
| Validator skill-creator | Cả **14 skill** hợp lệ; PyYAML chỉ cài trong `.runtime` của repo |
| Nhà Bắc Bộ ~2000 | Qua đủ 8 contract/handoff, cache giữ version, sửa riêng phase làm stale đúng; nguồn uncertain, images blocked, không có điểm/approval giả |
| Lớp học Việt Nam | Cùng kiểm tra contract/cache/history, không claim đã dựng hay nhìn ảnh thật |
| Văn phòng hiện đại | Cùng kiểm tra contract/cache/history, không claim đã dựng hay nhìn ảnh thật |
| Render layer thật | Bốn fixture RGB qua Remotion: foreground che actor, layer sau không che actor; parallax factor 0 và 2 đưa marker về x=100 và x=80 đúng dự kiến |
| Prop nhập/cutout | Chưa chạy được cutout thật: archive/dependency sprite-gen chưa cài xong do mạng. Code/import contract có test mock; không ghi nhận thành công cutout thực tế. |
| Gate lỗi nghiêm trọng | Fixture điểm 99 vẫn bị chặn vì lỗi physics critical; trả phase environment-design |
| Review/apply | Test hành động human review riêng, part approval, giữ snapshot, áp dụng vào scene và hủy QA/video cũ |
| Concurrency/version | Kết quả agent không được lưu khi upstream thay đổi; expected_version cũ bị từ chối |
| CLI sử dụng thực tế | Init brief, submit handoff và đọc lại đúng version qua show đã qua trên database draft riêng |
| Nguồn sạch | Bản export 185 file dùng CODEX_HOME rỗng: import đúng source copy, audit skill, resolve phase và ba fixture đều qua. Dùng dependency Python đã ghim hiện có; không dùng skill global |
| Git/portability | Required skills không bị ignore; không có skill symlink ra ngoài; vendor hash khớp; đường dẫn project tương đối |

Evidence máy đọc được: `validation-results.json`. Danh sách file đầy đủ: `files-changed.json`. Phần RGB/prop là **fixture kỹ thuật**, không được coi là concept art hoặc QA hình ảnh nghệ thuật của ba bối cảnh.

## Blocker và giới hạn chưa giải quyết

1. `codex-native`: probe CLI hiện tại chưa có đăng nhập ChatGPT; feature image_generation=true không chứng minh tài khoản/tool được phép sinh ảnh. Native adapter chưa được nghiệm thu bằng cuộc gọi sinh ảnh thật.
2. `9router`: `.env` chưa cấu hình STUDIO_ROUTER_KEY; chưa thể xác minh gateway/model hoặc gọi sinh ảnh thật ở máy này. Không tự lấy key từ tài khoản/app khác, không đổi provider.
3. Commons search với User-Agent của công cụ trả `cirrussearch-too-busy-error`; chưa thu được ảnh thật/Reference Board cho ba bối cảnh. Các example cố ý dùng nguồn uncertain/rights unknown, chưa chứng minh văn hóa hay thời kỳ. Cần khảo sát và xem nguồn thực trước sản xuất.
4. Vì thiếu engine/tư liệu, chưa chạy hành vi AI của từng skill, multi-camera consistency trên background thật, QA thị giác hay human acceptance. Parser/discovery, handoff, logic gate và renderer đã được kiểm riêng; không tuyên bố thay thế nghiệm thu này.
5. Bản nguồn sạch được test bằng export working tree, **không phải remote clone của thay đổi mới**. Chưa commit/push theo đúng yêu cầu; remote chưa chứa phần triển khai này.
6. So sánh fixed layout là kiểm tra metadata; nhận biết lỗi pixel/phối cảnh/văn hóa vẫn cần vision và người duyệt. Không hứa tự chứng minh tính đúng của mọi hình ảnh.
7. Sprite-gen chưa cài xong: download archive đã nhận 3.8 MB rồi timeout ở lần thử có giới hạn 60 giây. Chưa chạy được kiểm thử cutout local; cần tải đủ archive có checksum đúng rồi chạy `scripts/setup_spritegen.py` và `scripts/verify_environment_props.py`. Giao diện đã build/typecheck nhưng chưa nghiệm thu thao tác bằng browser live.

## File và dependency

23 file tracked được sửa và 59 file mới trong danh sách hiện tại. Nhóm chính: AGENTS/skills/manifest; workflow + tám schema; environment_models/environments/image_engines/skills resolver; API/runtime/artwork/pipeline; EnvironmentStudio; EnvironmentLayers/Root; CLI/research/audit/verification; fixtures/tests; tài liệu.

Không tăng dependency lõi của studio: vẫn Python 3.11, FastAPI/Pydantic/httpx/Pillow, Node 24 và Remotion đã ghim. `requirements-skills-validation.lock` ghim PyYAML 6.0.3 cho tác vụ authoring, cài --target vào `.runtime`. Sprite-gen dùng manifest/lock riêng có sẵn và venv trong repo; không thay Pillow của studio. Skill imagegen mang script API tùy chọn nhưng không tự cài dependencies hoặc dùng key.

## Sử dụng trên máy mới

Sau khi người dùng quyết định commit/push, clone source rồi chạy setup theo README chính. Skill đã có trong `.agents/skills`, không cài global và không cần symlink tới profile cũ.

```powershell
# Từ repository root; trên máy mới dùng đường dẫn .venv tương ứng.
.\.venv\Scripts\python.exe scripts/audit_project_skills.py
.\.venv\Scripts\python.exe scripts/environment_pipeline.py validate-skills
.\.venv\Scripts\python.exe scripts/verify_environments.py
.\.venv\Scripts\python.exe scripts/environment_pipeline.py engines
```

Chọn rõ `STUDIO_IMAGE_ENGINE=9router` hoặc `codex-native`, cấu hình/đăng nhập bằng tài khoản của máy mới. Khởi động lại ứng dụng để backend nạp code mới, mở **Thư viện → Thiết kế bối cảnh**. Tạo hồ sơ, nghiên cứu và submit/run từng phase, tạo/nhập ảnh, collect job đã hoàn tất, chạy continuity/QA, duyệt part và environment rồi apply snapshot vào tập.

Hướng dẫn contract/lệnh chi tiết: `docs/environment-design/CONTRACTS.md`; kiến trúc và vận hành: `README.md` trong cùng thư mục. Các example dùng cho draft/kiểm thử; không duyệt chúng làm sản phẩm.
