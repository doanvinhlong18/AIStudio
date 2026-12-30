"""Versioned environment artifacts, explicit image requests, and human review.

Uses the existing SQLite store and Artwork queue. Phase data is immutable;
downstream staleness follows dependency snapshots rather than deleting assets.
"""

import hashlib
import json
import re
import time

from .assets import validate_image
from .db import Conflict
from .environment_models import (
    PHASE_MODELS, EnvironmentBrief, EnvironmentImages, EnvironmentQA,
    EnvironmentSpecification, PropRegistry, ResearchManifest, WorldBible,
)
from .image_engines import image_engine
from .environment_prompt import fit_environment_prompt
from .models import AssetPart, ArtworkRequest, PartRef, SceneEdit
from .settings import ROOT
from .skills import skill_path

WORKFLOW = json.loads((ROOT / "workflows/environment-pipeline.yaml").read_text(encoding="utf-8"))
PHASES = {p["id"]: p for p in WORKFLOW["phases"]}
REPAIR = {"perspective": "environment-design", "scale": "environment-design",
          "architecture": "environment-design", "physics": "environment-design",
          "lighting": "art-direction", "shape": "prop-design", "text": "image-generation",
          "artifact": "image-generation", "culture": "visual-research", "period": "visual-research",
          "continuity": "environment-design", "character-harmony": "art-direction",
          "missing-input": "image-generation"}


def fingerprint(value):
    return hashlib.sha256(json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode()).hexdigest()


class Environments:
    def __init__(self, cfg, db, runtime=None, artwork=None):
        self.cfg, self.db, self.runtime, self.artwork = cfg, db, runtime, artwork
        with db.connect() as c:
            c.executescript("""
                CREATE TABLE IF NOT EXISTS environment_projects(id TEXT PRIMARY KEY, body TEXT NOT NULL);
                CREATE TABLE IF NOT EXISTS environment_artifacts(
                    project_id TEXT NOT NULL, phase TEXT NOT NULL, version INTEGER NOT NULL,
                    fingerprint TEXT NOT NULL, dependencies TEXT NOT NULL, body TEXT NOT NULL,
                    note TEXT NOT NULL, created_at REAL NOT NULL,
                    PRIMARY KEY(project_id,phase,version));
                CREATE TABLE IF NOT EXISTS environment_reviews(
                    id INTEGER PRIMARY KEY AUTOINCREMENT, project_id TEXT NOT NULL,
                    image_version INTEGER NOT NULL, qa_version INTEGER NOT NULL,
                    decision TEXT NOT NULL, reviewer TEXT NOT NULL, note TEXT NOT NULL,
                    snapshot TEXT NOT NULL, created_at REAL NOT NULL);
                CREATE TABLE IF NOT EXISTS environment_renders(
                    job_id TEXT PRIMARY KEY, project_id TEXT NOT NULL,
                    request TEXT NOT NULL, dependencies TEXT NOT NULL);
            """)

    def create(self, brief: EnvironmentBrief):
        with self.db.connect() as c:
            c.execute("BEGIN IMMEDIATE")
            row = c.execute("SELECT body FROM environment_projects WHERE id=?", (brief.id,)).fetchone()
            if row and json.loads(row[0]) != brief.model_dump(mode="json"):
                raise Conflict("ID bối cảnh đã có brief khác; dùng phase version để sửa thiết kế")
            c.execute("INSERT OR IGNORE INTO environment_projects VALUES(?,?)", (brief.id, brief.model_dump_json()))
        return self.get(brief.id)

    def brief(self, id):
        with self.db.connect() as c:
            row = c.execute("SELECT body FROM environment_projects WHERE id=?", (id,)).fetchone()
        if not row:
            raise KeyError(id)
        return EnvironmentBrief.model_validate_json(row[0])

    def list(self):
        with self.db.connect() as c:
            ids = [r[0] for r in c.execute("SELECT id FROM environment_projects ORDER BY id")]
        return [self.get(id) for id in ids]

    def artifact(self, id, phase, version=None):
        self.brief(id)
        if phase not in PHASES:
            raise ValueError("Unknown environment phase")
        with self.db.connect() as c:
            row = c.execute("SELECT * FROM environment_artifacts WHERE project_id=? AND phase=? " +
                            ("AND version=?" if version else "ORDER BY version DESC LIMIT 1"),
                            (id, phase, version) if version else (id, phase)).fetchone()
        if not row:
            raise KeyError(f"{id}/{phase}")
        return {"phase": phase, "version": row["version"], "fingerprint": row["fingerprint"],
                "dependencies": json.loads(row["dependencies"]), "payload": json.loads(row["body"]),
                "note": row["note"], "created_at": row["created_at"]}

    def heads(self, id):
        self.brief(id)
        with self.db.connect() as c:
            rows = c.execute("SELECT phase,MAX(version) AS version FROM environment_artifacts WHERE project_id=? GROUP BY phase", (id,)).fetchall()
        return {r["phase"]: self.artifact(id, r["phase"], r["version"]) for r in rows}

    def stale(self, phase, heads):
        artifact = heads.get(phase)
        if not artifact:
            return False
        return any(dep not in heads or heads[dep]["version"] != version or self.stale(dep, heads)
                   for dep, version in artifact["dependencies"].items())

    def get(self, id):
        brief, heads = self.brief(id), self.heads(id)
        return {"brief": brief.model_dump(mode="json"), "phases": [
            {**phase, "version": heads[phase["id"]]["version"] if phase["id"] in heads else 0,
             "stale": self.stale(phase["id"], heads)} for phase in PHASES.values()],
            "gate": self.gate(id, heads), "history": self.history(id), "render_jobs": self.render_jobs(id)}

    def render_jobs(self, id):
        if not self.artwork:
            return []
        with self.db.connect() as c:
            rows = c.execute("SELECT job_id FROM environment_renders WHERE project_id=?", (id,)).fetchall()
        return [self.artwork.get(row[0]).model_dump(mode="json") for row in rows]

    def baseline(self, id):
        with self.db.connect() as c:
            row = c.execute("SELECT * FROM environment_reviews r WHERE project_id=? AND decision='approve' "
                            "AND id=(SELECT MAX(id) FROM environment_reviews x WHERE x.project_id=r.project_id AND x.image_version=r.image_version) ORDER BY id DESC LIMIT 1", (id,)).fetchone()
        if not row:
            return None
        snapshot = json.loads(row["snapshot"])
        return {"environment": {"id": id, "version": row["image_version"]}, "snapshot": snapshot,
                "layout": self.artifact(id, "environment-design", snapshot["environment-design"])["payload"],
                "images": self.artifact(id, "image-generation", row["image_version"])["payload"]}

    def catalog(self):
        with self.db.connect() as c:
            ids = [r[0] for r in c.execute("SELECT id FROM environment_projects ORDER BY id")]
        values = []
        for id in ids:
            baseline = self.baseline(id)
            if not baseline:
                continue
            images = EnvironmentImages.model_validate(baseline["images"])
            try:
                for item in images.assets:
                    self.require_part(item.asset, approved=True)
            except (ValueError, KeyError):
                continue
            for item in images.assets:
                if item.purpose != "background":
                    continue
                stack = next((v for v in images.layer_stacks if v.camera_id == item.camera_id and v.variant_id == item.variant_id), None)
                values.append({"environment": baseline["environment"], "name": self.brief(id).name,
                    "camera_id": item.camera_id, "variant_id": item.variant_id,
                    "background": item.asset.model_dump(), "layers": [v.model_dump() for v in stack.layers] if stack else [],
                    "actor_area": baseline["layout"]["actor_area"], "approved": True})
        return values

    def history(self, id):
        with self.db.connect() as c:
            return [dict(r) for r in c.execute("SELECT phase,version,note,created_at FROM environment_artifacts WHERE project_id=? ORDER BY created_at", (id,))]

    def inputs(self, id, phase):
        heads = self.heads(id)
        if phase not in PHASES:
            raise ValueError("Unknown environment phase")
        for dep in PHASES[phase]["requires"]:
            if dep not in heads or self.stale(dep, heads):
                raise Conflict(f"Cần chạy/cập nhật phase {dep} trước")
        return heads, {dep: heads[dep]["version"] for dep in PHASES[phase]["requires"]}

    def check_payload(self, phase, model, heads):
        def payload(name):
            return heads[name]["payload"]

        if isinstance(model, WorldBible):
            # Region/period are intentional creative constraints, never inferred from the machine locale.
            if not model.region.strip() or not model.period.strip():
                raise ValueError("World Bible needs a region and period")
        if isinstance(model, EnvironmentSpecification):
            if model.location_id not in {v["id"] for v in payload("world-building")["locations"]}:
                raise ValueError("Environment location is absent from the Location Registry")
        if isinstance(model, PropRegistry):
            sources = {v["id"] for v in payload("visual-research")["sources"]}
            objects = {v["id"] for v in payload("environment-design")["objects"]}
            if len({p.id for p in model.props}) != len(model.props):
                raise ValueError("Prop IDs must be unique")
            for prop in model.props:
                if not set(prop.source_ids).issubset(sources) or (prop.layout_object_id and prop.layout_object_id not in objects):
                    raise ValueError("Prop references an unknown source/layout object")
                if prop.asset:
                    self.require_part(prop.asset, kinds={"prop"})
        if isinstance(model, EnvironmentImages):
            spec = payload("environment-design")
            cameras = {v["id"] for v in spec["cameras"]}
            variants = {v["id"] for v in spec["variants"]}
            objects = {v["id"] for v in spec["objects"]}
            for asset in model.assets:
                if asset.camera_id not in cameras or asset.variant_id not in variants or not set(asset.object_ids).issubset(objects):
                    raise ValueError("Image references an unknown camera/variant/object")
                kinds = {"background"} if asset.purpose == "background" else {"background", "prop"}
                self.require_part(asset.asset, kinds=kinds)
            pairs = {(a.camera_id, a.variant_id) for a in model.assets if a.purpose == "background"}
            asset_refs = {(a.asset.id, a.asset.version) for a in model.assets}
            for stack in model.layer_stacks:
                if (stack.camera_id, stack.variant_id) not in pairs:
                    raise ValueError("A layer stack needs a matching base background")
                for layer in stack.layers:
                    if layer.asset:
                        if (layer.asset.id, layer.asset.version) not in asset_refs:
                            raise ValueError("Layer asset must be declared in the image manifest")
                        self.require_part(layer.asset)
        if phase in {"visual-continuity", "visual-qa"}:
            images = EnvironmentImages.model_validate(payload("image-generation"))
            available = {(v.asset.id, v.asset.version) for v in images.assets}
            inspected = {(v.id, v.version) for v in model.inspected_assets}
            if not inspected.issubset(available):
                raise ValueError("Review claims to inspect an asset outside this image snapshot")
            if model.visual_input_available and (images.state != "ready" or not inspected):
                raise ValueError("Review needs actual, ready image inputs")
            if phase == "visual-continuity":
                spec = payload("environment-design")
                if not set(model.checked_camera_ids).issubset({v["id"] for v in spec["cameras"]}) or not set(model.checked_object_ids).issubset({v["id"] for v in spec["objects"]}):
                    raise ValueError("Continuity references unknown camera/object IDs")

    def require_part(self, ref, kinds=None, approved=False):
        part = AssetPart.model_validate(self.db.require_active("parts", ref.id, ref.version))
        if not part.image or (kinds and part.kind not in kinds):
            raise ValueError("Environment assets must be raster backgrounds/props")
        validate_image(self.db, part)
        if approved and not part.approved:
            raise ValueError(f"Chưa duyệt tài nguyên {ref.id}@{ref.version}")
        return part

    def submit(self, id, phase, submission, expected_dependencies=None):
        heads, dependencies = self.inputs(id, phase)
        if expected_dependencies is not None and dependencies != expected_dependencies:
            raise Conflict("Đầu vào đã thay đổi trong lúc agent chạy; bỏ kết quả cũ")
        previous = heads.get(phase)
        previous_version = previous["version"] if previous else 0
        if submission.expected_version != previous_version:
            raise Conflict("Phase đã thay đổi; tải lại phiên bản mới")
        model = PHASE_MODELS[phase].model_validate(submission.payload)
        if isinstance(model, WorldBible):
            brief = self.brief(id)
            if model.region.strip() != brief.region.strip() or model.period.strip() != brief.period.strip():
                raise ValueError("World Bible phải giữ nguyên vùng và thời kỳ đã chọn trong brief")
        self.check_payload(phase, model, heads)
        body = model.model_dump(mode="json")
        key = fingerprint({"payload": body, "dependencies": dependencies})
        if previous and previous["fingerprint"] == key:
            return {**previous, "reused": True}
        with self.db.connect() as c:
            c.execute("BEGIN IMMEDIATE")
            current = c.execute("SELECT phase,MAX(version) AS version FROM environment_artifacts WHERE project_id=? GROUP BY phase", (id,)).fetchall()
            versions = {r["phase"]: r["version"] for r in current}
            if versions.get(phase, 0) != previous_version or any(versions.get(p) != v for p, v in dependencies.items()):
                raise Conflict("Handoff đã thay đổi trong lúc xử lý; kết quả chưa được lưu")
            c.execute("INSERT INTO environment_artifacts VALUES(?,?,?,?,?,?,?,?)",
                      (id, phase, previous_version + 1, key, json.dumps(dependencies),
                       json.dumps(body, ensure_ascii=False), submission.note, time.time()))
        self.db.event("environment.phase", {"id": id, "phase": phase, "version": previous_version + 1})
        return {**self.artifact(id, phase), "reused": False}

    async def run(self, id, phase, expected_version, correction=None):
        if phase == "image-generation":
            raise ValueError("Image generation uses explicit render requests or imported image manifests")
        if not self.runtime:
            raise ValueError("Codex runtime unavailable")
        heads, dependencies = self.inputs(id, phase)
        if expected_version != heads.get(phase, {}).get("version", 0):
            raise Conflict("Phase đã thay đổi; chưa gọi agent cho dữ liệu cũ")
        context = {"brief": self.brief(id).model_dump(), "handoffs": {p: heads[p]["payload"] for p in dependencies},
                   "previous": heads.get(phase, {}).get("payload"), "visual_input_available": False,
                   "repository_root": str(ROOT)}
        context["character_catalog"] = self.db.active_library("characters")
        context["image_roles"] = []
        if correction:
            context["repair_feedback"] = correction
        images = []
        if phase in {"visual-continuity", "visual-qa"}:
            for asset in heads["image-generation"]["payload"]["assets"]:
                part = self.require_part(PartRef.model_validate(asset["asset"]))
                images.append(self.cfg.data_dir / part.image.path)
                context["image_roles"].append({"index": len(images), "role": "environment-target", "asset": asset["asset"]})
            context["visual_input_available"] = bool(images)
            context["approved_baseline"] = baseline = self.baseline(id)
            if baseline:
                for asset in baseline["images"]["assets"]:
                    part = self.require_part(PartRef.model_validate(asset["asset"]))
                    images.append(self.cfg.data_dir / part.image.path)
                    context["image_roles"].append({"index": len(images), "role": "approved-environment-baseline", "asset": asset["asset"]})
            for character in context["character_catalog"]:
                if character.get("base_sprite"):
                    part = AssetPart.model_validate(self.db.get("parts", **character["base_sprite"]))
                    if part.image:
                        validate_image(self.db, part)
                        images.append(self.cfg.data_dir / part.image.path)
                        context["image_roles"].append({"index": len(images), "role": "chibi-reference", "character_id": character["id"]})
        config = PHASES[phase]
        result = await self.runtime.run(config["agent"], context, PHASE_MODELS[phase], images=images or None,
                                        skill_name=config["skill"])
        from .environment_models import PhaseSubmission
        return self.submit(id, phase, PhaseSubmission(payload=result.model_dump(mode="json"), expected_version=expected_version,
                                                       note="Codex phase output; requires review"), expected_dependencies=dependencies)

    async def enqueue_render(self, id, request):
        heads, dependencies = self.inputs(id, "image-generation")
        research = ResearchManifest.model_validate(heads["visual-research"]["payload"])
        if any(not s.verified or s.rights == "unknown" for s in research.sources) or any(c.confidence != "verified" for c in research.claims):
            raise ValueError("Kiểm chứng nghiên cứu, niên đại và quyền tham chiếu trước khi dùng quota sinh ảnh")
        if not self.artwork:
            raise ValueError("Artwork queue unavailable")
        spec = heads["environment-design"]["payload"]
        camera = next((v for v in spec["cameras"] if v["id"] == request.camera_id), None)
        variant = next((v for v in spec["variants"] if v["id"] == request.variant_id), None)
        objects = {v["id"]: v for v in spec["objects"]}
        if not camera or not variant or not set(request.object_ids).issubset(objects):
            raise ValueError("Unknown environment camera, variant or object")
        capability = await image_engine(self.cfg).probe()
        if not capability["available"]:
            raise ValueError(capability["reason"])
        if request.reference and not capability.get("reference_supported"):
            raise ValueError("Engine chưa xác nhận khả năng dùng ảnh tham chiếu")
        environment = self.brief(id)
        layout = {k:v for k,v in spec.items() if k not in {"cameras","variants"}}
        if request.kind == "prop":
            layout["objects"] = [objects[o] for o in request.object_ids]
        else:
            # Movable props are generated separately and composited by the episode.
            layout["objects"] = [obj for obj in layout["objects"] if obj.get("fixed", True)]
        layout["objects"] = [{k:v for k,v in item.items() if k in {"id","kind","position_m","footprint_m","height_m","material","mounting","interactive"}} for item in layout["objects"]]
        direction = dict(heads["art-direction"]["payload"])
        if request.visual_style == "flat_2d":
            direction.update(style="Original flat 2D story cartoon", linework="Clear dark ink outlines",
                             lighting="Broad flat colors, minimal shading", character_harmony="Match outlined 2D characters; no sticker borders")
        compact_direction = {k:(v[:100] if isinstance(v,str) else [str(item)[:60] for item in v[:4]]) for k,v in direction.items()}
        compact_direction["palette"] = [re.search(r"#[a-fA-F0-9]{6}",v).group(0) if re.search(r"#[a-fA-F0-9]{6}",v) else v[:30] for v in direction["palette"]]
        columns=["id","kind","position_m","footprint_m","height_m","material","mounting","interactive"]
        layout["object_columns"] = columns
        layout["objects"] = [[item.get(k) for k in columns] for item in layout["objects"]]
        brief = {"environment": {"name":environment.name,"brief":environment.brief[:400],"region":environment.region,"period":environment.period}, "art_direction": compact_direction,
                 "layout": layout, "camera": camera, "lighting": {k:v for k,v in variant.items() if k!="unchanged_object_ids"},
                 "correction": request.correction,
                 "invariants": "Preserve fixed layout, identity, materials, proportions and all non-target details. No text or people. Semi-realistic 2D Vietnamese environment; preserve acting space for chibi characters."}
        if request.visual_style == "flat_2d":
            brief["invariants"] = "Preserve fixed layout, identity, materials and non-target details. Original flat 2D ink-and-color Vietnamese environment, not semi-realistic. No text or people. Clear acting space."
        if request.kind == "prop":
            brief["prop_specifications"] = [p for p in heads["prop-design"]["payload"]["props"] if p["id"] in request.object_ids]
        prompt = fit_environment_prompt(brief)
        # Identical requests across episodes reuse the same queued/completed artwork job.
        key = fingerprint({"environment": id, "dependencies": dependencies, "request": request.model_dump(mode="json", exclude={"visual_style", "image_format"}) if request.visual_style == "series" and request.image_format == "portrait" else request.model_dump(mode="json"),
                           "engine": self.cfg.image_engine, "model": self.cfg.image_model})
        if self.inputs(id, "image-generation")[1] != dependencies:
            raise Conflict("Thiết kế thay đổi trong lúc kiểm tra engine; chưa xếp hàng ảnh")
        job = self.artwork.enqueue(ArtworkRequest(request_key="env-" + key[:60], asset_id=request.asset_id,
                                                  name=request.name, kind=request.kind, prompt=prompt,
                                                  reference=request.reference, visual_style=request.visual_style, image_format=request.image_format, tags=["environment", id, request.camera_id, request.variant_id]))
        with self.db.connect() as c:
            c.execute("INSERT OR IGNORE INTO environment_renders VALUES(?,?,?,?)",
                      (job.id, id, request.model_dump_json(), json.dumps(dependencies)))
        return {"job": job.model_dump(mode="json"), "capability": capability, "dependencies": dependencies}

    def collect(self, id, request):
        from .environment_models import EnvironmentRender, PhaseSubmission
        heads, dependencies = self.inputs(id, "image-generation")
        previous = heads.get("image-generation", {}).get("payload")
        manifest = EnvironmentImages.model_validate(previous) if previous else EnvironmentImages(
            state="blocked", engine=self.cfg.image_engine, blockers=["Chưa nhận ảnh"])
        replacements = {}
        for job_id in request.job_ids:
            with self.db.connect() as c:
                row = c.execute("SELECT * FROM environment_renders WHERE job_id=? AND project_id=?", (job_id, id)).fetchone()
            if not row:
                raise ValueError("Job không thuộc bối cảnh này")
            if json.loads(row["dependencies"]) != dependencies:
                raise Conflict("Job dùng thiết kế cũ; không tự gắn vào snapshot mới")
            job = self.artwork.get(job_id)
            if job.state != "completed" or not job.result:
                raise ValueError("Job ảnh chưa hoàn tất; không tạo manifest giả")
            render = EnvironmentRender.model_validate_json(row["request"])
            part = self.require_part(job.result)
            from .environment_models import GeneratedEnvironmentAsset
            asset = GeneratedEnvironmentAsset(asset=job.result, purpose=render.kind,
                camera_id=render.camera_id, variant_id=render.variant_id, object_ids=render.object_ids,
                prompt=job.request.prompt, provenance=f"artwork-job:{job_id};sha256:{part.image.sha256}")
            manifest.assets = [v for v in manifest.assets if not (v.asset.id == asset.asset.id and
                v.camera_id == asset.camera_id and v.variant_id == asset.variant_id)] + [asset]
            replacements[asset.asset.id] = asset.asset
        if request.layer_stacks is not None:
            manifest.layer_stacks = request.layer_stacks
        else:
            for stack in manifest.layer_stacks:
                for layer in stack.layers:
                    if layer.asset and layer.asset.id in replacements:
                        layer.asset = replacements[layer.asset.id]
        manifest.state, manifest.blockers = "ready", []
        return self.submit(id, "image-generation", PhaseSubmission(payload=manifest.model_dump(mode="json"),
            expected_version=request.expected_version, note="Collected actual artwork results; unaffected assets reused"),
            expected_dependencies=dependencies)

    def gate(self, id, heads=None):
        heads = self.heads(id) if heads is None else heads
        blockers = [f"Thiếu phase {p}" for p in PHASES if p not in heads]
        blockers += [f"Phase {p} đã cũ so với đầu vào" for p in heads if self.stale(p, heads)]
        issues, score, coverage = [], None, {}
        if "visual-research" in heads:
            research = ResearchManifest.model_validate(heads["visual-research"]["payload"])
            if any(not v.verified or v.rights == "unknown" for v in research.sources):
                blockers.append("Nguồn tham chiếu hoặc quyền sử dụng chưa được kiểm chứng")
            if any(v.confidence != "verified" for v in research.claims):
                blockers.append("Còn chi tiết văn hóa/thời kỳ chưa được kiểm chứng")
        if "image-generation" in heads:
            images = EnvironmentImages.model_validate(heads["image-generation"]["payload"])
            if images.state != "ready":
                blockers.extend(images.blockers)
            if not any(v.purpose == "background" for v in images.assets):
                blockers.append("Chưa có ảnh background để duyệt môi trường")
            coverage["rendered"] = sorted({v.camera_id + "/" + v.variant_id for v in images.assets if v.purpose == "background"})
        if "visual-continuity" in heads:
            continuity = heads["visual-continuity"]["payload"]
            issues.extend(continuity["issues"])
            if not continuity["visual_input_available"]:
                blockers.append("Chưa kiểm tra continuity trên ảnh thực tế")
            elif "image-generation" in heads:
                required = {(v["asset"]["id"], v["asset"]["version"]) for v in heads["image-generation"]["payload"]["assets"]}
                if not required.issubset({(v["id"], v["version"]) for v in continuity["inspected_assets"]}):
                    blockers.append("Continuity chưa kiểm tra đủ asset trong snapshot")
                cameras = {v["camera_id"] for v in heads["image-generation"]["payload"]["assets"]}
                if not cameras.issubset(set(continuity["checked_camera_ids"])):
                    blockers.append("Continuity chưa kiểm tra đủ góc máy đã có ảnh")
                objects = {v["id"] for v in heads["environment-design"]["payload"]["objects"] if v["fixed"]}
                if not objects.issubset(set(continuity["checked_object_ids"])):
                    blockers.append("Continuity chưa kiểm tra đủ vật thể cố định")
        baseline = self.baseline(id)
        if baseline and "environment-design" in heads:
            current = {v["id"]: v for v in heads["environment-design"]["payload"]["objects"]}
            for old in baseline["layout"]["objects"]:
                if old["fixed"] and (old["id"] not in current or any(old[key] != current[old["id"]][key] for key in ("position_m", "footprint_m", "height_m", "mounting", "material"))):
                    issues.append({"category": "continuity", "severity": "critical", "object_id": old["id"],
                                   "asset_id": None, "description": f"Vật cố định {old['id']} khác layout đã duyệt",
                                   "evidence": "So sánh metadata layout theo mét với snapshot được người dùng duyệt."})
        if "visual-qa" in heads:
            qa = EnvironmentQA.model_validate(heads["visual-qa"]["payload"])
            issues.extend(v.model_dump() for v in qa.issues)
            if qa.scores:
                score = round(sum(getattr(qa.scores, key) * weight for key, weight in WORKFLOW["weights"].items()) / 100, 2)
            if not qa.visual_input_available or score is None:
                blockers.append("Chưa QA hình ảnh thực tế; không có điểm thị giác hợp lệ")
            elif score < WORKFLOW["threshold"]:
                blockers.append(f"Điểm {score} dưới ngưỡng {WORKFLOW['threshold']}")
            available = {(v["asset"]["id"], v["asset"]["version"]) for v in heads.get("image-generation", {}).get("payload", {}).get("assets", [])}
            inspected = {(v.id, v.version) for v in qa.inspected_assets}
            if not available.issubset(inspected):
                blockers.append("QA chưa kiểm tra đủ các asset của snapshot")
        for issue in issues:
            if issue["severity"] in {"critical", "major"}:
                blockers.append(issue["description"])
        repairs = [{**issue, "phase": REPAIR[issue["category"]], "regenerate_all": False} for issue in issues]
        return {"score": score, "threshold": WORKFLOW["threshold"], "passed": not blockers,
                "human_review_required": True, "blockers": list(dict.fromkeys(blockers)),
                "repairs": repairs, "coverage": coverage}

    def review(self, id, review, expected_snapshot=None):
        heads = self.heads(id)
        qa = heads.get("visual-qa")
        if not qa or qa["version"] != review.expected_version:
            raise Conflict("QA đã thay đổi hoặc chưa tồn tại")
        if "image-generation" not in heads:
            raise ValueError("Chưa có image snapshot")
        if review.decision == "approve":
            gate = self.gate(id, heads)
            if not gate["passed"]:
                raise ValueError("; ".join(gate["blockers"]))
            for item in heads["image-generation"]["payload"]["assets"]:
                self.require_part(PartRef.model_validate(item["asset"]), approved=True)
        snapshot = {p: v["version"] for p, v in heads.items()}
        if expected_snapshot is not None and snapshot != expected_snapshot:
            raise Conflict("Bộ hình hoặc thiết kế khác snapshot vừa xem; chưa duyệt bối cảnh mới")
        with self.db.connect() as c:
            c.execute("BEGIN IMMEDIATE")
            current = {r[0]: r[1] for r in c.execute("SELECT phase,MAX(version) FROM environment_artifacts WHERE project_id=? GROUP BY phase", (id,))}
            if current != snapshot:
                raise Conflict("Artifact thay đổi trong lúc duyệt; xem lại phiên bản mới")
            c.execute("INSERT INTO environment_reviews(project_id,image_version,qa_version,decision,reviewer,note,snapshot,created_at) VALUES(?,?,?,?,?,?,?,?)",
                      (id, snapshot["image-generation"], qa["version"], review.decision, review.reviewer,
                       review.note, json.dumps(snapshot), time.time()))
        self.db.event("environment.review", {"id": id, "decision": review.decision, "snapshot": snapshot})
        return {"decision": review.decision, "snapshot": snapshot}

    def approved_images(self, ref):
        with self.db.connect() as c:
            row = c.execute("SELECT decision FROM environment_reviews WHERE project_id=? AND image_version=? ORDER BY id DESC LIMIT 1", (ref.id, ref.version)).fetchone()
        if not row or row[0] != "approve":
            raise ValueError("Bối cảnh chưa có phê duyệt thủ công cho image snapshot này")
        return EnvironmentImages.model_validate(self.artifact(ref.id, "image-generation", ref.version)["payload"])

    def apply(self, id, request, pipeline):
        images = self.approved_images(PartRef(id=id, version=request.image_version))
        base = next((v for v in images.assets if v.purpose == "background" and v.camera_id == request.camera_id and v.variant_id == request.variant_id), None)
        if not base:
            raise ValueError("Chưa có background đã duyệt cho góc máy/ánh sáng này")
        stack = next((v for v in images.layer_stacks if v.camera_id == request.camera_id and v.variant_id == request.variant_id), None)
        return pipeline.edit_scene(request.episode_id, request.scene_id, SceneEdit(
            background=base.asset, environment=PartRef(id=id, version=request.image_version),
            layers=stack.layers if stack else []))

    def validate_scene(self, scene):
        if not scene.environment:
            return
        images = self.approved_images(scene.environment)
        candidates = [v for v in images.assets if v.purpose == "background" and v.asset == scene.background]
        for candidate in candidates:
            stack = next((v for v in images.layer_stacks if v.camera_id == candidate.camera_id and v.variant_id == candidate.variant_id), None)
            if scene.layers == (stack.layers if stack else []):
                return
        raise ValueError("Cảnh không khớp snapshot bối cảnh đã duyệt")

    def validate_skills(self):
        return {p: str(skill_path(v["skill"]).relative_to(ROOT)).replace("\\", "/") for p, v in PHASES.items()}
