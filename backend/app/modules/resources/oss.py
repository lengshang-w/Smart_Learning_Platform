"""OSS adapter. Secrets are read locally and never returned to the browser."""
from datetime import timedelta
import os
from urllib.parse import quote

import alibabacloud_oss_v2 as oss


def service_error(error):
    """SDK V2 normally wraps ServiceError inside OperationError."""
    for _ in range(5):
        if isinstance(error, oss.exceptions.ServiceError):
            return error
        if not isinstance(error, oss.exceptions.OperationError):
            return None
        error = error.unwrap()
    return None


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

    def put_document(self, path, key, upload_id, sha256):
        return self.client().put_object_from_file(oss.PutObjectRequest(
            bucket=self.bucket, key=key, content_type='application/pdf',
            metadata={'upload-id': upload_id, 'sha256': sha256}, forbid_overwrite=True,
        ), str(path))

    def sign_document(self, bucket, key, filename):
        result = self.client().presign(oss.GetObjectRequest(
            # OSS rejects response-content-type on its default download domain.
            # The type was already set when uploading the object.
            bucket=bucket, key=key,
            response_content_disposition="attachment; filename=\"document.pdf\"; filename*=UTF-8''" + quote(filename, safe=''),
        ), expires=timedelta(seconds=self.ttl))
        return {'downloadUrl': result.url, 'expiresAt': result.expiration.isoformat()}

    def download_document(self, bucket, key, path):
        return self.client().get_object_to_file(oss.GetObjectRequest(bucket=bucket, key=key), str(path))

    def matches(self, manifest):
        """False means confirmed missing; other errors must never authorize cleanup."""
        try:
            result = self.client().head_object(oss.HeadObjectRequest(
                bucket=manifest["oss_bucket"], key=manifest["oss_object_key"],
            ))
        except Exception as error:
            detail = service_error(error)
            if detail is not None and detail.status_code == 404:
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
