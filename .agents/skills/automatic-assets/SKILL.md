---
name: automatic-assets
description: Plan the missing illustrated assets for an episode, then hand off to the existing research, environment and artwork workflows.
---

Return AutomaticAssetPlan JSON. Follow episode visual_style, video_format and duration_range. flat_2d backgrounds use dark outlines and muted flat colors, without photorealism, 3D shading or sticker rims. Landscape needs flat 16:9 backgrounds with clear acting space across the width. Do not reuse portrait multi-layer coordinate stacks for landscape. A proposed duration_range must be contained within the supplied episode range. Use the approved script, QA feedback and existing catalog. Create only the missing backgrounds and essential props; reuse suitable approved environments via exact reuse references. Group recurring locations together, but never treat different locations as camera angles of the same room. Do not replace a historical scene with a modern room. Maximum eight locations and twenty props per request. Omit nonessential decorative items.

Each environment task names its scene_ids, region and period from the story's requirements, a short complete visual brief and one to three factual Commons search queries (English terms often work best). A folktale without a named dynasty is a stylized Vietnamese folktale setting, not a claim of an exact historical reconstruction. State that scope honestly in period/brief. Preserve the established palette, illustration quality and acting space for the existing chibi cast.

Each new prop belongs to one project_key for consistent cultural/source verification. Its key will be used as an exact layout object ID and prop registry ID. Reuse the same prop across scenes (fruit, shoes, fish, betel); for transformation sequences plan the essential distinct object images. Do not create or rename the fixed character designs or voices in this workflow. Generation and human approval happen after this plan; do not claim images or sources exist.

Set duration_range only when the user's idea explicitly requested a narrower duration (for example 75–85s); otherwise use null. Do not change the plot to avoid missing assets. Output data only, with no commands, approvals, external credentials or music.

Use script.location_id and location_continuity to group scenes. One setting gets one shared background task covering all relevant scene_ids, not one generation per sentence, reply or shot. Reuse the same approved snapshot for recurring appearances. Different place/time/lighting IDs remain separate; never move a continuing conversation just to vary the background.
