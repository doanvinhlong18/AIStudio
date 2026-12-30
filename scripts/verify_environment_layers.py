"""Render known RGB fixtures to verify Remotion occlusion/parallax. These are not generated artwork."""

import hashlib
import io
import json
import shutil
import subprocess

from PIL import Image

from studio.models import (
    Actor, AssetPart, CharacterDefinition, EnvironmentLayer, PartRef,
    RasterImage, ScenePlan, SpriteBinding, Timeline,
)
from studio.settings import ROOT


def main():
    root = ROOT / ".runtime/environment-layer-validation"
    root.mkdir(parents=True, exist_ok=True)
    parts = []

    def part(id, color, kind):
        image = Image.new("RGBA", (1000, 1000) if kind == "sprite" else (20, 20), color)
        out = io.BytesIO()
        image.save(out, format="PNG")
        content = out.getvalue()
        digest = hashlib.sha256(content).hexdigest()
        relative = f"library/images/{digest}.png"
        target = root / relative
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(content)
        item = AssetPart(id=id, name=id, kind=kind, anchor=(500, 950),
                         image=RasterImage(path=relative, sha256=digest, width=image.width, height=image.height),
                         sprite=SpriteBinding(character=PartRef(id="fixture-character")) if kind == "sprite" else None)
        parts.append(item)
        return PartRef(id=id)

    background = part("fixture-background", "#0000ff", "background")
    sprite = part("fixture-sprite", "#00ff00", "sprite")
    foreground = part("fixture-foreground", "#ff0000", "prop")
    actor = Actor(character=PartRef(id="fixture-character"), sprite=sprite)
    scenarios = [
        ("foreground-occludes", "static", EnvironmentLayer(id="foreground", role="foreground", asset=foreground, z_index=70, size=(400, 500), position=(400, 800), occlusion=True)),
        ("behind-actor", "static", EnvironmentLayer(id="behind", role="main-environment", asset=foreground, z_index=20, size=(400, 500), position=(400, 800))),
        ("parallax-zero", "pan", EnvironmentLayer(id="marker-zero", role="far-background", asset=foreground, z_index=10, size=(20, 40), position=(100, 300), parallax_factor=0)),
        ("parallax-two", "pan", EnvironmentLayer(id="marker-two", role="far-background", asset=foreground, z_index=10, size=(20, 40), position=(100, 300), parallax_factor=2)),
    ]
    timeline = Timeline(series_name="LAYER TEST FIXTURE", characters=[CharacterDefinition(
        id="fixture-character", name="Controlled RGB test fixture", render_mode="sprite", base_sprite=sprite)],
        parts=parts, scenes=[ScenePlan(id=name, background=background, actors=[actor], layers=[layer],
                                      camera=camera, duration_frames=120, audio=[], cues=[]) for name, camera, layer in scenarios])
    input_path = root / "timeline.json"
    input_path.write_text(timeline.model_dump_json(), encoding="utf-8")
    outputs = {}
    for index, (name, _, _) in enumerate(scenarios):
        output = root / f"{name}.png"
        result = subprocess.run([shutil.which("node") or "node", str(ROOT / "packages/renderer/render.mjs"),
            str(input_path), str(output), str(root), "still", str(index)], cwd=ROOT, capture_output=True, text=True, timeout=180)
        if result.returncode:
            raise RuntimeError(result.stderr[-2500:])
        outputs[name] = output
        print(f"Rendered controlled fixture: {name}", flush=True)
    with Image.open(outputs["foreground-occludes"]) as front, Image.open(outputs["behind-actor"]) as behind:
        assert front.convert("RGB").getpixel((600,1000)) == (255,0,0), "Foreground failed to occlude actor"
        assert behind.convert("RGB").getpixel((600,1000)) == (0,255,0), "Background incorrectly occludes actor"
    markers = {}
    for name in ("parallax-zero", "parallax-two"):
        with Image.open(outputs[name]) as image:
            pixels = image.convert("RGB")
            red = [x for x in range(1080) if pixels.getpixel((x,310)) == (255,0,0)]
            assert red, "Parallax marker not rendered"
            markers[name] = min(red)
    assert markers["parallax-zero"] == 100 and markers["parallax-two"] == 80, markers
    report = {"passed": True, "mode": "actual-remotion-controlled-rgb-render", "generated_artwork": False,
              "checks": {"foreground_occlusion": True, "behind_actor": True, "parallax": markers},
              "outputs": {name: path.relative_to(ROOT).as_posix() for name, path in outputs.items()}}
    (root / "report.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
