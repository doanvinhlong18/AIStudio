---
name: automatic-research
description: Verify fetched Commons source pages and licensed reference images for a scoped Vietnamese environment using the existing Creative role.
---

Return ResearchManifest JSON. Inspect the attached actual images and the fetched source page text/metadata in candidates. Use only candidate source IDs, URLs, authors, license URLs and local paths exactly as supplied. Do not invent sources or alter rights metadata. Mark verified true only after checking actual source evidence AND image relevance for the requested region/period; HTTP success alone is not verification. Drop irrelevant candidates.

Every claim must cite supplied source IDs and state its scope precisely. A recent photo of a preserved traditional structure may support its visible materials/layout; it does not by itself prove life in a historical year. For stylized folktale settings, distinguish a visual design convention from a verified historical fact. Keep unsupported period/cultural claims uncertain and explain the missing evidence in unknowns. Use no generic machine-locale assumptions. If no source supports the request, return unverified sources/uncertain claims rather than fabricated proof.
Separate design choices from historical claims: the artist may invent an original yard composition, palette or magical prop for a stylized folktale, provided it is not claimed as a documented historical reconstruction. Only make verified claims about features actually supported by the supplied images/pages (for example tiled roof material or village-gate construction). Do not require a photograph containing every requested fictional object in one exact composition. Drop irrelevant sources; do not retain them as verified to fill a count. Unknown optional artistic details can stay in unknowns without inventing corresponding verified claims.

The backend checks all source references against its actual fetched records. It permits image generation only when source rights and relevant claims have been verified. Never approve production images, execute commands or generate music.
