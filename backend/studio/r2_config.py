"""Shared project-local R2 configuration. Secrets never appear in summaries."""

import os
import re
from dataclasses import dataclass, field
from pathlib import Path

from dotenv import dotenv_values

CONFIG = Path(__file__).resolve().parents[2] / ".env.r2"


@dataclass
class R2Config:
    account_id: str
    bucket: str
    endpoint: str
    region: str = "auto"
    public_url: str = ""
    access_key_id: str = field(default="", repr=False)
    secret_access_key: str = field(default="", repr=False)
    key_prefix: str = "ai-studio"

    def validate(self, credentials=False):
        if not re.fullmatch(r"[a-f0-9]{32}", self.account_id):
            raise ValueError("R2_ACCOUNT_ID phải là account ID Cloudflare gồm 32 ký tự hex")
        if not re.fullmatch(r"[a-z0-9][a-z0-9-]{1,61}[a-z0-9]", self.bucket):
            raise ValueError("Tên bucket R2 không hợp lệ")
        if self.endpoint.rstrip("/") != f"https://{self.account_id}.r2.cloudflarestorage.com":
            raise ValueError("Endpoint S3 phải khớp account R2; không gửi khóa sang host khác")
        if self.region != "auto":
            raise ValueError("Kết nối R2 này dùng signing region auto")
        if not re.fullmatch(r"[a-zA-Z0-9_-]+(?:/[a-zA-Z0-9_-]+)*", self.key_prefix):
            raise ValueError("R2_KEY_PREFIX không hợp lệ")
        if credentials and (not self.access_key_id or not self.secret_access_key):
            raise ValueError("Chưa có R2_ACCESS_KEY_ID và R2_SECRET_ACCESS_KEY trong .env.r2")
        return self

    def summary(self):
        return {
            "account_id": self.account_id,
            "bucket": self.bucket,
            "endpoint": self.endpoint,
            "region": self.region,
            "public_url": self.public_url,
            "key_prefix": self.key_prefix,
            "access_key_configured": bool(self.access_key_id),
            "secret_key_configured": bool(self.secret_access_key),
        }


def load_config(path=CONFIG):
    values = dotenv_values(path) if path.is_file() else {}

    def value(key, default=""):
        return os.environ.get(key, values.get(key) or default)

    account = value("R2_ACCOUNT_ID")
    return R2Config(
        account,
        value("R2_BUCKET"),
        value("R2_ENDPOINT", f"https://{account}.r2.cloudflarestorage.com"),
        region=value("R2_REGION", "auto"),
        public_url=value("R2_PUBLIC_BASE_URL"),
        access_key_id=value("R2_ACCESS_KEY_ID"),
        secret_access_key=value("R2_SECRET_ACCESS_KEY"),
        key_prefix=value("R2_KEY_PREFIX", "ai-studio"),
    ).validate()


def client(cfg):
    cfg.validate(credentials=True)
    import boto3
    from botocore.config import Config

    return boto3.client(
        "s3",
        endpoint_url=cfg.endpoint,
        region_name=cfg.region,
        aws_access_key_id=cfg.access_key_id,
        aws_secret_access_key=cfg.secret_access_key,
        config=Config(
            signature_version="s3v4",
            s3={"addressing_style": "path"},
            connect_timeout=10,
            read_timeout=30,
            retries={"mode": "standard", "max_attempts": 3},
            request_checksum_calculation="when_required",
            response_checksum_validation="when_required",
        ),
    )
