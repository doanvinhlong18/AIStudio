# Mẫu giọng đối thoại nam–nữ

Hai bản dùng **cùng một đoạn thoại gốc, năm lượt nói** để so sánh cặp giọng:

**Chưa đạt mục tiêu diễn xuất theo phản hồi nghe thử.** Không chọn hai cặp này làm mặc định. [Hướng cải thiện chất lượng thoại](../../docs/VOICE_QUALITY.md).

| Bản | Giọng nam | Giọng nữ | Nghe |
| --- | --- | --- | --- |
| A (`natural`) | Hải Đăng | Trúc Ly | [dialogue-natural.mp3](dialogue-natural.mp3) |
| B (`playful`) | Adam bựa | Ngọc Huyền | [dialogue-playful.mp3](dialogue-playful.mp3) |

Tên bản là nhãn để chọn cặp preset; không có tham số điều khiển cảm xúc riêng. Chưa gán danh tính hoặc giọng cố định cho năm nhân vật mới. Chất lượng, cách phát âm và nhịp hội thoại cần người dùng nghe duyệt; chưa xác nhận giống giọng video tham chiếu.

Engine **VieNeu-TTS 3.9.2, v3 Turbo, ONNX CPU fp32, 4 threads**, đầu ra MP3 mono 48 kHz. Không cần OpenAI API key; chỉ cần mạng khi cài dependency và tải model. Dùng preset của engine, không clone giọng từ video tham chiếu. Không chèn nhạc.

`dialogue-script.json` là lời thoại đầu vào. Hai file `dialogue-*.json` ghi từng lượt, thời gian thực tế, preset, revision model/codec và checksum danh mục preset dùng để tạo audio. Audio được kiểm tra có tín hiệu, dữ liệu hữu hạn và đúng sample rate; các kiểm tra này **không chứng minh** độ tự nhiên hoặc độ chính xác lời nói.

## Cài trên máy Windows khác

Sau setup studio thông thường, chạy từ thư mục repo:

```powershell
.\.venv\Scripts\python.exe scripts/setup_vieneu.py
.\.runtime\vieneu-venv\Scripts\python.exe scripts/preview_dialogue.py --pair natural
.\.runtime\vieneu-venv\Scripts\python.exe scripts/preview_dialogue.py --pair playful
```

Lệnh đầu tạo môi trường riêng trong `.runtime/vieneu-venv`, cài theo `requirements-vieneu.lock`, kiểm tra dependency và tải/load model từ Hugging Face. Không cài Torch/CUDA. Máy cần Python 3.11, FFmpeg trong PATH và dung lượng trống cho dependency/model (vài GB). Đã thử trên Windows CPU; chưa xác minh các hệ điều hành khác.

Hai lệnh tạo mẫu chạy **offline** với cache trong `.runtime/vieneu`; thiếu model thì chạy lại setup. Mỗi lượt thoại có cache theo nội dung, preset, phiên bản engine và revision model/codec. Chạy lại không đổi đầu vào dùng lại WAV. File đang ghi chỉ trở thành kết quả sau khi ghi xong.

Dependency Python và revision model/codec được ghim tại `requirements-vieneu.lock` và `models/dialogue-voices.json`. Metadata ghi revision và checksum danh mục preset; chúng tham gia khóa cache. Hai revision đã chạy thành công:

- VieNeu: `b5daee790bf7f94da74232259b4d8388dd2b80a7`.
- MOSS ONNX codec: `ceff0d0749bfb3fa2d61149794ec6feef0d1e1ae`.

Model, virtualenv, WAV cache và audio tham chiếu ở `.runtime/`, không đưa lên Git. Chỉ MP3 mẫu gốc, metadata và công cụ được chia sẻ.

## Trạng thái tích hợp

Đây là **bộ mẫu nghe chọn giọng**, không tự thay giọng các tập đang có. `human_approved` và `production_changed` trong metadata mẫu vẫn là `false`.

Pipeline hiện đã có [lượt thoại theo người nói và hồ sơ giọng cố định theo nhân vật](../../docs/CHARACTER_VOICES.md). Dùng dashboard để gán, nghe duyệt từng giọng và chọn chế độ đối thoại cho tập mới. Các mẫu A/B không tự ghi thành hồ sơ giọng đã duyệt. Chưa có lip-sync.

Hai bản `piper-caption-chunks.mp3` / `piper-continuous.mp3` và `review.json` là phép thử phụ về nhịp ngắt câu của Piper, **cùng một giọng kể**. Tạo lại bằng `.venv/Scripts/python.exe scripts/voice_review.py`; không dùng chúng để chọn cặp nam–nữ.

Edge TTS NamMinh/HoaiMy đã được thử nhưng kết nối đóng trước khi trả audio; endpoint speech của 9Router trả 502. Không có mẫu Edge hợp lệ và không tự dùng làm fallback.

Nguồn: [mã VieNeu](https://github.com/pnnbao97/VieNeu-TTS), [model VieNeu v3 Turbo](https://huggingface.co/pnnbao-ump/VieNeu-TTS-v3-Turbo), [codec MOSS ONNX](https://huggingface.co/OpenMOSS-Team/MOSS-Audio-Tokenizer-Nano-ONNX). Mã/model VieNeu công bố Apache-2.0; codec và dependency có điều khoản upstream riêng.
