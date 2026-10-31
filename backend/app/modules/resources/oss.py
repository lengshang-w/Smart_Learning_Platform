"""OSS adapter. Secrets are read locally and never returned to the browser."""
from datetime import timedelta
import os

import alibabacloud_oss_v2 as oss


class OssStore:
    def __init__(self):
        self.bucket = os.getenv("OSS_BUCKET", "2026zygc")
        self.prefix = os.getenv("OSS_PREFIX", "videos/").strip('/') + '/'
        self.region = os.getenv("OSS_REGION", "cn-beijing")
        self.endpoint = os.getenv("OSS_ENDPOINT", "https://oss-cn-beijing.aliyuncs.com")
        self.ttl = int(os.getenv("OSS_URL_TTL_SECONDS", "3600"))

    def client(self):
        if not os.getenv("OSS_ACCESS_KEY_ID") or not os.getenv("OSS_ACCESS_KEY_SECRET"):
            raise ValueError("尚未配置 OSS_ACCESS_KEY_ID 和 OSS_ACCESS_KEY_SECRET，请填写 backend/.env 并重启后端")
        config = oss.config.load_default()
        config.region, config.endpoint = self.region, self.endpoint
        config.credentials_provider = oss.credentials.EnvironmentVariableCredentialsProvider()
        config.connect_timeout = 10
        config.readwrite_timeout = 120
        config.retry_max_attempts = 2
        return oss.Client(config)

    def put(self, path, key, upload_id, sha256):
        return self.client().put_object_from_file(oss.PutObjectRequest(
            bucket=self.bucket, key=key, content_type="video/mp4",
            metadata={"upload-id": upload_id, "sha256": sha256},
            forbid_overwrite=True,
        ), str(path))

    def matches(self, manifest):
        """False means confirmed missing; other errors must never authorize cleanup."""
        try:
            result = self.client().head_object(oss.HeadObjectRequest(
                bucket=manifest["oss_bucket"], key=manifest["oss_object_key"],
            ))
        except oss.exceptions.ServiceError as error:
            if error.status_code == 404:
                return False
            raise
        return (result.content_length == manifest["size_bytes"]
                and result.metadata.get("upload-id") == manifest["upload_id"]
                and result.metadata.get("sha256") == manifest["file_sha256"])

    def sign(self, bucket, key):
        result = self.client().presign(
            oss.GetObjectRequest(bucket=bucket, key=key),
            expires=timedelta(seconds=self.ttl),
        )
        return {"playUrl": result.url, "expiresAt": result.expiration.isoformat()}

    def delete(self, manifest):
        self.client().delete_object(oss.DeleteObjectRequest(
            bucket=manifest["oss_bucket"], key=manifest["oss_object_key"],
        ))
