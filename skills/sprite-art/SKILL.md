---
name: sprite-art
description: Create or import versioned background, prop and character sprite candidates through AIStudio's explicitly configured image engine and local sprite-gen processing.
---

# AIStudio artwork workflow

Use the studio's `/api/artwork/jobs` or `/api/artwork/import` endpoints. The default image engine remains 9Router, using its backend credential. The environment pipeline also supports an explicitly selected `codex-native` adapter with ChatGPT login and actual image_gen evidence. Probe capabilities through `/api/environments/engines`; an enabled feature or configured URL does not prove successful generation. Never send a 9Router key to api.openai.com, alter global Codex configuration, silently switch engines, or start video generation.

For environment phase 06, read `docs/environment-design/CONTRACTS.md`. Use `/api/environments/{id}/render` to snapshot the approved research/layout/art direction and `/collect` only after the artwork job returns a real asset. Correct only the named prop/layer; preserve non-target objects, camera and lighting invariants. Existing image manifests and approved snapshots are reused across episodes. Native agent image creation uses the project-local `.agents/skills/imagegen/SKILL.md`, retaining its upstream license and explicit API-mode boundary. Final assets belong inside the project.

The upstream sprite-gen CLI is pinned by `tools/spritegen-manifest.json`, installed in `.runtime/spritegen-venv` by `scripts/setup_spritegen.py`. Read upstream documentation at that revision when extending its tools. This integration currently invokes its local `cutout` command, with no model call or credential passed to sprite-gen.

Create an approved reference still for each character first. For subsequent poses, pass its exact version as `reference`. Generate one full-body pose per image with generous edge margin, flat magenta/green absent from the character, no cast shadow, no text. Tag the exact character version, expression and pose in `sprite`. The pose is a still; the renderer adds subtle breathing only. Do not describe it as a walk cycle or lip sync.

For a new character, prefer `POST /api/artwork/character-designs` with a natural-language `description` and `count` from 1 to 4. These concept drafts use `character_draft=true`, leave the active library unchanged, and return independent full-body candidates. After explicit selection, the server imports the exact chosen pixels into one `kind=sprite` request with `new_character: {id,name}` and only then creates the pending character/base sprite. The old direct `kind=sprite` + `new_character` endpoint remains available for an already prepared/imported image. An optional `reference` is a style reference in this mode; preserve the visual technique while designing a distinct face, hair and outfit. Publication creates the pending character and its base sprite in one transaction. Keep a user-supplied role or occupation as a visual constraint; do not invent a role, biography or identity when the brief leaves it open. Generation for an existing character continues to use `sprite` and preserves identity.

User uploads use `POST /api/artwork/uploads` with base64 PNG/JPEG/WebP. The response contains a checksum ID and a local preview URL; uploads do not publish assets or call a model. Pass `reference_upload` in artwork/character-design requests for generation (mutually exclusive with library `reference`). For new characters, `reference_mode=identity` retains the visible uploaded appearance; `style` borrows technique only. Character design `source_mode=import` requires one upload and `count=1`; background `/api/artwork/import-upload` accepts `upload_id` and imports exact normalized pixels without model calls. Preserve the job reference snapshot and checksum, and never accept remote URLs or arbitrary filesystem paths as uploads.

For backgrounds, preserve one perspective, a clear acting area, consistent lighting and separate foreground props. Never use a repeating tile to disguise broken room perspective. Choose scale and foot position by visual review.

Imported and generated assets remain unapproved. Review the original, transparent result and alpha edges, then explicitly approve the asset in the dashboard. Never silently replace an episode's existing asset references. Scene edits invalidate dependent video approval. Reuse content-addressed PNGs and their exact part versions.

On an interrupted generation with no local image, ask the user to retry through the dashboard: a request may already have used account quota. Do not automatically replay it or switch to another provider. Local cutout can resume from a successfully saved raw image.
