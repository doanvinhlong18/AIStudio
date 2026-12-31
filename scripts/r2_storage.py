"""Configure R2, verify read/write access, and optionally inspect/download selected objects."""

import argparse
import getpass
import hashlib
import json
import sys
import uuid
from pathlib import Path, PurePosixPath

from dotenv import dotenv_values

ROOT = Path(__file__).resolve().parents[1]
CONFIG = ROOT / ".env.r2"
sys.path.insert(0, str(ROOT / "backend"))
from studio.r2 import R2Config, client, load_config  # noqa: E402


def configure(account_id, bucket, public_url="", prompt=False, path=CONFIG):
    old = dotenv_values(path) if path.is_file() else {}
    # Keys for a different account must never be silently reused.
    same_account = old.get("R2_ACCOUNT_ID") == account_id
    key = old.get("R2_ACCESS_KEY_ID", "") if same_account else ""
    secret = old.get("R2_SECRET_ACCESS_KEY", "") if same_account else ""
    if prompt:
        if not sys.stdin.isatty():
            raise ValueError("Nhập khóa trong terminal tương tác; không truyền khóa qua command line hoặc chat")
        key = getpass.getpass("R2 Access Key ID (ẩn): ").strip()
        secret = getpass.getpass("R2 Secret Access Key (ẩn): ").strip()
    cfg = R2Config(account_id, bucket, f"https://{account_id}.r2.cloudflarestorage.com",
                   public_url=public_url or old.get("R2_PUBLIC_BASE_URL", ""), access_key_id=key or "", secret_access_key=secret or "",
                   key_prefix=old.get("R2_KEY_PREFIX") or "ai-studio").validate()
    values = {**old, "R2_ACCOUNT_ID": cfg.account_id, "R2_BUCKET": cfg.bucket, "R2_ENDPOINT": cfg.endpoint,
              "R2_REGION": cfg.region, "R2_PUBLIC_BASE_URL": cfg.public_url,
              "R2_ACCESS_KEY_ID": cfg.access_key_id, "R2_SECRET_ACCESS_KEY": cfg.secret_access_key,
              "R2_KEY_PREFIX": old.get("R2_KEY_PREFIX") or "ai-studio"}
    path.parent.mkdir(parents=True, exist_ok=True)
    partial = path.with_name(path.name + "." + uuid.uuid4().hex + ".tmp")
    partial.write_text("# Local R2 configuration. Never commit this file.\n" +
                       "\n".join(name + "=" + json.dumps(value) for name, value in values.items()) + "\n", encoding="utf-8")
    partial.replace(path)
    return cfg


def objects(s3, bucket, prefix="", limit=100):
    values = []
    pages = s3.get_paginator("list_objects_v2").paginate(Bucket=bucket, Prefix=prefix,
        PaginationConfig={"MaxItems": limit, "PageSize": min(limit, 1000)})
    for page in pages:
        for entry in page.get("Contents", []):
            values.append({"key": entry["Key"], "bytes": entry["Size"],
                           "modified_at": entry["LastModified"].isoformat()})
    return values


def download(s3, bucket, key, output=None, root=ROOT):
    logical = PurePosixPath(key)
    if not key or logical.is_absolute() or ".." in logical.parts or "\\" in key or not logical.name:
        raise ValueError("Object key không hợp lệ")
    staging = (root / "data/r2-downloads").resolve()
    target = (staging / (output or logical.name)).resolve()
    if not target.is_relative_to(staging) or target == staging:
        raise ValueError("Chỉ tải vào data/r2-downloads; không ghi đè database/config đang dùng")
    if target.exists():
        raise ValueError("File đích đã có; chọn tên mới để giữ bản cũ")
    target.parent.mkdir(parents=True, exist_ok=True)
    response = s3.get_object(Bucket=bucket, Key=key)
    partial = target.with_name(target.name + "." + uuid.uuid4().hex + ".partial")
    checksum = hashlib.sha256()
    size = 0
    with partial.open("xb") as destination:
        for chunk in response["Body"].iter_chunks(chunk_size=1024 * 1024):
            destination.write(chunk)
            checksum.update(chunk)
            size += len(chunk)
    if size != response["ContentLength"]:
        raise ValueError("File tải về chưa đủ byte; chưa công bố hoặc khôi phục")
    expected = response.get("Metadata", {}).get("sha256")
    if expected and checksum.hexdigest() != expected.lower():
        raise ValueError("Checksum SHA-256 không khớp; chưa công bố hoặc khôi phục")
    partial.replace(target)
    return {"downloaded": True, "key": key, "path": target.relative_to(root).as_posix(),
            "bytes": size, "sha256": checksum.hexdigest(), "remote_sha256_verified": bool(expected),
            "restored_live_database": False}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    setup = commands.add_parser("configure")
    setup.add_argument("--account-id", required=True)
    setup.add_argument("--bucket", required=True)
    setup.add_argument("--public-url", default="")
    setup.add_argument("--prompt-credentials", action="store_true")
    commands.add_parser("status")
    check = commands.add_parser("check")
    check.add_argument("--write", action="store_true", help="Write, verify and delete a small probe object")
    listing = commands.add_parser("list")
    listing.add_argument("--prefix", default="")
    listing.add_argument("--limit", type=int, default=100, choices=range(1, 1001))
    pulling = commands.add_parser("download")
    pulling.add_argument("key")
    pulling.add_argument("--name", help="Destination filename under data/r2-downloads")
    args = parser.parse_args()
    try:
        if args.command == "configure":
            cfg = configure(args.account_id, args.bucket, args.public_url, args.prompt_credentials)
            result = {"local_config_saved": True, "config": ".env.r2", **cfg.summary()}
        else:
            cfg = load_config()
            if args.command == "status":
                result = cfg.summary()
            else:
                s3 = client(cfg)
                if args.command == "check":
                    s3.head_bucket(Bucket=cfg.bucket)
                    result = {"connected": True, "bucket": cfg.bucket}
                    if args.write:
                        key = cfg.key_prefix + "/_checks/" + uuid.uuid4().hex + ".json"
                        content = b'{"probe":"ai-studio-r2-write"}\n'
                        sha = hashlib.sha256(content).hexdigest()
                        try:
                            s3.put_object(Bucket=cfg.bucket, Key=key, Body=content, ContentType="application/json", Metadata={"sha256": sha})
                            head = s3.head_object(Bucket=cfg.bucket, Key=key)
                            if head["ContentLength"] != len(content) or head.get("Metadata", {}).get("sha256") != sha:
                                raise ValueError("Write probe verification failed")
                            result["write_verified"] = True
                        finally:
                            s3.delete_object(Bucket=cfg.bucket, Key=key)
                elif args.command == "list":
                    result = {"bucket": cfg.bucket, "objects": objects(s3, cfg.bucket, args.prefix, args.limit)}
                else:
                    result = download(s3, cfg.bucket, args.key, args.name)
        print(json.dumps(result, ensure_ascii=False, indent=2))
        return 0
    except Exception as exc:
        # Do not print SDK request objects, credentials or signed headers.
        if hasattr(exc, "response") and isinstance(exc.response, dict):
            message = "R2 request failed: " + str(exc.response.get("Error", {}).get("Code", "UnknownError"))
        elif isinstance(exc, (ValueError, FileNotFoundError, ModuleNotFoundError)):
            message = str(exc)
        else:
            message = "R2 operation failed (" + type(exc).__name__ + "); kiểm tra kết nối và quyền bucket"
        print(message, file=sys.stderr)
        return 1


if __name__ == "__main__":
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    raise SystemExit(main())
