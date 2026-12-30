"""Project-scoped environment CLI. No credentials or global skill setup required to inspect/submit."""

import argparse
import asyncio
import json
import sys
from pathlib import Path

from studio.artwork import Artwork
from studio.db import Database
from studio.environment_models import (
    EnvironmentApply, EnvironmentBrief, EnvironmentCollect, EnvironmentRender,
    EnvironmentReview, PhaseSubmission,
)
from studio.environments import Environments, PHASES
from studio.image_engines import image_engine
from studio.runtime import CodexRuntime
from studio.settings import Settings


def read_json(path):
    return json.loads(Path(path).read_text(encoding="utf-8-sig"))


async def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data-dir", help="Optional isolated data directory; relative to repository root")
    parser.add_argument("--engine", choices=["9router", "codex-native"], help="Explicit image engine for this invocation")
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("engines")
    commands.add_parser("validate-skills")
    init = commands.add_parser("init")
    init.add_argument("file")
    show = commands.add_parser("show")
    show.add_argument("id")
    show.add_argument("--phase", choices=PHASES)
    show.add_argument("--version", type=int)
    for name in ("submit", "run"):
        command = commands.add_parser(name)
        command.add_argument("id")
        command.add_argument("phase", choices=PHASES)
        command.add_argument("--expected-version", type=int, required=True)
        if name == "submit":
            command.add_argument("file")
            command.add_argument("--note", default="Manual artifact handoff")
    for name in ("render", "collect", "review", "apply"):
        command = commands.add_parser(name)
        command.add_argument("id")
        command.add_argument("file", help="JSON request matching the documented contract")
    args = parser.parse_args()
    cfg = Settings()
    if args.data_dir:
        cfg.data_dir = Path(args.data_dir)
    if args.engine:
        cfg.image_engine = args.engine
    cfg.prepare()
    db = Database(cfg.data_dir / "studio.sqlite3")
    runtime = CodexRuntime(cfg, db)
    artwork = Artwork(cfg, db, runtime)
    service = Environments(cfg, db, runtime, artwork)
    try:
        if args.command == "engines":
            result = {"selected": cfg.image_engine, "engines": [
                await image_engine(cfg, "codex-native").probe(), await image_engine(cfg, "9router").probe()]}
        elif args.command == "validate-skills":
            result = service.validate_skills()
        elif args.command == "init":
            value = read_json(args.file)
            result = service.create(EnvironmentBrief.model_validate(value.get("brief", value)))
        elif args.command == "show":
            result = service.artifact(args.id, args.phase, args.version) if args.phase else service.get(args.id)
        elif args.command == "submit":
            value = read_json(args.file)
            result = service.submit(args.id, args.phase, PhaseSubmission(payload=value.get("phases", {}).get(args.phase, value),
                expected_version=args.expected_version, note=args.note))
        elif args.command == "run":
            result = await service.run(args.id, args.phase, args.expected_version)
        elif args.command == "render":
            result = await service.enqueue_render(args.id, EnvironmentRender.model_validate(read_json(args.file)))
        elif args.command == "collect":
            result = service.collect(args.id, EnvironmentCollect.model_validate(read_json(args.file)))
        elif args.command == "review":
            result = service.review(args.id, EnvironmentReview.model_validate(read_json(args.file)))
        else:
            from studio.media import Media
            from studio.pipeline import Pipeline
            result = service.apply(args.id, EnvironmentApply.model_validate(read_json(args.file)),
                                   Pipeline(cfg, db, runtime, Media(cfg, db))).model_dump(mode="json")
        print(json.dumps(result, ensure_ascii=False, indent=2))
    except (ValueError, KeyError, RuntimeError, OSError) as exc:
        print(runtime.redact(str(exc)), file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    raise SystemExit(asyncio.run(main()))
