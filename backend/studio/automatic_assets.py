"""Durable asset preparation using the existing environment/artwork queues and review gates."""

import asyncio

from .assets import catalog, digest, validate_image
from .artwork import Artwork
from .automatic_models import AutomaticAssetPlan
from .automatic_research import ResearchBlocked, research
from .db import Conflict
from .environment_models import (
    EnvironmentBrief,
    EnvironmentCollect,
    EnvironmentRender,
    EnvironmentReview,
    PhaseSubmission,
)
from .environments import Environments, PHASES
from .models import AssetPart, QARepairPlan, Status, StudioAssetReview
from .continuity import location_asset_schema, location_context


class AssetsBlocked(ValueError):
    pass


class AutomaticAssets:
    def __init__(self, cfg, db, runtime, *, environments=None, artwork=None, researcher=research):
        self.cfg, self.db, self.runtime = cfg, db, runtime
        self.artwork = artwork or Artwork(cfg, db, runtime)
        self.environments = environments or Environments(cfg, db, runtime, self.artwork)
        self.researcher = researcher

    def key(self, ep):
        script = ep.script.model_dump()
        for scene in script["scenes"]:
            if not scene.get("speech"):
                scene.pop("speech", None)  # Preserve recovery keys of legacy speech formats.
            if scene.get("location_id") is None:
                scene.pop("location_id", None)  # Keep pre-location recovery keys stable.
        return "automatic-assets:" + digest(
            {
                "episode": ep.id,
                "script": script,
                "qa": ep.qa_feedback.model_dump() if ep.qa_feedback else None,
                "style": ep.style_snapshot or self.db.get("series", "main")["style"],
                **(
                    {"visual_style": ep.visual_style, "video_format": ep.video_format}
                    if ep.style_snapshot
                    else {}
                ),
            }
        )

    def check(self, ep):
        current = self.db.episode(ep.id)
        if current.revision != ep.revision or current.status != Status.RUNNING:
            raise Conflict("Tập phim đã đổi hoặc tạm dừng; dừng chuẩn bị hình cho bản cũ")

    def save(self, key, state):
        self.db.capability(key, state)

    async def build(self, ep):
        self.check(ep)
        key = self.key(ep)
        state = self.db.capability(key)
        if not state:
            schema = location_asset_schema(ep.script, AutomaticAssetPlan)
            plan = await self.runtime.run(
                "art",
                {
                    "idea": ep.idea,
                    "script": ep.script.model_dump(),
                    "screenplay": ep.screenplay.model_dump() if ep.screenplay_approved and ep.screenplay else None,
                    "location_continuity": location_context(ep.script),
                    "cast_blueprint": ep.cast_blueprint.model_dump() if ep.cast_blueprint else None,
                    "qa_feedback": ep.qa_feedback.model_dump() if ep.qa_feedback else None,
                    "library": catalog(self.db),
                    "environments": self.environments.catalog(),
                    "series": {
                        **self.db.get("series", "main"),
                        "style": ep.style_snapshot or self.db.get("series", "main")["style"],
                    },
                    "duration_range": ep.duration_range,
                    "video_format": ep.video_format,
                    "visual_style": ep.visual_style,
                },
                schema,
                ep.id,
                skill_name="automatic-assets",
            )
            plan = schema.model_validate(plan.model_dump())
            ids = {s.id for s in ep.script.scenes}
            if any(not set(v.scene_ids).issubset(ids) for v in [*plan.environments, *plan.props]):
                raise AssetsBlocked("Kế hoạch hình có mã cảnh không thuộc tập này")
            state = {
                "plan": plan.model_dump(mode="json"),
                "projects": {},
                "jobs": [],
                "complete": False,
                "last_revision": ep.revision,
            }
            self.check(ep)
            self.save(key, state)
        plan = AutomaticAssetPlan.model_validate(state["plan"])
        if plan.duration_range and not (
            ep.duration_range[0] <= plan.duration_range[0] <= plan.duration_range[1] <= ep.duration_range[1]
        ):
            plan.duration_range = None
            state["plan"] = plan.model_dump(mode="json")
            self.save(key, state)
        if state.get("last_revision") != ep.revision:
            # This is an explicit new retry, not a worker restart; failed image requests remain opt-in.
            for id in state["jobs"]:
                if self.artwork.get(id).state == "failed":
                    self.artwork.retry(id)
            state["last_revision"] = ep.revision
            for project in state["projects"].values():
                if not project.get("image_version"):
                    project["budget_end"] = project.get("attempt", 0) + 3
            self.save(key, state)
        for task in plan.environments:
            self.check(ep)
            props = [p for p in plan.props if p.project_key == task.key]
            project = state["projects"].get(task.key)
            if task.reuse:
                self.environments.approved_images(task.reuse)
                state["projects"][task.key] = {
                    "id": task.reuse.id,
                    "image_version": task.reuse.version,
                    "reuse": True,
                }
                self.save(key, state)
                continue
            if not project:
                identity = digest(
                    {
                        "task": task.model_dump(mode="json"),
                        "props": [p.model_dump() for p in props],
                        "style": ep.style_snapshot or self.db.get("series", "main")["style"],
                        **(
                            {"visual_style": ep.visual_style, "video_format": ep.video_format}
                            if ep.style_snapshot
                            else {}
                        ),
                    }
                )[:24]
                brief = EnvironmentBrief(
                    id="auto-" + identity,
                    name=task.name,
                    brief=task.brief,
                    region=task.region,
                    period=task.period,
                    constraints=[
                        f"One main camera and one daylight variant. Output format {ep.video_format}; art direction: {ep.style_snapshot}. Clear floor for actors. Keep handoff JSON concise.",
                        "Props requested as separate images MUST appear as exact non-fixed layout object IDs and prop registry IDs: "
                        + ", ".join(p.key for p in props),
                        *[f"{p.key}: {p.name}. {p.brief}" for p in props],
                    ],
                )
                self.environments.create(brief)
                project = {"id": brief.id, "jobs": [], "attempt": 0, "reuse": False}
                state["projects"][task.key] = project
                self.save(key, state)
            await self.build_project(ep, task, props, project, key, state)
        self.check(ep)
        state["complete"] = True
        self.save(key, state)
        if plan.duration_range:
            ep.duration_range = plan.duration_range
        if state["jobs"]:
            ep.status, ep.checkpoint = Status.ASSET_REVIEW, "repair_assets_ready"
            ep.assets_approved, ep.error = False, None
        else:
            self.resume(ep, plan)
        return ep

    async def build_project(self, ep, task, props, project, key, state):
        id = project["id"]
        if project.get("image_version") and self.environments.gate(id)["passed"]:
            return
        if project.get("jobs") and self.environments.gate(id)["passed"]:
            project["image_version"] = self.environments.heads(id)["image-generation"]["version"]
            self.save(key, state)
            return
        budget_end = project.get("budget_end", 3)
        for attempt in range(project.get("attempt", 0), budget_end):
            self.check(ep)
            heads = self.environments.heads(id)
            if "visual-research" not in heads or self.environments.stale("visual-research", heads):
                manifest = await self.researcher(
                    self.cfg, self.db, self.runtime, self.environments.brief(id), task.research_queries
                )
                self.environments.submit(
                    id,
                    "visual-research",
                    PhaseSubmission(
                        payload=manifest.model_dump(mode="json"),
                        expected_version=heads.get("visual-research", {}).get("version", 0),
                        note="Fetched source pages and actual licensed reference images checked by Creative",
                    ),
                )
            for phase in ("world-building", "art-direction", "environment-design", "prop-design"):
                self.check(ep)
                heads = self.environments.heads(id)
                if phase not in heads or self.environments.stale(phase, heads):
                    await self.environments.run(id, phase, heads.get(phase, {}).get("version", 0))
            heads = self.environments.heads(id)
            spec = heads["environment-design"]["payload"]
            camera, variant = spec["cameras"][0]["id"], spec["variants"][0]["id"]
            if not {p.key for p in props}.issubset({v["id"] for v in spec["objects"]}):
                raise AssetsBlocked(
                    "Thiết kế bối cảnh chưa khai báo đủ đạo cụ cần tạo; giữ các hình đã hoàn tất để sửa tiếp."
                )
            if not {p.key for p in props}.issubset(
                {v["id"] for v in heads["prop-design"]["payload"]["props"]}
            ):
                raise AssetsBlocked(
                    "Danh mục đạo cụ chưa đủ cho kế hoạch tạo hình; cần bổ sung đúng các đạo cụ còn thiếu."
                )
            requests = []
            if task.render_background:
                requests.append(("background", task.key, task.name, []))
            requests += [("prop", p.key, p.name, [p.key]) for p in props]
            if attempt and project.get("repair_assets"):
                requests = [
                    v for v in requests if f"auto-{digest([id, v[1]])[:30]}" in project["repair_assets"]
                ]
            elif attempt:
                # A global environment composition issue does not require regenerating unrelated props.
                requests = [v for v in requests if v[0] == "background"]
            for kind, part_key, name, objects in requests:
                self.check(ep)
                request = EnvironmentRender(
                    request_key=f"auto-{digest([id, part_key, attempt])[:30]}",
                    asset_id=f"auto-{digest([id, part_key])[:30]}",
                    name=name,
                    kind=kind,
                    camera_id=camera,
                    variant_id=variant,
                    object_ids=objects,
                    correction=project.get("correction", ""),
                    visual_style=ep.visual_style,
                    image_format=ep.video_format,
                )
                request_jobs = project.setdefault("request_jobs", {})
                request_id = f"{attempt}:{part_key}"
                job_id = request_jobs.get(request_id)
                if not job_id:
                    queued = await self.environments.enqueue_render(id, request)
                    job_id = queued["job"]["id"]
                    request_jobs[request_id] = job_id
                if job_id not in project["jobs"]:
                    project["jobs"].append(job_id)
                if job_id not in state["jobs"]:
                    state["jobs"].append(job_id)
                self.save(key, state)
            current_jobs = project["jobs"][-len(requests) :] if requests else []
            while current_jobs:
                self.check(ep)
                jobs = [self.artwork.get(id) for id in current_jobs]
                failed = [j for j in jobs if j.state == "failed"]
                if failed:
                    raise AssetsBlocked(
                        "Chưa tạo xong hình: " + "; ".join(f"{j.request.name}: {j.error}" for j in failed)
                    )
                if all(j.state == "completed" for j in jobs):
                    break
                await asyncio.sleep(2)
            if current_jobs:
                heads = self.environments.heads(id)
                self.environments.collect(
                    id,
                    EnvironmentCollect(
                        job_ids=current_jobs,
                        expected_version=heads.get("image-generation", {}).get("version", 0),
                    ),
                )
            if not self.db.capability("vision"):
                raise AssetsBlocked("Cần xác minh đường đọc ảnh Codex trước khi tự kiểm tra hình mới.")
            for phase in ("visual-continuity", "visual-qa"):
                self.check(ep)
                heads = self.environments.heads(id)
                if phase not in heads or self.environments.stale(phase, heads):
                    await self.environments.run(id, phase, heads.get(phase, {}).get("version", 0))
            gate = self.environments.gate(id)
            if gate["passed"]:
                project["image_version"] = self.environments.heads(id)["image-generation"]["version"]
                project["attempt"] = attempt
                self.save(key, state)
                return
            project["attempt"] = attempt + 1
            project["correction"] = "; ".join(gate["blockers"])[:1000]
            project["repair_assets"] = list({v["asset_id"] for v in gate["repairs"] if v.get("asset_id")})
            self.save(key, state)
            if attempt + 1 < budget_end:
                order = list(PHASES)
                phases = [v["phase"] for v in gate["repairs"]]
                responsible = min(phases, key=order.index) if phases else "image-generation"
                if responsible in {
                    "visual-research",
                    "world-building",
                    "art-direction",
                    "environment-design",
                    "prop-design",
                }:
                    if responsible == "visual-research":
                        raise ResearchBlocked(
                            "Nguồn chưa giải quyết được lỗi văn hóa/thời kỳ: " + project["correction"]
                        )
                    heads = self.environments.heads(id)
                    await self.environments.run(
                        id, responsible, heads[responsible]["version"], correction=project["correction"]
                    )
        raise AssetsBlocked(
            "Hình còn lỗi sau các lượt tự sửa có giới hạn: "
            + project.get("correction", task.name)
            + ". Các hình đạt đã được giữ; Thử lại chỉ sửa phần còn lỗi."
        )

    def review(self, ep):
        state = self.db.capability(self.key(ep))
        if not state or not state.get("complete") or ep.checkpoint != "repair_assets_ready":
            raise ValueError("Bộ hình tự động chưa sẵn sàng để duyệt")
        parts, snapshots = {}, {}
        for project in state["projects"].values():
            if project.get("reuse"):
                continue
            heads = self.environments.heads(project["id"])
            if (
                heads["image-generation"]["version"] != project["image_version"]
                or not self.environments.gate(project["id"])["passed"]
            ):
                raise Conflict("Bộ hình hoặc QA đã thay đổi; cần kiểm tra lại trước khi chọn")
            snapshots[project["id"]] = {p: v["version"] for p, v in heads.items()}
            for item in heads["image-generation"]["payload"]["assets"]:
                ref = item["asset"]
                part = AssetPart.model_validate(self.db.require_active("parts", ref["id"], ref["version"]))
                validate_image(self.db, part)
                parts[(part.id, part.version)] = part
        snapshot = digest(
            {
                "episode": ep.id,
                "revision": ep.revision,
                "projects": snapshots,
                "parts": [(p.id, p.version, p.image.sha256) for p in parts.values()],
            }
        )
        self.db.capability(f"automatic-assets-review:{ep.id}:{ep.revision}:{snapshot}", snapshots)
        return StudioAssetReview(
            episode_id=ep.id,
            revision=ep.revision,
            snapshot=snapshot,
            parts=list(parts.values()),
            characters=[],
        )

    def approve(self, ep, approval):
        review = self.review(ep)
        if (
            ep.status != Status.ASSET_REVIEW
            or approval.revision != ep.revision
            or approval.snapshot != review.snapshot
        ):
            raise Conflict("Bộ hình đã thay đổi; xem lại trước khi chọn")
        expected = self.db.capability(f"automatic-assets-review:{ep.id}:{ep.revision}:{approval.snapshot}")
        with self.db.connect() as c:
            c.execute("BEGIN IMMEDIATE")
            current = c.execute(
                "SELECT body FROM documents WHERE collection='episodes' AND id=? AND version=1", (ep.id,)
            ).fetchone()
            from .models import EpisodeSpec

            value = EpisodeSpec.model_validate_json(current[0])
            if value.revision != ep.revision or value.checkpoint != "repair_assets_ready":
                raise Conflict("Tập phim đã thay đổi trong khi duyệt hình")
            for project, versions in expected.items():
                current_versions = {
                    r[0]: r[1]
                    for r in c.execute(
                        "SELECT phase,MAX(version) FROM environment_artifacts WHERE project_id=? GROUP BY phase",
                        (project,),
                    )
                }
                if current_versions != versions:
                    raise Conflict("Bộ hình đã thay đổi trong khi duyệt; xem lại snapshot mới")
            for part in review.parts:
                part.approved = True
                c.execute(
                    "UPDATE documents SET body=? WHERE collection='parts' AND id=? AND version=?",
                    (part.model_dump_json(), part.id, part.version),
                )
        state = self.db.capability(self.key(ep))
        for project in state["projects"].values():
            if project.get("reuse"):
                continue
            self.environments.review(
                project["id"],
                EnvironmentReview(
                    expected_version=expected[project["id"]]["visual-qa"],
                    reviewer="studio-user",
                    decision="approve",
                    note="Người dùng chọn toàn bộ bộ hình mới hiển thị trong tập phim",
                ),
                expected_snapshot=expected[project["id"]],
            )
        self.resume(ep, AutomaticAssetPlan.model_validate(state["plan"]))
        self.db.save_episode(ep, expected_revision=approval.revision)
        self.db.event("episode.assets_prepared", {"revision": ep.revision}, ep.id)
        return ep

    def resume(self, ep, plan):
        ep.story_assets_prepared = True
        ep.timing_repair_requested = False
        if (
            plan.duration_range
            and ep.duration_range[0]
            <= plan.duration_range[0]
            <= plan.duration_range[1]
            <= ep.duration_range[1]
        ):
            ep.duration_range = plan.duration_range
        ep.qa_repair = QARepairPlan(
            action="storyboard",
            scene_ids=list(
                dict.fromkeys(s for task in [*plan.environments, *plan.props] for s in task.scene_ids)
            )
            or [s.id for s in ep.script.scenes],
            instructions="Dùng đúng bộ hình vừa chuẩn bị và các bối cảnh được duyệt, sửa theo báo cáo QA. Giữ phân vai và giọng. Dùng visible_from/visible_until/fade_in/fade_out và prop_tracks cho diễn biến xuất hiện/hóa thân; camera pull cho lùi dần. Các ID bối cảnh cần ưu tiên: "
            + ", ".join(
                p["id"] for p in (self.db.capability(self.key(ep)) or {}).get("projects", {}).values()
            ),
        )
        ep.dirty_scenes = list(dict.fromkeys(ep.dirty_scenes + ep.qa_repair.scene_ids))
        ep.status, ep.error = Status.RUNNING, None
        ep.assets_approved = False
        ep.timeline, ep.artifacts = None, {}
        if not ep.duration_range[0] <= ep.duration <= ep.duration_range[1]:
            ep.timing_repair_requested = True
            ep.script_approved = False
            ep.checkpoint = "draft"
        else:
            ep.checkpoint = "script_ready"
