# Structured handoffs

Chạy lệnh ở repository root với Python `.venv` (Windows: `.venv\Scripts\python.exe`; Linux/macOS: `.venv/bin/python`). API tương ứng nằm dưới `/api/environments` và xuất hiện trong `/docs` của FastAPI.

## Khởi tạo và từng phase

```text
python scripts/environment_pipeline.py init path/to/brief.json
python scripts/environment_pipeline.py show location-id
python scripts/environment_pipeline.py show location-id --phase environment-design --version 1
python scripts/environment_pipeline.py submit location-id visual-research research.json --expected-version 0
python scripts/environment_pipeline.py run location-id world-building --expected-version 0
```

Brief: `{id,name,brief,region,period,constraints}`. ID không phụ thuộc episode. `submit` nhận payload đúng JSON Schema, không phải prose. expected_version=0 khi tạo phase đầu tiên; sửa phase cần version vừa đọc. Mọi kết quả lưu đều giữ dependencies và fingerprint. Cùng nội dung/đầu vào trả lại version hiện có với reused=true. Đầu vào thay đổi trong lúc agent chạy thì kết quả cũ bị từ chối.

CLI cũng đọc file example chứa `brief` và `phases`, phục vụ **kiểm thử draft**. Không dùng nguồn/điểm của fixture làm bằng chứng sản xuất. `--data-dir .runtime/my-draft` trước subcommand tách hoàn toàn workspace thử nghiệm.

## Nghiên cứu thật

```text
python scripts/research_environment_references.py --query "Vietnam classroom" --id classroom --download
```

Công cụ tìm ảnh thực trên Commons, ghi tên, tác giả, URL ảnh/trang, metadata giấy phép, ngày truy cập và thumbnail nếu quyền được mô tả phù hợp. `verified` vẫn false: con người/agent phải xem ảnh và xác minh địa phương, thời kỳ, độ tin cậy trước khi đổi trạng thái. Không có kết quả/kết nối thì báo lỗi, không tạo board giả. Không suy ra mọi chi tiết đúng chỉ vì có license.

ResearchManifest có sources, claims, unknowns, reference_board là source IDs. Mỗi claim phải trỏ nguồn có thật trong manifest. Claim verified đòi source verified. File sao chép dùng đường dẫn tương đối trong repo, không symlink ra ngoài.

## Sinh ảnh và collect

```text
python scripts/environment_pipeline.py engines
python scripts/environment_pipeline.py render location-id render-request.json
python scripts/environment_pipeline.py collect location-id collect-request.json
```

Ví dụ render request:

```json
{
  "request_key": "location-main-day-request-001",
  "asset_id": "location-main-day",
  "name": "Bối cảnh chính ban ngày",
  "kind": "background",
  "camera_id": "main",
  "variant_id": "day-dry",
  "object_ids": [],
  "reference": null,
  "correction": ""
}
```

`kind=prop` và object_ids cụ thể cho yêu cầu sửa đạo cụ. Dùng reference đúng version để giữ chi tiết không đổi, ghi correction chỉ cho phần cần sửa. Không có reference capability thì dừng, không tự tạo lại toàn bộ. Engine do config hoặc `--engine codex-native` chọn rõ; không tự fallback.

Render trả job dùng chung worker hiện có. Một request giống nhau trong cùng thiết kế/engine/model được dùng lại giữa các tập; request_key mới là chủ ý yêu cầu biến thể mới. Dashboard giữ request_key theo địa điểm và nội dung yêu cầu trong session trình duyệt, kể cả khi tải lại trang. Bấm lại **Tạo ảnh bối cảnh** dùng lại công việc; chọn **Tạo biến thể khác** rồi tạo ảnh mới khi muốn dùng thêm hạn mức. Worker chỉ sinh khi chưa có raw image đã lưu. Không tự phát lại generation không rõ trạng thái quota.

Collect request:

```json
{"job_ids":["actual-job-id"],"expected_version":0,"layer_stacks":null}
```

Chỉ job completed thuộc đúng environment và dependency snapshot được collect. Manifest nhận các PNG thật, prompt và provenance. Collect một prop mới giữ các asset khác; layer ref cùng asset ID được cập nhật đúng version. Có thể gửi layer_stacks đầy đủ để lựa chọn các layer của từng camera/variant. Ảnh nhập từ công cụ native bên ngoài dùng Artwork import trước, sau đó submit EnvironmentImages với engine=import, actual library refs và provenance; không đưa path bên ngoài vào manifest.

## Layers

EnvironmentImages: `{state,engine,assets,blockers,layer_stacks}`. Ready cần asset thật và không còn blocker. Mỗi asset gồm `{asset:{id,version},purpose,camera_id,variant_id,object_ids,prompt,provenance}`. Stacks định danh theo camera_id và variant_id. Lớp nhân vật giữ asset=null và z_index=50; lớp ảnh cần asset ref được khai báo trong manifest.

```json
{
  "camera_id":"main","variant_id":"day-dry",
  "layers":[
    {"id":"room","role":"main-environment","asset":{"id":"room-layer","version":1},"z_index":10,"size":[1080,1920],"position":[0,0],"anchor":[0,0],"scale":1,"parallax_factor":0.8,"occlusion":false,"interactive":false,"opacity":1,"blend_mode":"normal"},
    {"id":"cast","role":"character","asset":null,"z_index":50,"size":[1080,1920],"position":[0,0],"anchor":[0,0],"scale":1,"parallax_factor":1,"occlusion":false,"interactive":false,"opacity":1,"blend_mode":"normal"},
    {"id":"foreground","role":"foreground","asset":{"id":"foreground-layer","version":1},"z_index":70,"size":[1080,1920],"position":[0,0],"anchor":[0,0],"scale":1,"parallax_factor":1.2,"occlusion":true,"interactive":false,"opacity":1,"blend_mode":"normal"}
  ]
}
```

Chỉ dùng các asset ID đã được tạo và xem trong thư viện; các ID ví dụ không phải tài nguyên có sẵn.

## Continuity, QA và review

Continuity/QA nhận ảnh thực và baseline đã duyệt; liệt kê đúng inspected_assets, camera/object đã kiểm. Không có ảnh: visual_input_available=false, QA scores=null. Không gán điểm dựa trên prompt. Server xác nhận asset ref/checksum và coverage, không chứng minh thay agent rằng mọi pixel đúng.

Issue: category, severity, description, evidence, asset_id/object_id. Mapping sửa: culture/period -> research; perspective/scale/architecture/physics/continuity -> environment-design; lighting/character-harmony -> art-direction; shape -> prop-design; text/artifact/missing-input -> image-generation. Mọi major/critical chặn; điểm và quyết định cuối không do model tự đặt.

```text
python scripts/environment_pipeline.py review location-id review-request.json
python scripts/environment_pipeline.py apply location-id apply-request.json
```

Review: `{"expected_version":1,"reviewer":"Tên người duyệt","decision":"approve","note":"Đã đối chiếu nguồn, ảnh và các góc máy trong snapshot."}`. expected_version là version QA; cần gate đạt và các part đã duyệt qua thư viện. Human review được lưu riêng, không tự đổi approved của part.

Apply: `{"episode_id":"actual-episode","scene_id":"s1","image_version":1,"camera_id":"main","variant_id":"day-dry"}`. Tập cần tạm dừng, đã duyệt kịch bản và có storyboard. Hành động dùng lại image snapshot, không gọi engine, làm hết hiệu lực QA/video cũ như các thao tác chỉnh hình ảnh hiện có.

Scene.environment.version là **image artifact version**, không phải version của một PNG hoặc QA. Layer, background và environment snapshot phải khớp; render còn kiểm tra phê duyệt, checksum và reference của thư viện.
