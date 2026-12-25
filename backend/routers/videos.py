"""Studio library: folders and videos (a Drive-like browser), uploads, thumbnails, app config."""
import json
import os
import uuid

import google.auth
import google.auth.transport.requests
import requests
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel

from backend.deps import current_user_id
from backend.helpers import empty, serialize
from backend.ownership import current_user, media_view, owned_folder_or_404, owned_video_or_404
from core.adapters.analyses import AnalysesAdapter
from core.adapters.folders import FoldersAdapter
from core.adapters.repository import get_repo
from core.adapters.storage import BUCKET_NAME, _get_client as _gcs_client, generate_thumbnail
from core.adapters.videos import VideosAdapter

router = APIRouter(prefix="/api", tags=["videos"])

PAGE_SIZE = 20
ALLOWED_EXTS = {".mp4", ".mov", ".avi", ".webm", ".mkv"}
CONTENT_TYPES = {
    ".mp4": "video/mp4", ".mov": "video/quicktime",
    ".avi": "video/x-msvideo", ".webm": "video/webm", ".mkv": "video/x-matroska",
}


class NameIn(BaseModel):
    name: str


class TitleIn(BaseModel):
    title: str


class FolderIn(BaseModel):
    name: str
    parent_id: int | None = None


class VideoIn(BaseModel):
    title: str
    folder_id: int | None = None


class MoveIn(BaseModel):
    folder_id: int | None = None


class UploadUrlIn(BaseModel):
    filename: str = "video.mp4"
    folder_id: int | None = None


def own_folder(folder_id: int, user: dict) -> dict:
    """A folder the user owns (admins may manage any); 404 otherwise."""
    return owned_folder_or_404(folder_id, user)


def own_video(video_id: int, user: dict) -> dict:
    """A video the user owns (admins may manage any); 404 otherwise."""
    return owned_video_or_404(video_id, user)


def _row(video: dict | None) -> dict | None:
    """A video row as the browser sees it: no permanent storage URLs."""
    return serialize(media_view(video)) if video else None


def _page(user_id: int, folder_id: int | None, offset: int, body_focus: str | None):
    va = VideosAdapter(get_repo())
    if folder_id is not None:
        videos = va.list_by_folder(user_id, folder_id, limit=PAGE_SIZE + 1, offset=offset, body_focus=body_focus)
    else:
        videos = va.list_unfiled(user_id, limit=PAGE_SIZE + 1, offset=offset, body_focus=body_focus)
    return [_row(v) for v in videos[:PAGE_SIZE]], len(videos) > PAGE_SIZE


def upload_type(filename: str) -> tuple[str, str]:
    """(extension, content type) for an upload; 400 for anything that is not a supported video."""
    ext = os.path.splitext(filename or "")[1].lower()
    if ext not in ALLOWED_EXTS:
        raise HTTPException(status_code=400, detail=f"Unsupported format: {ext}")
    return ext, CONTENT_TYPES[ext]


# ── Browse ───────────────────────────────────────────────────────────────────

@router.get("/library")
def library(folder_id: int | None = None, body_focus: str | None = None,
            user: dict = Depends(current_user)):
    """One folder's view: the folder, its breadcrumbs, subfolders and first page of videos."""
    user_id = user["id"]
    fa = FoldersAdapter(get_repo())
    if folder_id is not None:
        folder = own_folder(folder_id, user)
        folders = fa.list_children(user_id, folder_id)
        breadcrumbs = fa.get_breadcrumbs(folder_id)
    else:
        folder, folders, breadcrumbs = None, fa.list_root(user_id), []
    videos, has_more = _page(user_id, folder_id, 0, body_focus or None)
    return {
        "folder": serialize(folder),
        "breadcrumbs": [serialize(b) for b in breadcrumbs],
        "folders": [serialize(f) for f in folders],
        "videos": videos,
        "has_more": has_more,
    }


@router.get("/videos/list")
def list_videos(offset: int = 0, folder_id: int | None = None, body_focus: str | None = None,
                user_id: int = Depends(current_user_id)):
    videos, has_more = _page(user_id, folder_id, offset, body_focus or None)
    return {"videos": videos, "has_more": has_more}


@router.get("/videos/{video_id}")
def get_video(video_id: int, user: dict = Depends(current_user)):
    return _row(own_video(video_id, user))


# ── Folders ──────────────────────────────────────────────────────────────────

@router.post("/folders", status_code=201)
def create_folder(body: FolderIn, user: dict = Depends(current_user)):
    if body.parent_id is not None:
        own_folder(body.parent_id, user)
    return serialize(FoldersAdapter(get_repo()).create(body.name, user["id"], body.parent_id))


@router.patch("/folders/{folder_id}")
def rename_folder(folder_id: int, body: NameIn, user: dict = Depends(current_user)):
    own_folder(folder_id, user)
    return serialize(FoldersAdapter(get_repo()).rename(folder_id, body.name))


@router.patch("/folders/{folder_id}/move")
def move_folder(folder_id: int, body: MoveIn, user: dict = Depends(current_user)):
    own_folder(folder_id, user)
    if body.folder_id is not None:
        if body.folder_id == folder_id:
            raise HTTPException(status_code=400, detail="cannot move a folder into itself")
        own_folder(body.folder_id, user)
        crumbs = FoldersAdapter(get_repo()).get_breadcrumbs(body.folder_id)
        if any(c["id"] == folder_id for c in crumbs):
            raise HTTPException(status_code=400, detail="cannot move a folder into its own subfolder")
    return serialize(FoldersAdapter(get_repo()).move(folder_id, body.folder_id))


@router.delete("/folders/{folder_id}")
def delete_folder(folder_id: int, user: dict = Depends(current_user)):
    own_folder(folder_id, user)
    FoldersAdapter(get_repo()).delete(folder_id)
    return empty()


# ── Videos ───────────────────────────────────────────────────────────────────

@router.post("/videos", status_code=201)
def create_video(body: VideoIn, user: dict = Depends(current_user)):
    if body.folder_id is not None:
        own_folder(body.folder_id, user)
    return _row(VideosAdapter(get_repo()).create(body.title, user["id"], body.folder_id))


@router.post("/videos/upload-url")
def upload_url(body: UploadUrlIn, user: dict = Depends(current_user)):
    """Create the video row and a resumable GCS upload session for a direct browser upload."""
    user_id = user["id"]
    if body.folder_id is not None:
        own_folder(body.folder_id, user)
    ext, ct = upload_type(body.filename)

    filename = f"{uuid.uuid4().hex}{ext}"
    gcs_url = f"https://storage.googleapis.com/{BUCKET_NAME}/{filename}"

    credentials, _ = google.auth.default()
    credentials.refresh(google.auth.transport.requests.Request())
    init = requests.post(
        f"https://storage.googleapis.com/upload/storage/v1/b/{BUCKET_NAME}/o?uploadType=resumable&name={filename}",
        headers={
            "Authorization": f"Bearer {credentials.token}",
            "Content-Type": "application/json",
            "X-Upload-Content-Type": ct,
        },
        json={"contentType": ct},
        timeout=30,
    )
    init.raise_for_status()

    title = os.path.splitext(body.filename)[0]
    va = VideosAdapter(get_repo())
    warning = None
    if va.select(user_id=user_id, folder_id=body.folder_id, title=title):
        warning = f"Video '{title}' already exists in this folder"
    video = va.create(title, user_id, body.folder_id, filename=filename, gcs_url=gcs_url)

    result = {"upload_url": init.headers["Location"], "content_type": ct, "video": _row(video)}
    if warning:
        result["warning"] = warning
    return result


@router.patch("/videos/{video_id}")
def rename_video(video_id: int, body: TitleIn, user: dict = Depends(current_user)):
    own_video(video_id, user)
    return _row(VideosAdapter(get_repo()).rename(video_id, body.title))


@router.patch("/videos/{video_id}/move")
def move_video(video_id: int, body: MoveIn, user: dict = Depends(current_user)):
    video = own_video(video_id, user)
    if body.folder_id is not None:
        folder = own_folder(body.folder_id, user)
        # Never into another user's folder (an admin moving someone's video keeps it in their tree)
        if folder["user_id"] != video["user_id"]:
            raise HTTPException(status_code=404, detail="not found")
    return _row(VideosAdapter(get_repo()).move(video_id, body.folder_id))


@router.delete("/videos/{video_id}")
def delete_video(video_id: int, user: dict = Depends(current_user)):
    """Delete the video, its files in GCS (video, thumbnail, poses, progress) and its analyses."""
    video = own_video(video_id, user)
    repo = get_repo()
    bucket = _gcs_client().bucket(BUCKET_NAME)
    prefix = f"https://storage.googleapis.com/{BUCKET_NAME}/"
    for field in ("gcs_url", "thumbnail_url"):
        url = video.get(field)
        if url and url.startswith(prefix):
            try:
                bucket.blob(url[len(prefix):]).delete()
            except Exception:
                pass
    for path in (f"poses/{video_id}.json", f"progress/{video_id}.json", f"cancel/{video_id}"):
        try:
            bucket.blob(path).delete()
        except Exception:
            pass
    aa = AnalysesAdapter(repo)
    for old in aa.select(video_id=video_id):
        aa.delete(old["id"])
    VideosAdapter(repo).delete(video_id)
    return empty()


@router.post("/videos/{video_id}/thumbnail")
def make_thumbnail(video_id: int, user: dict = Depends(current_user)):
    video = own_video(video_id, user)
    if not video.get("gcs_url"):
        raise HTTPException(status_code=404, detail="not found")
    thumb_url = generate_thumbnail(video["gcs_url"])
    if not thumb_url:
        raise HTTPException(status_code=500, detail="failed")
    get_repo().update("bachata.videos", video_id, {"thumbnail_url": thumb_url})
    # The authorised redirect, never the storage URL
    return {"thumbnail_url": f"/media/thumb/{video_id}"}


# ── App config (rendering params for the player) ─────────────────────────────

@router.get("/app-config", dependencies=[Depends(current_user_id)])
def app_config():
    """Player rendering params, read from config/app_config.json in GCS (as before the migration)."""
    try:
        blob = _gcs_client().bucket(BUCKET_NAME).blob("config/app_config.json")
        return json.loads(blob.download_as_bytes())
    except Exception:
        return {}
