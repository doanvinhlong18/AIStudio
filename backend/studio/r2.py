"""Private R2 connection and S3 operations. Credentials never leave this module's status boundary."""

import hashlib
import json
import os
import uuid
from urllib.parse import quote

import boto3
from botocore.config import Config
from botocore.exceptions import ClientError
from dotenv import dotenv_values

from .models import R2ConnectionInput, R2Status
from . import r2_config

CONFIG = r2_config.CONFIG
R2Config = r2_config.R2Config
client = r2_config.client
load_config = r2_config.load_config

FILENAMES = {
    "video": "video.mp4",
    "thumbnail": "thumbnail.png",
    "subtitles": "subtitles.srt",
    "metadata": "metadata.json",
    "timeline": "timeline.json",
}
MIMES = {
    "video": "video/mp4",
    "thumbnail": "image/png",
    "subtitles": "application/x-subrip; charset=utf-8",
    "metadata": "application/json",
    "timeline": "application/json",
}


def sha256_file(path):
    result = hashlib.sha256()
    with path.open("rb") as source:
        for chunk in iter(lambda: source.read(1024 * 1024), b""):
            result.update(chunk)
    return result.hexdigest()


class R2Connection:
    def __init__(self, cfg):
        self.cfg = cfg
        self.path = cfg.data_dir / "runtime/r2-connection.json"

    def load(self):
        config_path = self.cfg.r2_config_path
        if config_path.is_file() or os.environ.get("R2_ACCOUNT_ID"):
            try:
                config = load_config(config_path)
                values = dotenv_values(config_path) if config_path.is_file() else {}
                return {
                    "account_id": config.account_id,
                    "bucket": config.bucket,
                    "prefix": values.get("R2_VIDEO_PREFIX") or config.key_prefix + "/videos",
                    "access_key_id": config.access_key_id,
                    "secret_access_key": config.secret_access_key,
                    "enabled": values.get("R2_VIDEO_AUTO_UPLOAD", str(self.cfg.r2_auto_upload)).lower()
                    == "true",
                    "prune_local": values.get("R2_PRUNE_LOCAL", "true").lower() == "true",
                    "checked_at": float(values["R2_CHECKED_AT"]) if values.get("R2_CHECKED_AT") else None,
                }
            except Exception:
                raise ValueError(
                    "Cấu hình .env.r2 không hợp lệ; kiểm tra account, bucket, endpoint và thư mục."
                ) from None
        if self.path.is_file():
            return json.loads(self.path.read_text(encoding="utf-8"))
        return {
            "account_id": self.cfg.r2_account_id,
            "bucket": self.cfg.r2_bucket,
            "prefix": self.cfg.r2_prefix,
            "access_key_id": "",
            "secret_access_key": "",
            "enabled": True,
            "prune_local": True,
        }

    def status(self):
        value = self.load()
        return R2Status(
            **{k: value[k] for k in ("account_id", "bucket", "prefix", "enabled", "prune_local")},
            endpoint=f"https://{value['account_id']}.r2.cloudflarestorage.com" if value["account_id"] else "",
            configured=bool(value.get("access_key_id") and value.get("secret_access_key")),
            checked_at=value.get("checked_at"),
        )

    def scope(self):
        value = self.load()
        return json.dumps([value["account_id"], value["bucket"], value["prefix"]], separators=(",", ":"))

    def save(self, request, store_factory=None):
        import time

        previous = self.load()
        access = request.access_key_id.get_secret_value() if request.access_key_id else ""
        secret = request.secret_access_key.get_secret_value() if request.secret_access_key else ""
        if bool(access) != bool(secret):
            raise ValueError("Nhập đủ Access Key ID và Secret Access Key cùng một cặp")
        same_target = all(getattr(request, k) == previous[k] for k in ("account_id", "bucket", "prefix"))
        value = request.model_dump(exclude={"access_key_id", "secret_access_key"})
        value.update(
            access_key_id=access or (previous.get("access_key_id", "") if same_target else ""),
            secret_access_key=secret or (previous.get("secret_access_key", "") if same_target else ""),
        )
        if not value["access_key_id"] or not value["secret_access_key"]:
            raise ValueError("Cần cặp Access Key ID / Secret Access Key của R2")
        store = (store_factory or R2Store)(value)
        try:
            store.check_connection()
        except Exception as exc:
            raise ValueError(store.safe_error(exc)) from None
        value["checked_at"] = time.time()
        # Use the same project-local configuration contract as the remote branch/CLI.
        config_path = self.cfg.r2_config_path
        existing = dict(dotenv_values(config_path)) if config_path.is_file() else {}
        existing.update(
            {
                "R2_ACCOUNT_ID": value["account_id"],
                "R2_BUCKET": value["bucket"],
                "R2_ENDPOINT": f"https://{value['account_id']}.r2.cloudflarestorage.com",
                "R2_REGION": "auto",
                "R2_KEY_PREFIX": existing.get("R2_KEY_PREFIX") or "ai-studio",
                "R2_ACCESS_KEY_ID": value["access_key_id"],
                "R2_SECRET_ACCESS_KEY": value["secret_access_key"],
                "R2_VIDEO_PREFIX": value["prefix"],
                "R2_VIDEO_AUTO_UPLOAD": str(value["enabled"]).lower(),
                "R2_PRUNE_LOCAL": str(value["prune_local"]).lower(),
                "R2_CHECKED_AT": str(value["checked_at"]),
            }
        )
        config_path.parent.mkdir(parents=True, exist_ok=True)
        partial = config_path.with_name(f"{config_path.name}.{uuid.uuid4().hex}.tmp")
        try:
            partial.write_text(
                "# Local R2 configuration. Never commit this file.\n"
                + "\n".join(k + "=" + json.dumps(v or "") for k, v in existing.items())
                + "\n",
                encoding="utf-8",
            )
            partial.replace(config_path)
        finally:
            partial.unlink(missing_ok=True)
        return self.status()


class R2Store:
    def __init__(self, connection, client=None):
        # Validate the account/bucket/prefix before constructing a network endpoint.
        R2ConnectionInput.model_validate(
            connection
            if "checked_at" not in connection
            else {k: v for k, v in connection.items() if k != "checked_at"}
        )
        self.connection = connection
        self.bucket, self.prefix = connection["bucket"], connection["prefix"]
        self.client = client or boto3.client(
            "s3",
            endpoint_url=f"https://{connection['account_id']}.r2.cloudflarestorage.com",
            region_name="auto",
            aws_access_key_id=connection["access_key_id"],
            aws_secret_access_key=connection["secret_access_key"],
            config=Config(
                signature_version="s3v4",
                s3={"addressing_style": "path"},
                retries={"mode": "standard", "max_attempts": 2},
                connect_timeout=10,
                read_timeout=120,
                request_checksum_calculation="when_required",
                response_checksum_validation="when_required",
            ),
        )

    @staticmethod
    def safe_error(exc):
        code = (
            exc.response.get("Error", {}).get("Code", "")
            if isinstance(exc, ClientError)
            else type(exc).__name__
        )
        if code in {"AccessDenied", "InvalidAccessKeyId", "SignatureDoesNotMatch", "Unauthorized"}:
            return "R2 từ chối truy cập. Kiểm tra cặp key và quyền đọc, ghi, xóa trong bucket."
        if code in {"NoSuchBucket", "NotFound", "404"}:
            return "Không tìm thấy bucket hoặc file trên R2."
        return "Chưa hoàn tất thao tác R2. Kiểm tra kết nối và quyền truy cập; dữ liệu local được giữ để thử lại."

    def key(self, id, role):
        if len(id) != 32 or any(c not in "0123456789abcdef" for c in id):
            raise ValueError("Mã video không hợp lệ")
        filename = "manifest.json" if role == "manifest" else FILENAMES[role]
        return f"{self.prefix}/{id}/{filename}"

    def check_connection(self):
        key = f"{self.prefix}/_checks/{uuid.uuid4().hex}.txt"
        value = b"AIStudio R2 connection check"
        try:
            self.client.put_object(Bucket=self.bucket, Key=key, Body=value, ContentType="text/plain")
            body = self.client.get_object(Bucket=self.bucket, Key=key)["Body"]
            try:
                if body.read(1000) != value:
                    raise ValueError("R2 read verification failed")
            finally:
                body.close()
        finally:
            self.client.delete_object(Bucket=self.bucket, Key=key)
        if self.exists(key):
            raise ValueError("R2 delete verification failed")

    def exists(self, key):
        try:
            return self.client.head_object(Bucket=self.bucket, Key=key)
        except ClientError as exc:
            if exc.response.get("Error", {}).get("Code") in {"404", "NoSuchKey", "NotFound"}:
                return None
            raise

    def upload(self, manifest, file, path, progress):
        key = self.key(manifest.id, file.role)
        head = self.exists(key)
        if (
            head
            and head.get("ContentLength") == file.size
            and head.get("Metadata", {}).get("sha256") == file.sha256
        ):
            progress(file.size)
            return
        if path.stat().st_size != file.size or sha256_file(path) != file.sha256:
            raise ValueError("Bản local đã thay đổi trước khi tải lên; chưa xóa dữ liệu local")
        with path.open("rb") as source:

            class Reader:
                def read(self, size=-1):
                    value = source.read(size)
                    progress(len(value))
                    return value

                def seek(self, *args):
                    return source.seek(*args)

                def tell(self):
                    return source.tell()

            self.client.put_object(
                Bucket=self.bucket,
                Key=key,
                Body=Reader(),
                ContentLength=file.size,
                ContentType=MIMES[file.role],
                Metadata={"sha256": file.sha256},
            )
        head = self.exists(key)
        if (
            not head
            or head.get("ContentLength") != file.size
            or head.get("Metadata", {}).get("sha256") != file.sha256
        ):
            raise ValueError("Chưa xác minh được file tải lên R2")

    def publish(self, manifest):
        raw = manifest.model_dump_json().encode("utf-8")
        self.client.put_object(
            Bucket=self.bucket,
            Key=self.key(manifest.id, "manifest"),
            Body=raw,
            ContentType="application/json",
        )
        head = self.exists(self.key(manifest.id, "manifest"))
        if not head or head.get("ContentLength") != len(raw):
            raise ValueError("Chưa xác minh được metadata trên R2")

    def delete_video(self, manifest, check=lambda: None):
        for role in [*FILENAMES, "manifest"]:
            check()
            key = self.key(manifest.id, role)
            self.client.delete_object(Bucket=self.bucket, Key=key)
            if self.exists(key):
                raise ValueError("R2 chưa xác nhận đã xóa file; sẽ tiếp tục dọn khi thử lại")

    def url(self, manifest, role, download=False):
        if role not in {f.role for f in manifest.files}:
            raise KeyError(role)
        params = {"Bucket": self.bucket, "Key": self.key(manifest.id, role)}
        if download:
            params["ResponseContentDisposition"] = (
                f"attachment; filename=\"{FILENAMES[role]}\"; filename*=UTF-8''{quote(manifest.title + '.mp4' if role == 'video' else FILENAMES[role], safe='')}"
            )
        return self.client.generate_presigned_url("get_object", Params=params, ExpiresIn=3600)

    def manifests(self):
        from .models import VideoManifest

        paginator = self.client.get_paginator("list_objects_v2")
        for page in paginator.paginate(Bucket=self.bucket, Prefix=self.prefix + "/"):
            for value in page.get("Contents", []):
                key = value["Key"]
                relative = key.removeprefix(self.prefix + "/")
                pieces = relative.split("/")
                if len(pieces) != 2 or pieces[1] != "manifest.json" or value["Size"] > 64000:
                    continue
                try:
                    if self.key(pieces[0], "manifest") != key:
                        continue
                    body = self.client.get_object(Bucket=self.bucket, Key=key)["Body"]
                    try:
                        manifest = VideoManifest.model_validate_json(body.read(64001))
                    finally:
                        body.close()
                    if manifest.id == pieces[0]:
                        yield manifest
                except (ValueError, KeyError):
                    continue
