import json
from pathlib import Path
from studio.models import Contracts
from studio.environment_models import PHASE_MODELS

root = Path(__file__).resolve().parents[1]
(root / "contracts").mkdir(exist_ok=True)
(root / "contracts/schema.json").write_text(
    json.dumps(Contracts.model_json_schema(mode="serialization"), ensure_ascii=False, indent=2),
    encoding="utf-8",
)
schema_dir = root / "schemas/environment"
schema_dir.mkdir(parents=True, exist_ok=True)
for phase, model in PHASE_MODELS.items():
    (schema_dir / f"{phase}.schema.json").write_text(
        json.dumps(model.model_json_schema(mode="serialization"), ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
