"""Ownership and private-media helpers shared by the routers.

Rules (see CLAUDE.md, Data protection):
- Routes that read or change a user's video, folder or analysis check ownership and return 404
  otherwise, so existence is never revealed.
- The browser never receives a permanent storage URL: rows go through media_view(), whose
  /media/... URLs check ownership and redirect to short-lived signed URLs.
"""
from fastapi import Depends, HTTPException
from fastapi.responses import JSONResponse

from backend.deps import current_user_id
from core.adapters.folders import FoldersAdapter
from core.adapters.repository import get_repo
from core.adapters.users import UsersAdapter
from core.adapters.videos import VideosAdapter


def not_found() -> HTTPException:
    return HTTPException(status_code=404, detail="not found")


def current_user(user_id: int = Depends(current_user_id)) -> dict:
    """The logged-in user's row (401 if the session points at a deleted user)."""
    user = UsersAdapter(get_repo()).get(user_id)
    if not user:
        raise HTTPException(status_code=401, detail="unauthorized")
    return user


def is_admin(user: dict | None) -> bool:
    return bool(user) and user.get("role") == "admin"


def owned_video_or_404(video_id: int, user: dict) -> dict:
    """A video the user owns (admins may see any); 404 otherwise."""
    video = VideosAdapter(get_repo()).get(video_id) if video_id else None
    if not user or not video:
        raise not_found()
    if video["user_id"] != user["id"] and not is_admin(user):
        raise not_found()
    return video


def owned_folder_or_404(folder_id: int | None, user: dict) -> dict | None:
    """A folder the user owns (admins may manage any); 404 otherwise. None passes through."""
    if folder_id is None:
        return None
    folder = FoldersAdapter(get_repo()).get(folder_id)
    if not folder or (folder["user_id"] != user["id"] and not is_admin(user)):
        raise not_found()
    return folder


def owned_or_404(table: str, row_id: int, user: dict, owner_col: str = "user_id") -> dict:
    """A row of a personal feature table that the user owns; 404 otherwise.
    Admins do not get access to other users' personal feature data through this helper."""
    row = get_repo().get(table, row_id)
    if not row or row.get(owner_col) != user["id"]:
        raise not_found()
    return row


def bad_request(msg: str, code: int = 400) -> JSONResponse:
    return JSONResponse({"error": msg}, status_code=code)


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
