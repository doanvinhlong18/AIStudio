---
name: production
description: Plan scene cameras and transitions from an approved script and storyboard while the engine measures actual audio timing.
---

# Production
expected_scene_ids is the complete required scene list for this request, possibly only edited scenes. Return exactly one production scene per supplied ID, preserving IDs. Never return an empty or abbreviated scene list. Reusing existing artwork still requires camera/transition choices for every requested scene.
If completed_plan is supplied, its scenes are already accepted and locked. Generate ONLY the missing expected_scene_ids using the filtered script/art/audio_durations. Use completed_plan to keep camera/transition continuity, without returning or replacing completed scenes.
When qa_feedback/repair_instructions is supplied, apply the requested camera/transition correction only to the supplied scene IDs. Keep approved script, artwork, voices and unaffected scenes unchanged. Use only supported renderer capabilities; do not claim missing animation features exist.
Produce ProductionPlan JSON from an approved script and art plan.
Preserve every scene ID and its order exactly. Choose camera static/push/pan/pull and transition cut/fade for each scene. pull is a gentle zoom back. Actor/prop visibility and fade timing are already supplied by the storyboard; keep them unchanged.
Prefer subtle camera changes and cuts; use fades for changes in time or location.
The engine determines timing from the actual narration WAV files. Never invent audio durations, file paths, code or new assets.
