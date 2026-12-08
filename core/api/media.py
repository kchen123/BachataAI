"""Authorised media access: same-origin URLs that redirect to short-lived signed GCS URLs.

The browser never receives a permanent storage URL. Each request is checked for
login (global before_request) and ownership (or admin) before a signed URL is issued.
"""

from flask import Blueprint, redirect, abort, session
from core.adapters.repository import get_repo
from core.adapters.users import UsersAdapter
from core.adapters.videos import VideosAdapter
from core.adapters.storage import blob_name_from_url, signed_url, SIGNED_URL_TTL_SEC

media_bp = Blueprint("media", __name__)

# Let the browser reuse the redirect, but never beyond the signed URL's remaining life.
_REDIRECT_MAX_AGE = max(60, min(3600, SIGNED_URL_TTL_SEC // 2 - 300))


def _current_user():
    uid = session.get("user_id")
    return UsersAdapter(get_repo()).get(uid) if uid else None


def _redirect_to(blob_name: str, stored_url: str | None = None):
    url = signed_url(blob_name)
    if url is None:
        # Signing unavailable (misconfiguration). Fall back to the stored URL, which only
        # works while the bucket is still public; after lockdown it fails closed (403).
        if not stored_url:
            abort(503)
        url = stored_url
    resp = redirect(url, code=302)
    resp.headers["Cache-Control"] = f"private, max-age={_REDIRECT_MAX_AGE}"
    resp.headers["Referrer-Policy"] = "no-referrer"
    return resp


def _owned_video_or_404(video_id: int) -> dict:
    user = _current_user()
    video = VideosAdapter(get_repo()).get(video_id)
    if not user or not video:
        abort(404)
    if video["user_id"] != user["id"] and user.get("role") != "admin":
        abort(404)  # don't reveal that the video exists
    return video


@media_bp.route("/media/video/<int:video_id>")
def video_file(video_id):
    video = _owned_video_or_404(video_id)
    name = blob_name_from_url(video.get("gcs_url"))
    if not name:
        abort(404)
    return _redirect_to(name, video.get("gcs_url"))


@media_bp.route("/media/thumb/<int:video_id>")
def video_thumb(video_id):
    video = _owned_video_or_404(video_id)
    name = blob_name_from_url(video.get("thumbnail_url"))
    if not name:
        abort(404)
    return _redirect_to(name, video.get("thumbnail_url"))


@media_bp.route("/media/anime/<job_id>")
def anime_result(job_id):
    user = _current_user()
    if not user or user.get("role") != "admin":
        abort(404)
    if not job_id.replace("-", "").isalnum():
        abort(404)
    return _redirect_to(f"anime/{job_id}.mp4")


def media_view(video: dict) -> dict:
    """Copy of a video row with storage URLs replaced by authorised same-origin URLs.

    Database values are unchanged (backward compatible); only what reaches the browser changes.
    """
    v = dict(video)
    if v.get("gcs_url"):
        v["gcs_url"] = f"/media/video/{v['id']}"
    if v.get("thumbnail_url"):
        v["thumbnail_url"] = f"/media/thumb/{v['id']}"
    return v
