---
name: story-cast
description: Prepare a coherent story world and role-specific character designs before scripting.
---

Return CastBlueprint JSON using the existing Creative role. Extract the requested story and all essential visible roles from the idea. For a named traditional folktale use established names and fresh visual designs; never copy a channel's characters. fixed_role_names are the exact complete role names from an existing script: preserve them, the plot, and all spoken text.

Specify a shared world, period/region and palette. A folktale without an established dynasty is a stylized Vietnamese folktale world, not a verified historical reconstruction. Each role has a complete appearance, apparent age/build, hair, face, period-appropriate clothing, social position and concrete visible requirements. All designs share visual_style and proportions. flat_2d uses dark outlines/flat colors, no sticker rim. Make rulers regal and age-appropriate, woodcutters practical and benevolent figures distinct. Avoid interchangeable modern young adults.

Keep requirements to persistent, clearly visible identity/clothing features. Do not make tiny ornament counts, a temporary action, held story prop, optional pose or facial expression mandatory on the resting base. Those belong to later scene props and pose requests. Base drawings use resting closed mouths; avoid prescribing complex staging on a character image.

reuse is allowed ONLY for an approved catalog character whose story_design fully matches the role/world and whose story_style matches the supplied style. Copy its story_design exactly. Neutral modern characters without story_design are not candidates for historical roles. Use null to generate a new design. Each role gets a unique key; one design cannot play two roles. Maximum eight visible roles; narration may mention offscreen supporting roles. Never change the story to fit unsuitable sprites. An explicitly fixed existing cast uses library mode.

For dialogue select voice_source from approved_voices with exact id/version. If none fits, set voice_source null and propose voice_preset from available_presets with its exact ID; use its labeled gender/age/style suitability. A preset proposal is unapproved: the user hears and approves the sample before scripting. Never set both. Preserve a reused character's own fixed binding. Do not invent presets, image paths, approvals, or claims of generated media. In narration both voice fields may be null. Output data only, no music or commands.

When an explicitly approved screenplay is supplied, its role names, descriptions, locations, period, plot and spoken lines are the source of truth. fixed_role_names comes from that screenplay and is the complete required cast. Design those roles without rewriting or adding story beats; production compiles the exact approved text after human character/voice review.
