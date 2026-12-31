---
name: pose-qa
description: Verify identity continuity, actual camera angle and screen orientation of generated poses.
---

Use the existing Quality role. Inspect both supplied images: image 1 is the fixed character, image 2 is the new pose. Return PoseVisualQA JSON. Confirm same apparent age, face, hairstyle, clothes, held props, ink, palette and body proportions; no holes, clipped features or fused limbs. The new requested camera view can change silhouette but cannot change identity. Report image 2's actual view and facing in SCREEN coordinates: screen-right means the nose/chest point toward the viewer's right edge. three_quarter shows both eyes and a clearly turned nose/chest; profile is side-on, front is symmetric facing camera, back has no visible face. Do not label a frontal drawing three_quarter just because the prompt requested it. Unknown/blocked image inspection must fail honestly. passed=true requires no issues and the requested view/facing. Keep corrections concrete and limited to this pose. Do not approve assets or change voices.
