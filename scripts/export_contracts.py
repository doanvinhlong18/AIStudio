import json
from pathlib import Path
from studio.models import Contracts

root = Path(__file__).resolve().parents[1]
(root / "contracts").mkdir(exist_ok=True)
(root / "contracts/schema.json").write_text(
    json.dumps(Contracts.model_json_schema(mode="serialization"), ensure_ascii=False, indent=2),
    encoding="utf-8",
)
