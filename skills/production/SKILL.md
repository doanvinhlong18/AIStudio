---
name: production
description: Plan scene cameras and transitions from an approved script and storyboard while the engine measures actual audio timing.
---

# Production
Keep location continuity from the approved script/art: a cut to another speaker in the same location_id reuses the exact same background/snapshot/layers. Gentle camera cropping and push/pull are allowed; do not imply travel or a time jump to justify an unrelated setting. A location change must be established by the approved script.
Follow video_format and duration_range saved on the episode. Landscape output is 1920×1080. In limited_2d mode reviewed mouth drawings switch only during measured speech; nod/sway are mild whole-pose motion. Choose cuts, push/pull and pan that suit horizontal storytelling; never promise articulated walk cycles or phoneme lip sync.
expected_scene_ids is the complete required scene list for this request, possibly only edited scenes. Return exactly one production scene per supplied ID, preserving IDs. Never return an empty or abbreviated scene list. Reusing existing artwork still requires camera/transition choices for every requested scene.
If completed_plan is supplied, its scenes are already accepted and locked. Generate ONLY the missing expected_scene_ids using the filtered script/art/audio_durations. Use completed_plan to keep camera/transition continuity, without returning or replacing completed scenes.
When qa_feedback/repair_instructions is supplied, apply the requested camera/transition correction only to the supplied scene IDs. Keep approved script, artwork, voices and unaffected scenes unchanged. Use only supported renderer capabilities; do not claim missing animation features exist.
Each scene is rendered as a separate clip. In review_scenes mode the user reviews each clip before assembly; do not claim the film is assembled before that action. Keep scene IDs/order stable so an edited scene can be rebuilt while other approved clips remain intact.
Produce ProductionPlan JSON from an approved script and art plan.
Preserve every scene ID and its order exactly. Choose camera static/push/pan/pull and transition cut/fade for each scene. pull is a gentle zoom back. Actor/prop visibility and fade timing are already supplied by the storyboard; keep them unchanged.
Prefer subtle camera changes and cuts; use fades for changes in time or location.
The engine determines timing from the actual narration WAV files. Never invent audio durations, file paths, code or new assets.

For mixed mode, narration and dialogue share an ordered audio track. Keep exact audio ordering, speaker IDs and real durations. Narrator speech has speaker_id=null and no on-screen mouth; actor mouths follow only their own IDs. Place a character entrance during/after its narrative introduction and before its first line. Keep scene beats connected and never use an unexplained cut to hide a missing arrival.
