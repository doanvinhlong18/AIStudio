"""Use an existing unrestricted local 9Router key without displaying it or modifying 9Router."""

import argparse
import json
import os
import sqlite3
from pathlib import Path
import httpx
from dotenv import dotenv_values
from studio.settings import ROOT

parser = argparse.ArgumentParser()
parser.add_argument("--url", default="http://127.0.0.1:20128/v1")
parser.add_argument("--model")
parser.add_argument("--list", action="store_true")
args = parser.parse_args()
db_path = Path(os.environ["APPDATA"]) / "9router/db/data.sqlite"
connection = sqlite3.connect(db_path.as_uri() + "?mode=ro", uri=True)
rows = connection.execute(
    "SELECT key FROM apiKeys WHERE isActive=1 AND accessRestricted=0 "
    "AND (expiresAt IS NULL OR expiresAt='') ORDER BY createdAt DESC"
).fetchall()
if not rows:
    raise SystemExit("No existing unrestricted key available. Configure .env manually; no key was created.")
key = rows[0][0]
response = httpx.get(args.url.rstrip("/") + "/models", headers={"Authorization": "Bearer " + key}, timeout=10)
response.raise_for_status()
models = [m["id"] for m in response.json().get("data", [])]
if args.list:
    print(json.dumps([m for m in models if m.startswith("cx/")]))
    raise SystemExit(0)
codex = [m for m in models if m.startswith("cx/") and "codex" in m.lower()]
if not codex:
    codex = [m for m in models if m.startswith("cx/") and "auto-review" not in m and "security" not in m]
model = args.model or next((m for m in codex if "5.3-codex" in m), codex[0] if codex else None)
if not model or model not in models:
    raise SystemExit("Choose an actual Codex model alias with --model. No project configuration changed.")
env_path = ROOT / ".env"
existing = dict(dotenv_values(env_path if env_path.exists() else ROOT / ".env.example"))
existing.update(
    STUDIO_RUNTIME="router", STUDIO_ROUTER_URL=args.url, STUDIO_ROUTER_KEY=key, STUDIO_CODEX_MODEL=model
)
env_path.write_text(
    "\n".join(k + "=" + json.dumps(v or "") for k, v in existing.items()) + "\n", encoding="utf-8"
)
print(json.dumps({"configured": True, "url": args.url, "model": model, "key": "[stored only in .env]"}))
