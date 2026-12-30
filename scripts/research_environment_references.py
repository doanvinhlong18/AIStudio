"""Collect real Commons candidates and rights metadata; never auto-verify regional/period claims."""

import argparse
import html
import json
import re
import time
from pathlib import Path

import httpx
from PIL import Image, ImageDraw

from studio.settings import ROOT


def plain(value):
    return html.unescape(re.sub(r"<[^>]+>", "", value or "")).strip()


def retrieve(client, url, **kwargs):
    error = None
    for _ in range(3):
        try:
            response = client.get(url, **kwargs)
            if response.status_code in {401, 403}:
                raise RuntimeError(
                    f"Nguồn từ chối truy cập HTTP {response.status_code}; cần xem nguồn bằng phương thức được phép"
                )
            response.raise_for_status()
            return response
        except httpx.HTTPError as exc:
            error = exc
    raise RuntimeError(f"Không tải được nguồn tham chiếu: {type(error).__name__}")


def collect(query, id, out, download=False, limit=4):
    out = (ROOT / out).resolve()
    if not out.is_relative_to(ROOT.resolve()):
        raise ValueError("Reference artifacts must stay inside the repository")
    out.mkdir(parents=True, exist_ok=True)
    sources, images = [], []
    with httpx.Client(
        timeout=30,
        follow_redirects=True,
        headers={
            "User-Agent": "AIStudio-environment-research/0.1 (https://github.com/doanvinhlong18/AIStudio)"
        },
    ) as client:
        for attempt in range(3):
            search = {
                "generator": "search",
                "gsrsearch": query + " filetype:bitmap",
                "gsrnamespace": 6,
                "gsrlimit": limit,
            }
            if query.lower().startswith("category:"):
                search = {
                    "generator": "categorymembers",
                    "gcmtitle": "Category:" + query.split(":", 1)[1],
                    "gcmnamespace": 6,
                    "gcmtype": "file",
                    "gcmlimit": min(20, limit * 3),
                }
            response = retrieve(
                client,
                "https://commons.wikimedia.org/w/api.php",
                params={
                    "action": "query",
                    "format": "json",
                    **search,
                    "prop": "imageinfo",
                    "iiprop": "url|extmetadata|timestamp",
                    "iiurlwidth": 480,
                },
            )
            body = response.json()
            if body.get("error", {}).get("code") not in {
                "cirrussearch-too-busy-error",
                "maxlag",
                "ratelimited",
            }:
                break
            if attempt < 2:
                time.sleep(2 * (attempt + 1))
        if body.get("error"):
            raise ValueError("Commons API: " + str(body["error"].get("code", "unknown error")))
        for index, page in enumerate(body.get("query", {}).get("pages", {}).values()):
            info = page.get("imageinfo", [{}])[0]
            metadata = info.get("extmetadata", {})

            def field(name):
                return plain(metadata.get(name, {}).get("value", ""))

            license_name = field("LicenseShortName")
            lower = license_name.lower()
            rights = (
                "CC-BY-SA"
                if "cc by-sa" in lower
                else "CC-BY"
                if "cc by" in lower
                else "CC0"
                if "cc0" in lower
                else "public-domain"
                if "public domain" in lower
                else "unknown"
            )
            source = {
                "id": f"{id}-{index + 1}",
                "url": info.get(
                    "descriptionurl", "https://commons.wikimedia.org/wiki/" + page["title"].replace(" ", "_")
                ),
                "title": page["title"],
                "author": field("Artist") or "Author needs manual verification",
                "accessed_at": time.strftime("%Y-%m-%d", time.gmtime()),
                "rights": rights,
                "rights_url": field("LicenseUrl") or None,
                "verified": False,
                "evidence": f"Commons imageinfo metadata; license={license_name}; photo date={field('DateTimeOriginal')}. Region, period and relevance still require visual/source review.",
                "image_url": info.get("thumburl") or info.get("url"),
                "local_path": None,
            }
            if download and rights != "unknown" and source["rights_url"] and source["image_url"]:
                raw = retrieve(client, source["image_url"]).content
                if len(raw) > 8_000_000:
                    raise ValueError("Reference thumbnail exceeds 8 MB")
                import io

                with Image.open(io.BytesIO(raw)) as image:
                    image = image.convert("RGB")
                    image.thumbnail((480, 360))
                    image_path = out / f"{source['id']}.jpg"
                    image.save(image_path, quality=90)
                    source["local_path"] = image_path.relative_to(ROOT).as_posix()
                    images.append((image.copy(), source["id"]))
            sources.append(source)
    if not sources:
        raise ValueError("Không tìm thấy ảnh ứng viên; không tạo Reference Board giả")
    manifest = {
        "sources": sources,
        "claims": [
            {
                "detail": "Ảnh ứng viên cho nghiên cứu; chưa xác minh các chi tiết thiết kế.",
                "source_ids": [v["id"] for v in sources],
                "confidence": "uncertain",
                "scope": query,
            }
        ],
        "unknowns": [
            "Cần xem từng ảnh, trang nguồn, niên đại và địa phương trước khi xác minh hoặc đưa vào sản xuất."
        ],
        "reference_board": [v["id"] for v in sources],
    }
    (out / f"{id}-research.json").write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    if images:
        board = Image.new("RGB", (1000, ((len(images) + 1) // 2) * 420), "#eee8df")
        draw = ImageDraw.Draw(board)
        for index, (image, label) in enumerate(images):
            x, y = (index % 2) * 500 + 10, (index // 2) * 420 + 12
            board.paste(image, (x, y))
            draw.text((x, y + 365), label + " - UNVERIFIED CANDIDATE", fill="#333333")
        board.save(out / f"{id}-board.jpg", quality=90)
    return {
        "sources": len(sources),
        "downloaded_cleared_thumbnails": len(images),
        "manifest": (out / f"{id}-research.json").relative_to(ROOT).as_posix(),
        "semantic_verification": False,
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--query", required=True)
    parser.add_argument("--id", required=True)
    parser.add_argument("--out", default="assets/references/environment-candidates")
    parser.add_argument("--download", action="store_true")
    parser.add_argument("--limit", type=int, default=4, choices=range(1, 9))
    args = parser.parse_args()
    if not re.fullmatch(r"[a-z0-9-]{1,60}", args.id):
        parser.error("id must be a portable lowercase slug")
    print(
        json.dumps(
            collect(args.query, args.id, Path(args.out), args.download, args.limit),
            ensure_ascii=False,
            indent=2,
        )
    )
