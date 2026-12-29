---
name: sprite-art
description: Create versioned background, prop and character sprite candidates for AIStudio using 9Router and sprite-gen.
---

# AIStudio artwork workflow

Use the studio's `/api/artwork/jobs` or `/api/artwork/import` endpoints. Generation runs only through the configured 9Router image provider, using the backend credential. Never send its key to api.openai.com, change global Codex configuration, switch providers, or start cloud/video generation.

The upstream sprite-gen CLI is pinned by `tools/spritegen-manifest.json`, installed in `.runtime/spritegen-venv` by `scripts/setup_spritegen.py`. Read upstream documentation at that revision when extending its tools. This integration currently invokes its local `cutout` command, with no model call or credential passed to sprite-gen.

Create an approved reference still for each character first. For subsequent poses, pass its exact version as `reference`. Generate one full-body pose per image with generous edge margin, flat magenta/green absent from the character, no cast shadow, no text. Tag the exact character version, expression and pose in `sprite`. The pose is a still; the renderer adds subtle breathing only. Do not describe it as a walk cycle or lip sync.

For backgrounds, preserve one perspective, a clear acting area, consistent lighting and separate foreground props. Never use a repeating tile to disguise broken room perspective. Choose scale and foot position by visual review.

Imported and generated assets remain unapproved. Review the original, transparent result and alpha edges, then explicitly approve the asset in the dashboard. Never silently replace an episode's existing asset references. Scene edits invalidate dependent video approval. Reuse content-addressed PNGs and their exact part versions.

On an interrupted generation with no local image, ask the user to retry through the dashboard: a request may already have used account quota. Do not automatically replay it or switch to another provider. Local cutout can resume from a successfully saved raw image.
