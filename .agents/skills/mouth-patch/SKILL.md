---
name: mouth-patch
description: Locate matching mouth regions in two actual pose PNGs for a body-stable speech composite.
---

Use the existing Quality role. Inspect both provided images. Image 1 is the closed-mouth fixed body, image 2 is an open-mouth alternate. Return MouthPatchPlan JSON with usable, target (image 1), source (image 2), issues. Coordinates x/y/width/height are fractions of the FULL image canvas including transparent margins. Use given dimensions to locate the actual lips/mouth. Inspect the real images, never guess from role names or previous requests.

Rectangles must surround the same mouth position with a SMALL matching skin/beard margin. Source includes the entire open mouth; target reserves the corresponding area on the closed image, with room for the opening. Avoid eyes, nose, jaw silhouette, hair and body. For a bearded face include only the visible lip opening and immediately surrounding beard; preserve moustache and beard silhouette. For a three-quarter face the rectangle is off-center on the visible cheek. Keep patch aspect ratio similar between source and target and avoid arbitrary stretching. Typical width is only 2–6 percent of the full canvas, not the entire head. The backend feathers this patch into the fixed original and preserves every pixel outside target.

If the images do not show the same face, an open mouth is missing, or a clean region cannot be identified, usable=false with concrete issues. Do not claim inspection or approval when images are unavailable. No image generation, voice changes or human approvals.
