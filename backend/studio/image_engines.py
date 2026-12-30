"""Explicit image providers. Discovery never spends image quota or changes credentials."""

import asyncio
import base64
import json
import os
import subprocess

import httpx

from .process import run_process
from .runtime import codex_command

MAX_RESPONSE = 27_000_000


class RouterImageEngine:
    name = "9router"

    def __init__(self, cfg, client_factory=httpx.AsyncClient):
        self.cfg, self.client_factory = cfg, client_factory

    async def probe(self):
        cfg = self.cfg
        if not cfg.router_key or not cfg.image_model:
            return {"engine": self.name, "available": False, "reason": "Thiếu STUDIO_ROUTER_KEY hoặc STUDIO_IMAGE_MODEL"}
        try:
            async with self.client_factory(timeout=20, trust_env=False) as client:
                headers = {"Authorization": f"Bearer {cfg.router_key}"}
                models = await client.get(cfg.router_url.rstrip("/") + "/models/image", headers=headers)
                models.raise_for_status()
                catalog = models.json()
                if not isinstance(catalog, dict) or not isinstance(catalog.get("data"), list):
                    raise ValueError("Invalid image model catalog")
                ids = [m["id"] for m in catalog["data"] if isinstance(m, dict) and isinstance(m.get("id"), str)]
                if cfg.image_model not in ids:
                    return {"engine": self.name, "available": False, "reason": "Model không có trong /models/image"}
                info = await client.get(cfg.router_url.rstrip("/") + "/models/info", params={"id": cfg.image_model}, headers=headers)
                info.raise_for_status()
                body = info.json()
                if not isinstance(body, dict):
                    raise ValueError("Invalid model metadata")
                metadata = body.get("data", body)
                if not isinstance(metadata, dict):
                    raise ValueError("Invalid model metadata")
                capabilities = metadata.get("capabilities", {})
                if isinstance(capabilities, list):
                    capabilities = {name: True for name in capabilities if isinstance(name, str)}
                elif not isinstance(capabilities, dict):
                    capabilities = {}
                return {"engine": self.name, "available": True, "model": cfg.image_model,
                        "reference_supported": bool(capabilities.get("edit") or capabilities.get("image")),
                        "verified_by": ["GET /models/image", "GET /models/info"],
                        "generation_verified": False}
        except (httpx.HTTPError, ValueError, KeyError, TypeError):
            return {"engine": self.name, "available": False, "reason": "Không xác minh được image API/model của 9Router"}

    async def generate(self, prompt, model, kind, reference, folder):
        cfg = self.cfg
        fields = {"model": model, "prompt": prompt, "n": 1,
                  "size": "2048x1152" if kind == "background-landscape" else "1152x2048" if kind == "background" else "1024x1024",
                  "quality": "high", "response_format": "b64_json", "output_format": "png"}
        if reference:
            fields["image"] = "data:image/png;base64," + base64.b64encode(reference.read_bytes()).decode("ascii")
            fields["size"] = "auto"
        async with self.client_factory(timeout=httpx.Timeout(600, connect=20), trust_env=False) as client:
            async with client.stream("POST", cfg.router_url.rstrip("/") + "/images/generations?response_format=binary",
                                     headers={"Authorization": f"Bearer {cfg.router_key}"}, json=fields) as response:
                if response.status_code != 200:
                    raise ValueError(f"9Router tạo ảnh trả HTTP {response.status_code}. Kiểm tra model, kết nối và hạn mức.")
                chunks, size = [], 0
                async for chunk in response.aiter_bytes():
                    size += len(chunk)
                    if size > MAX_RESPONSE:
                        raise ValueError("Phản hồi ảnh quá lớn")
                    chunks.append(chunk)
                raw = b"".join(chunks)
                if "json" in response.headers.get("content-type", ""):
                    encoded = json.loads(raw).get("data", [{}])[0].get("b64_json")
                    if not encoded:
                        raise ValueError("Gateway phải trả nhị phân/base64; studio không tự tải URL bên ngoài")
                    raw = base64.b64decode(encoded, validate=True)
                return raw


class CodexNativeImageEngine:
    name = "codex-native"

    def __init__(self, cfg):
        self.cfg = cfg

    async def probe(self):
        def check(args):
            result = subprocess.run(codex_command(self.cfg) + args, capture_output=True, text=True, timeout=20,
                                    creationflags=subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0)
            return result.returncode, (result.stdout + result.stderr).lower()
        try:
            code, status = await asyncio.to_thread(check, ["login", "status"])
            if code or "chatgpt" not in status:
                return {"engine": self.name, "available": False, "reason": "Codex chưa đăng nhập ChatGPT; cần codex login"}
            code, features = await asyncio.to_thread(check, ["features", "list"])
            enabled = any(line.startswith("image_generation ") and line.rstrip().endswith("true") for line in features.splitlines())
            return {"engine": self.name, "available": code == 0 and enabled,
                    "reason": "Cần image_generation=true" if code or not enabled else "Cần xác minh tool bằng lần sinh ảnh thực tế",
                    "reference_supported": True, "generation_verified": False}
        except (OSError, subprocess.SubprocessError):
            return {"engine": self.name, "available": False, "reason": "Không chạy được Codex CLI cục bộ"}

    async def generate(self, prompt, model, kind, reference, folder):
        capability = await self.probe()
        if not capability["available"]:
            raise ValueError(capability["reason"])
        folder.mkdir(parents=True, exist_ok=True)
        output = folder / "native-generated.png"
        if output.exists():
            raise ValueError("Đã có ảnh native chưa công bố; kiểm tra và nhập lại thay vì tự phát lại yêu cầu")
        args = codex_command(self.cfg) + ["exec", "--ignore-user-config", "--json", "--sandbox", "workspace-write",
                                          "--skip-git-repo-check", "-C", str(folder)]
        if reference:
            args += ["-i", str(reference.resolve())]
        args += ["-"]
        events = []

        def observe(line):
            try:
                event = json.loads(line)
                item = event.get("item", {})
                if item.get("type") in {"image_generation", "image_generation_call", "image_gen"} or event.get("type") in {"image_generation", "image_generation_call"}:
                    events.append(event.get("type"))
            except (ValueError, AttributeError):
                pass

        instruction = ("Use your built-in image_gen tool to generate exactly one image for this brief. "
                       "Do not create SVG/code substitutes or call another provider. "
                       "The attached image, if any, is a fixed visual reference. "
                       "Copy the actual generated image to native-generated.png inside this workspace. "
                       "Do not change other project files.\n" + prompt)
        await run_process(args, cwd=folder, stdin=instruction, timeout=600, on_line=observe)
        if not events or not output.is_file():
            raise ValueError("Codex chưa cung cấp ảnh và bằng chứng gọi image_gen; không coi là sinh ảnh thành công")
        if output.stat().st_size > MAX_RESPONSE:
            raise ValueError("Phản hồi ảnh quá lớn")
        return output.read_bytes()


def image_engine(cfg, name=None, client_factory=httpx.AsyncClient):
    selected = name or cfg.image_engine
    if selected == "9router":
        return RouterImageEngine(cfg, client_factory)
    if selected == "codex-native":
        return CodexNativeImageEngine(cfg)
    raise ValueError("Image engine chưa được đăng ký")
