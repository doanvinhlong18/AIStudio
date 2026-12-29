"""Original narrated fixtures exercise media without bypassing production approval gates."""

import argparse
import asyncio
from studio.assets import seed_legacy
from studio.db import Database
from studio.media import Media, atomic_json, probe, scene_timing, validate_media
from studio.models import Actor, CharacterDefinition, PartRef, ScenePlan, Timeline
from studio.settings import settings

STORY = [
    "Sáng hôm ấy, An mang đến một chậu cây nhỏ. An muốn cây lớn thật nhanh, để ngày mai có thể đặt nó bên cửa sổ. An hình dung những chiếc lá xanh sẽ làm căn phòng sáng bừng lên, và cảm thấy vô cùng háo hức.",
    "An tưới nước rồi lại tưới thêm. Nhưng chiếc lá vẫn nhỏ như lúc đầu. An ngồi xuống, nhìn chậu cây và thở dài. Có lẽ, An nghĩ, mình vẫn chưa làm đủ nhiều để chiếc cây bé nhỏ cảm thấy vui vẻ.",
    "Bình bước đến, mang theo một quyển sách. Bình mỉm cười và nói rằng, có những điều cần thời gian để trở nên tốt đẹp. Những chiếc rễ đang âm thầm lớn lên, dù đôi mắt của chúng ta chưa thể nhìn thấy chúng.",
    "Hai người cùng tìm một góc có ánh nắng dịu. An đặt chậu cây xuống, còn Bình nhẹ nhàng lau những giọt nước trên lá. Hai người thống nhất sẽ chăm cây vừa đủ, và dành cho nó một khoảng thời gian yên tĩnh.",
    "Mỗi buổi sáng, An chỉ tưới một ít nước. Thời gian còn lại, An đọc sách và làm những việc nhỏ mà mình yêu thích. Thỉnh thoảng An vẫn nhìn về phía cửa sổ, nhưng giờ đây ánh mắt đã nhẹ nhàng hơn trước.",
    "Vài ngày sau, một chiếc lá mới xuất hiện. Nó bé xíu, xanh trong, như đang gửi lời chào đến hai người bạn kiên nhẫn. An cúi xuống thật gần, ngạc nhiên vì một thay đổi nhỏ cũng có thể làm mình vui đến thế.",
    "An gọi Bình đến xem. Cả hai đứng bên cửa sổ, vui vẻ ngắm thành quả. Hóa ra, chờ đợi cũng có niềm vui riêng của nó. Bình nói rằng điều đáng quý nhất là An đã học được cách quan tâm mà không nóng lòng đòi kết quả.",
    "Từ hôm ấy, An không còn giục chậu cây lớn nữa. An hiểu rằng, chăm sóc mỗi ngày mới là cách giúp những điều tốt đẹp trưởng thành. Có những phép màu rất nhỏ, chỉ xuất hiện khi chúng ta biết kiên nhẫn và dành cho nhau sự dịu dàng.",
]


async def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--name", default="pilot-fixture")
    parser.add_argument("--short", action="store_true")
    parser.add_argument("--variant", type=int, choices=[0, 1, 2], default=0)
    args = parser.parse_args()
    cfg = settings()
    db = Database(cfg.data_dir / "verification.sqlite3")
    # Historical technical fixture lives in verification.sqlite3, never in the active library.
    seed_legacy(db)
    media = Media(cfg, db)
    cast = {c["id"]: c for c in db.list("characters")}
    script = STORY[:1] if args.short else STORY
    scenes = []
    for i, text in enumerate(script):
        audio = await media.narrate(text)
        cues, frames = scene_timing(audio)
        scene = ScenePlan(
            id=f"s{i + 1}",
            background=PartRef(id=["bg-park", "bg-room", "bg-office"][i % 3]),
            actors=[
                Actor(
                    character=PartRef(id="an", version=cast["an"]["version"]),
                    x=0.32,
                    expression=[
                        "happy",
                        "sad",
                        "thinking",
                        "neutral",
                        "neutral",
                        "surprised",
                        "happy",
                        "happy",
                    ][i],
                    motion=["wave", "idle", "nod", "point", "sit", "walk", "wave", "nod"][i],
                ),
                Actor(
                    character=PartRef(id="binh", version=cast["binh"]["version"]),
                    x=0.68,
                    expression="happy",
                    motion="nod",
                ),
            ],
            props=[PartRef(id="prop-5")],
            camera="push" if i % 2 else "static",
            duration_frames=frames,
            audio=audio,
            cues=cues,
            transition="cut",
        )
        scenes.append(scene)
        print(f"TTS scene {i + 1}: {frames / 30:.2f}s", flush=True)
    if args.variant:
        scenes[0].camera = "pan" if args.variant == 1 else "push"
        scenes[0].actors[0].motion = "point" if args.variant == 1 else "nod"
    timeline = Timeline(
        scenes=scenes,
        parts=db.list("parts"),
        characters=[CharacterDefinition.model_validate(c) for c in db.list("characters")],
    )
    duration = sum(s.duration_frames / 30 for s in scenes)
    if not args.short and not 60 <= duration <= 90:
        raise ValueError(f"Fixture duration {duration:.2f}s is outside 60–90s")
    result = await media.render(timeline, args.name, 1)
    report = await probe(cfg.data_dir / result["video"])
    issues = validate_media(report, duration)
    if args.short:
        issues = [i for i in issues if "60–90" not in i]
    atomic_json(
        cfg.data_dir / "artifacts" / args.name / "1" / "metadata.json",
        {
            "fixture": True,
            "human_approved": False,
            "duration": duration,
            "issues": issues,
            "voice": "rhasspy/piper-voices vi_VN/vais1000-medium; VAIS-1000 corpus, CC BY 4.0",
            "artifacts": result,
            "cache": db.metrics(),
        },
    )
    if issues:
        raise ValueError(str(issues))
    print(f"Verified {duration:.2f}s: {result['video']}", flush=True)


if __name__ == "__main__":
    asyncio.run(main())
