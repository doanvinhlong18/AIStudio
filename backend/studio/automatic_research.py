"""Fetch real, licensed references and ask Creative to check their scoped relevance."""

import asyncio
import importlib.util
import hashlib
import json
import re
from urllib.parse import urlparse

import httpx

from .environment_models import ResearchManifest
from .settings import ROOT


class ResearchBlocked(ValueError):
    pass


async def research(cfg, db, runtime, brief, queries):
    if not db.capability("vision"):
        raise ResearchBlocked("Chưa xác minh khả năng đọc ảnh của Codex để kiểm tra nguồn tham chiếu.")
    spec = importlib.util.spec_from_file_location(
        "studio_reference_collection", ROOT / "scripts/research_environment_references.py"
    )
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    collect, plain = module.collect, module.plain

    folder = cfg.data_dir / "environments" / brief.id / "references"
    candidates = []
    errors = []
    phrases = [" ".join(q.split()[:2]) for q in queries if len(q.split()) >= 2]
    search_queries = list(
        dict.fromkeys([*(f"Category:{q}" for q in phrases), *(f'"{q}"' for q in phrases), *queries])
    )
    for index, query in enumerate(search_queries):
        label = "reference-" + hashlib.sha256(query.encode()).hexdigest()[:12]
        manifest = folder / f"{label}-research.json"
        try:
            if not manifest.is_file() or not any(
                s.get("local_path") for s in json.loads(manifest.read_text(encoding="utf-8"))["sources"]
            ):
                await asyncio.to_thread(collect, query, label, folder, True, 4)
            values = json.loads(manifest.read_text(encoding="utf-8"))["sources"]
            for source in values:
                if (
                    not source.get("local_path")
                    or source["rights"] == "unknown"
                    or not source.get("rights_url")
                ):
                    continue
                path = (ROOT / source["local_path"]).resolve()
                if not path.is_relative_to(folder.resolve()) or not path.is_file():
                    continue
                # Candidate IDs must stay unique when multiple search manifests are combined.
                source["id"] = f"search-{index + 1}-{source['id']}"
                candidates.append(source)
        except (ValueError, RuntimeError, httpx.HTTPError) as exc:
            errors.append(type(exc).__name__)
        if len(candidates) >= 12:
            break
    if not candidates:
        raise ResearchBlocked(
            "Chưa tải được ảnh tham chiếu có nguồn và giấy phép rõ ràng; cần kết nối nguồn hoặc ảnh tham chiếu do bạn cung cấp."
        )
    candidates = list({v["url"]: v for v in candidates}.values())
    terms = set(re.findall(r"[a-z]+", " ".join(queries).lower())) - {
        "traditional",
        "ancient",
        "house",
        "houses",
        "village",
        "architecture",
        "rural",
        "bamboo",
        "courtyard",
    }
    candidates.sort(key=lambda s: sum(word in s["title"].lower() for word in terms), reverse=True)
    async with httpx.AsyncClient(
        timeout=30,
        trust_env=False,
        follow_redirects=False,
        headers={"User-Agent": "AIStudio reference verification/1.0"},
    ) as client:
        checked = []
        for source in candidates[:4]:
            if urlparse(source["url"]).hostname != "commons.wikimedia.org":
                continue
            try:
                page = folder / f"{source['id']}-page.txt"
                if page.is_file():
                    text = page.read_text(encoding="utf-8")
                else:
                    response = await client.get(source["url"])
                    response.raise_for_status()
                    text = plain(response.text[:700000])
                    page.write_text(text, encoding="utf-8")
                if len(text) < 100:
                    continue
                checked.append({"record": source, "source_page_excerpt": text[:18000]})
            except httpx.HTTPError:
                continue
    if not checked:
        raise ResearchBlocked(
            "Không mở được trang nguồn tham chiếu để kiểm chứng; studio chưa dùng quota tạo hình."
        )
    result = await runtime.run(
        "creative",
        {"brief": brief.model_dump(), "candidates": checked},
        ResearchManifest,
        images=[ROOT / v["record"]["local_path"] for v in checked],
        skill_name="automatic-research",
    )
    actual = {v["record"]["id"]: v["record"] for v in checked}
    for source in result.sources:
        if source.id not in actual:
            raise ResearchBlocked("Kết quả nghiên cứu có nguồn chưa được tải và kiểm tra thực tế.")
        record = actual[source.id]
        for field in (
            "url",
            "title",
            "author",
            "accessed_at",
            "rights",
            "rights_url",
            "image_url",
            "local_path",
        ):
            value = getattr(source, field)
            if (str(value) if value is not None else None) != record.get(field):
                raise ResearchBlocked("Metadata nguồn tham chiếu không khớp file đã tải.")
    if any(not s.verified for s in result.sources) or any(c.confidence != "verified" for c in result.claims):
        raise ResearchBlocked(
            "Nguồn đã tải nhưng chưa đủ căn cứ cho vùng/thời kỳ: " + "; ".join(result.unknowns[:3])
        )
    return result
