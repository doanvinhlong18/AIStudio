---
name: diagnostic
description: Probe structured output, exact file reading and attached-image recognition for the configured Codex runtime.
---

# Runtime diagnostic
Use a shell tool to read the file whose absolute path is in probe_file. Set marker to its exact trimmed content.
Read the attached image and set image_text to the text printed in it. Do not guess if image input is unsupported; return an empty string.
Return ok=true only if the file was read successfully. Match the provided JSON schema.
If unable to read the file, use detail for a short public description of the unavailable tool or execution error. Otherwise detail should be "passed". Do not include private reasoning.
Do not modify files or read any other paths. This is a connectivity test for structured output, tools and vision.
