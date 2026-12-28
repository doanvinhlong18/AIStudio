import argparse
import asyncio
import json
import shutil
import time
import uuid
from pydantic import BaseModel
from studio.assets import seed
from studio.db import Database
from studio.media import Media, atomic_json
from studio.runtime import CodexRuntime, codex_command
from studio.settings import settings

SAMPLES = [
    "Xin chào, An và Bình đang cùng nhau kể một câu chuyện nhỏ.",
    "Trời hôm nay rất đẹp, những chiếc lá khẽ lay trong gió.",
    "Có những việc không thể vội vàng, như chăm một chậu cây.",
    "Bạn đã lắng nghe người bên cạnh mình chưa?",
    "Hãy thử lại một lần nữa nhé!",
    "Ngày 28 tháng 12 năm 2026, cả hai cùng bắt đầu một hành trình mới.",
    "Chiếc hộp có giá 125 nghìn đồng.",
    "Cuộc hẹn diễn ra lúc 8 giờ 30 phút sáng.",
    "Một, hai, ba, chúng mình bắt đầu thôi!",
    "Bình mỉm cười và đưa cho An một quyển sách.",
    "Ngoài cửa sổ, những tia nắng đầu tiên đang xuất hiện.",
    "Đừng lo lắng, mình sẽ cùng bạn tìm cách giải quyết.",
    "Cảm ơn bạn vì đã luôn ở bên cạnh mình.",
    "Mỗi ngày, cây lớn thêm một chút, dù chẳng ai nhận ra ngay.",
    "An làm trong lĩnh vực công nghệ thông tin, thường được gọi là IT.",
    "Một đoạn video trên YouTube có thể mang đến nhiều ý tưởng mới.",
    "Chúng ta có thể dùng trí tuệ nhân tạo, hay AI, để hỗ trợ sáng tạo.",
    "Tên bạn mới là Alex, một cái tên còn khá lạ với Bình.",
    "Đây có thật là điều chúng ta đang tìm kiếm không?",
    "Và như thế, câu chuyện nhỏ hôm nay đã khép lại.",
]


class ProbeResult(BaseModel):
    ok: bool
    marker: str
    image_text: str
    detail: str


async def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--live", action="store_true", help="Call the configured Codex runtime (uses quota)")
    parser.add_argument("--voice", action="store_true", help="Synthesize all 20 local voice samples")
    args = parser.parse_args()
    cfg = settings()
    db = Database(cfg.data_dir / "studio.sqlite3")
    seed(db)
    previous = (
        json.loads((cfg.data_dir / "doctor.json").read_text(encoding="utf-8"))
        if (cfg.data_dir / "doctor.json").is_file()
        else {}
    )
    result = {
        **previous,
        "at": time.time(),
        "binaries": {x: bool(shutil.which(x)) for x in ("node", "codex", "ffmpeg", "ffprobe")},
        "runtime": cfg.runtime,
        "router_configured": bool(cfg.router_key and cfg.codex_model),
        "voice_installed": cfg.piper_model.is_file(),
        "library": {"parts": len(db.list("parts")), "characters": len(db.list("characters"))},
    }
    result["binaries"]["codex"] = bool(shutil.which(codex_command(cfg)[0]))
    if args.voice:
        media = Media(cfg, db)
        result["voice_samples"] = [(await media.speak(text)).model_dump() for text in SAMPLES]
        db.capability("voice_sample", result["voice_samples"][0])
    if args.live:
        from PIL import Image, ImageDraw, ImageFont

        marker, image_text = uuid.uuid4().hex[:12], uuid.uuid4().hex[:6].upper()
        folder = cfg.data_dir / "jobs" / "doctor"
        folder.mkdir(exist_ok=True)
        probe_file = folder / "probe.txt"
        probe_file.write_text(marker, encoding="utf-8")
        image = Image.new("RGB", (600, 200), "#d9eddb")
        font = ImageFont.truetype("C:/Windows/Fonts/arial.ttf", 65)
        ImageDraw.Draw(image).text((60, 50), image_text, fill="#22332a", font=font)
        image_path = folder / "vision.png"
        image.save(image_path)
        runtime = CodexRuntime(cfg, db)
        value = await runtime.run(
            "diagnostic",
            {"probe_file": "probe.txt"},
            ProbeResult,
            images=[image_path],
            files={"probe.txt": marker},
        )
        result["codex"] = {
            "schema": True,
            "file_tool": value.marker == marker,
            "vision": value.image_text.strip().upper() == image_text,
            "ok": value.ok,
            "detail": value.detail,
        }
        db.capability("vision", result["codex"]["vision"])
        db.capability("runtime_probe", result["codex"])
    atomic_json(cfg.data_dir / "doctor.json", result)
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    asyncio.run(main())
