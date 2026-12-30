# AIStudio agent instructions

Read README.md, the relevant module and tests before changing behavior. Existing roles are Creative, Art, Production and Quality; reuse them rather than adding agents. Keep credentials in ignored local configuration and preserve explicit human approvals.

## Environment / background tasks

Use workflows/environment-pipeline.yaml as the phase/agent/skill/dependency map. New discoverable skills live in .agents/skills/; existing episode skills remain in skills/. Runtime resolves both locations. All files are real project files, not links to a user skill directory.

1. visual-research -> Creative / visual-research: real sources, rights, dated regional evidence.
2. world-building -> Creative / world-building: stable location IDs and cultural rules.
3. art-direction -> Art / environment-art-direction: semi-realistic backgrounds harmonious with existing chibi.
4. environment-design -> Art / environment-design: metric layout, camera and lighting variants.
5. prop-design -> Art / prop-design: function, scale, material, reusable versioned props.
6. image-generation -> Art / existing sprite-art for studio queue, imagegen for exposed native tools. Select engine explicitly. Never treat a CLI feature flag or a configured URL as proof that generation works. Probe first; require a real saved raster image and provenance.
7. visual-continuity -> Quality / visual-continuity: compare actual images against fixed layout and snapshots.
8. visual-qa -> Quality / visual-qa: structured issues and weighted gate; final human approval.

Use scripts/environment_pipeline.py to inspect, submit, run one phase, render, collect completed jobs, review, or apply a snapshot to a scene. Contracts live in schemas/environment/. Resolve all paths from the repository root. Scripts accept an isolated --data-dir for fixtures; never approve fixture output as production evidence.

Do not invent research, image generation, inspection or approval. If sources, vision, credentials, image tool or engine access are missing, return an explicit blocked/unverified artifact and report the limitation. Existing approved environments are reused across episodes. Changing a phase preserves history and makes dependent artifacts stale. Repair only the responsible phase and affected assets; do not regenerate a whole environment automatically.

Preserve existing character identities, voice bindings, sprite-art review, library versioning and episode approvals. Backgrounds use physically plausible Vietnamese architecture and period/region-specific objects; fixed chibi characters remain unchanged. Scene layers reserve z=50 for actors and explicitly declare foreground occlusion.

## Validation

Run project Python through scripts/run_python.mjs or .venv. Relevant checks: npm test; npm run contracts; npm run typecheck; npm run build; ruff check backend scripts tests. `python scripts/verify_environments.py` exercises three isolated draft fixtures and reports its limits. `python scripts/audit_project_skills.py` verifies discovery, vendor hashes, portability and no external symlinks. Do not run quota-consuming live generation without the user's task authorizing it. No global skill installation, API-key copying, automatic commit or push.
