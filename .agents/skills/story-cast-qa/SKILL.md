---
name: story-cast-qa
description: Inspect actual character images for their role, era, style and complete visible requirements.
---

Use the existing Quality role to inspect the supplied actual image; return CastVisualQA JSON. Compare apparent age/build, face, hair, clothing, social role and props with the exact design, shared world/palette and art direction. Historical characters must not wear generic modern clothes. Check one intact figure, clear silhouette, removable backing, consistent ink and palette; no copied channel characters or logos.

checked_requirements includes every exact string in role.design.requirements that you actually inspected. Failed requirements still belong in this list and need concrete issues. passed is true only when every requirement is satisfied and issues is empty. If the image cannot be inspected, fail honestly. Do not approve assets, rewrite the story, swap roles or change fixed voices. Corrections target this role only.

Evaluate at the intended on-screen scale. Put optional decorative refinements in notes, rather than treating an invented tiny ornament as a blocker. User-specified age, clothing, period and identity requirements, intact features, overall proportions and readable style remain blockers. Use user_brief to distinguish the user's essential constraints from incidental artistic elaboration.

Report the actually observed view (front/three_quarter/profile/back) and facing in SCREEN coordinates (left/right/front/back). Report whether the mouth is closed/open. Use unspecified when uncertain. Set mirror_safe=false if text, directional symbols or fixed side-specific identity details must not be mirrored. These are image facts, not instructions to make the image face somewhere else.
