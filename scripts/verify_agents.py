"""Exercise all four real Codex roles without approving any production content."""

import asyncio
import json
from studio.assets import catalog, seed
from studio.db import Database
from studio.media import atomic_json
from studio.models import ArtPlan, ProductionPlan, QAReport, Script
from studio.runtime import CodexRuntime
from studio.settings import settings


async def main():
    cfg = settings()
    db = Database(cfg.data_dir / "agents-verification.sqlite3")
    seed(db)
    runtime = CodexRuntime(cfg, db)
    context = {
        "series": db.get("series", "main"),
        "library": catalog(db),
        "idea": "An học tính kiên nhẫn khi cùng Bình chăm một chậu cây nhỏ. Một câu chuyện tích cực cho người xem phổ thông.",
    }
    script = await runtime.run("creative", context, Script)
    print(f"Creative: {len(script.scenes)} scenes", flush=True)
    art = await runtime.run("art", {**context, "script": script.model_dump()}, ArtPlan)
    assert [s.id for s in art.scenes] == [s.id for s in script.scenes]
    print("Art: versioned references and scene ordering returned", flush=True)
    production = await runtime.run(
        "production",
        {
            "script": script.model_dump(),
            "art": art.model_dump(),
            "audio_durations": {s.id: 8 for s in script.scenes},
        },
        ProductionPlan,
    )
    assert [s.id for s in production.scenes] == [s.id for s in script.scenes]
    print("Production: matching scene plan returned", flush=True)
    timeline = json.loads(
        (cfg.data_dir / "artifacts/pilot-fixture/1/timeline.json").read_text(encoding="utf-8")
    )
    report = await runtime.run(
        "quality",
        {
            "script": script.model_dump(),
            "timeline": timeline,
            "technical_issues": [],
            "visual_input_available": True,
        },
        QAReport,
        images=[cfg.data_dir / "artifacts/pilot-fixture/1/thumbnail.png"],
    )
    # This call verifies schema and image handling, not acceptance of mismatched fixture/script content.
    atomic_json(
        cfg.data_dir / "agents-verification.json",
        {
            "human_approved": False,
            "creative": script.model_dump(),
            "art": art.model_dump(),
            "production": production.model_dump(),
            "quality": report.model_dump(),
            "schema_checks": {"creative": True, "art": True, "production": True, "quality": True},
        },
    )
    print("Quality: structured report returned. No production approval was changed.", flush=True)


if __name__ == "__main__":
    asyncio.run(main())
