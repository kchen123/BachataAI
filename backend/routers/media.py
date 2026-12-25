"""Authorised media access: same-origin URLs that redirect to short-lived signed GCS URLs.

The browser never receives a permanent storage URL. Each request is checked for login and
ownership (or admin) before a signed URL is issued.
"""
from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import RedirectResponse

from backend.ownership import current_user, is_admin, owned_video_or_404
from core.adapters import storage
from core.adapters.storage import SIGNED_URL_TTL_SEC, blob_name_from_url

router = APIRouter(tags=["media"], include_in_schema=False)

# Let the browser reuse the redirect, but never beyond the signed URL's remaining life.
_REDIRECT_MAX_AGE = max(60, min(3600, SIGNED_URL_TTL_SEC // 2 - 300))


def _redirect_to(blob_name: str, stored_url: str | None = None) -> RedirectResponse:
    url = storage.signed_url(blob_name)
    if url is None:
        # Signing unavailable (misconfiguration). Fall back to the stored URL, which only
        # works while the bucket is still public; after lockdown it fails closed (403).
        if not stored_url:
            raise HTTPException(status_code=503, detail="media unavailable")
        url = stored_url
    return RedirectResponse(url, status_code=302, headers={
        "Cache-Control": f"private, max-age={_REDIRECT_MAX_AGE}",
        "Referrer-Policy": "no-referrer",
    })


@router.get("/media/video/{video_id}")
def video_file(video_id: int, user: dict = Depends(current_user)):
    video = owned_video_or_404(video_id, user)
    name = blob_name_from_url(video.get("gcs_url"))
    if not name:
        raise HTTPException(status_code=404, detail="not found")
    return _redirect_to(name, video.get("gcs_url"))


@router.get("/media/thumb/{video_id}")
def video_thumb(video_id: int, user: dict = Depends(current_user)):
    video = owned_video_or_404(video_id, user)
    name = blob_name_from_url(video.get("thumbnail_url"))
    if not name:
        raise HTTPException(status_code=404, detail="not found")
    return _redirect_to(name, video.get("thumbnail_url"))


@router.get("/media/anime/{job_id}")
def anime_result(job_id: str, user: dict = Depends(current_user)):
    if not is_admin(user) or not job_id.replace("-", "").isalnum():
        raise HTTPException(status_code=404, detail="not found")
    return _redirect_to(f"anime/{job_id}.mp4")
