"""Execute three draft handoff fixtures in an isolated DB, never simulating live image/vision success."""

import argparse
import json
import uuid

from studio.db import Database
from studio.environment_models import EnvironmentBrief, PhaseSubmission
from studio.environments import Environments, PHASES
from studio.settings import ROOT, Settings


def verify():
    folder = ROOT / ".runtime/environment-verification" / uuid.uuid4().hex
    cfg = Settings(_env_file=None, data_dir=folder)
    cfg.prepare()
    service = Environments(cfg, Database(folder / "studio.sqlite3"))
    results = []
    for file in sorted((ROOT / "assets/environments/examples").glob("*.json")):
        fixture = json.loads(file.read_text(encoding="utf-8"))
        id = fixture["brief"]["id"]
        service.create(EnvironmentBrief.model_validate(fixture["brief"]))
        phases = []
        for phase in PHASES:
            saved = service.submit(id, phase, PhaseSubmission(payload=fixture["phases"][phase], expected_version=0))
            reused = service.submit(id, phase, PhaseSubmission(payload=fixture["phases"][phase], expected_version=1))
            assert saved["version"] == 1 and reused["reused"] and reused["version"] == 1
            phases.append(phase)
        before = service.get(id)
        assert not before["gate"]["passed"] and before["gate"]["score"] is None
        changed = dict(fixture["phases"]["prop-design"])
        changed["reuse_policy"] += " Một prop được yêu cầu kiểm tra lại riêng."
        service.submit(id, "prop-design", PhaseSubmission(payload=changed, expected_version=1))
        after = service.get(id)
        status = {p["id"]: p for p in after["phases"]}
        assert status["image-generation"]["stale"] and status["visual-qa"]["stale"]
        assert not status["environment-design"]["stale"] and status["environment-design"]["version"] == 1
        assert service.artifact(id, "image-generation", 1)["payload"]["state"] == "blocked"
        results.append({"case": id, "executed_contract_phases": phases, "cache_reuse": True,
                        "targeted_invalidation": True, "history_preserved": True,
                        "generated_images": 0, "real_visual_qa": False, "gate": before["gate"]})
    return {"schema_version": 1, "mode": "isolated-draft-contract-test", "passed": True,
            "skills": service.validate_skills(), "cases": results, "human_approved": False,
            "limits": ["No live image generation or AI visual inspection was performed by this verifier.",
                       "Example cultural/period sources remain uncertain and must be replaced by verified research.",
                       "Multi-camera visual consistency requires real images and separate visual/human review."]}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", default=".runtime/environment-verification/report.json")
    args = parser.parse_args()
    destination = (ROOT / args.out).resolve()
    if not destination.is_relative_to(ROOT.resolve()):
        parser.error("Report must stay inside the repository")
    result = verify()
    destination.parent.mkdir(parents=True, exist_ok=True)
    destination.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps({"passed": result["passed"], "mode": result["mode"], "cases": len(result["cases"]),
                      "report": destination.relative_to(ROOT).as_posix(), "generated_images": 0}, ensure_ascii=False, indent=2))
