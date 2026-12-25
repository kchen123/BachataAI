"""Google Cloud Storage adapter for video files."""

import os
import time
import logging
import tempfile
import threading
from datetime import timedelta
import cv2
from google.cloud import storage

BUCKET_NAME = "bachataai-videos"
PUBLIC_PREFIX = f"https://storage.googleapis.com/{BUCKET_NAME}/"
_client = None
log = logging.getLogger(__name__)

# Signed URLs: how long a URL is valid, and how long we reuse one before re-signing.
SIGNED_URL_TTL_SEC = int(os.environ.get("SIGNED_URL_TTL_SEC", 4 * 3600))
_SIGNED_CACHE_REUSE_SEC = SIGNED_URL_TTL_SEC // 2
_signed_cache: dict[str, tuple[str, float]] = {}
_signed_lock = threading.Lock()


def _get_client():
    global _client
    if _client is None:
        _client = storage.Client()
    return _client


def blob_name_from_url(url: str | None) -> str | None:
    """Return the object name for a stored public-style URL in our bucket, else None.

    The database stores `https://storage.googleapis.com/<bucket>/<name>`; we keep
    that format for backward compatibility and only use it to locate the object.
    """
    if not url or not url.startswith(PUBLIC_PREFIX):
        return None
    name = url[len(PUBLIC_PREFIX):]
    return name or None


def _sign(blob_name: str, ttl_sec: int) -> str:
    """Create a V4 GET signed URL.

    Works with key-file credentials, and with keyless credentials (Cloud Run,
    gcloud ADC) via the IAM signBlob API, which requires the signing service
    account to hold roles/iam.serviceAccountTokenCreator on itself.
    SIGNING_SERVICE_ACCOUNT overrides the service account used for signing.
    """
    import google.auth
    import google.auth.transport.requests

    blob = _get_client().bucket(BUCKET_NAME).blob(blob_name)
    expiration = timedelta(seconds=ttl_sec)
    creds, _ = google.auth.default()
    if hasattr(creds, "sign_bytes") and getattr(creds, "signer", None) is not None \
            and not os.environ.get("SIGNING_SERVICE_ACCOUNT"):
        return blob.generate_signed_url(version="v4", expiration=expiration, method="GET")
    if not creds.valid:
        creds.refresh(google.auth.transport.requests.Request())
    sa_email = os.environ.get("SIGNING_SERVICE_ACCOUNT") or getattr(creds, "service_account_email", None)
    return blob.generate_signed_url(
        version="v4", expiration=expiration, method="GET",
        service_account_email=sa_email, access_token=creds.token,
    )


def signed_url(blob_name: str) -> str | None:
    """Short-lived signed URL for an object, cached for half its lifetime.

    Returns None if signing fails (callers decide the fallback). Never logs the URL.
    """
    now = time.time()
    with _signed_lock:
        hit = _signed_cache.get(blob_name)
        if hit and hit[1] > now:
            return hit[0]
    try:
        url = _sign(blob_name, SIGNED_URL_TTL_SEC)
    except Exception as e:  # noqa: BLE001 - signing misconfiguration must not crash pages
        log.warning("Signed URL generation failed for an object: %s", type(e).__name__)
        return None
    with _signed_lock:
        _signed_cache[blob_name] = (url, now + _SIGNED_CACHE_REUSE_SEC)
    return url


def forget_signed(blob_name: str | None):
    """Drop a cached signed URL (e.g. after the object is deleted)."""
    if blob_name:
        with _signed_lock:
            _signed_cache.pop(blob_name, None)


def upload_blob(filename: str, local_path: str, content_type: str = "video/mp4"):
    """Upload a file to GCS and return the public URL."""
    bucket = _get_client().bucket(BUCKET_NAME)
    blob = bucket.blob(filename)
    blob.upload_from_filename(local_path, content_type=content_type)
    return blob.public_url


def generate_thumbnail(gcs_url: str, width: int = 320) -> str | None:
    """Download video from GCS, extract frame at 1s, upload JPG thumbnail.
    Returns the public URL of the thumbnail, or None on failure."""
    # Derive blob name from URL
    prefix = f"https://storage.googleapis.com/{BUCKET_NAME}/"
    if not gcs_url.startswith(prefix):
        return None
    blob_name = gcs_url[len(prefix):]
    thumb_name = f"thumbs/{os.path.splitext(blob_name)[0]}.jpg"

    bucket = _get_client().bucket(BUCKET_NAME)

    thumb_blob = bucket.blob(thumb_name)
    if thumb_blob.exists():
        return thumb_blob.public_url

    # Download video to temp file
    video_blob = bucket.blob(blob_name)
    if not video_blob.exists():
        return None

    with tempfile.NamedTemporaryFile(suffix=".mp4", delete=False) as tmp:
        tmp_path = tmp.name
    try:
        video_blob.download_to_filename(tmp_path)
        cap = cv2.VideoCapture(tmp_path)
        fps = cap.get(cv2.CAP_PROP_FPS) or 30
        # Seek to 1 second
        cap.set(cv2.CAP_PROP_POS_FRAMES, int(fps))
        ret, frame = cap.read()
        if not ret:
            # Try first frame
            cap.set(cv2.CAP_PROP_POS_FRAMES, 0)
            ret, frame = cap.read()
        cap.release()
        if not ret:
            return None

        # Resize
        h, w = frame.shape[:2]
        scale = width / w
        frame = cv2.resize(frame, (width, int(h * scale)))

        # Save as JPG
        thumb_path = tmp_path + ".jpg"
        cv2.imwrite(thumb_path, frame, [cv2.IMWRITE_JPEG_QUALITY, 75])

        # Upload
        thumb_blob.upload_from_filename(thumb_path, content_type="image/jpeg")
        os.unlink(thumb_path)
        return thumb_blob.public_url
    except Exception:
        return None
    finally:
        os.unlink(tmp_path)
