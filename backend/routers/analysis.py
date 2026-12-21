"""Pose analysis: GPU detection, progress, pose data, role labels, move matching, admin jobs.

The GCS progress file is the single source of truth while a run is going; the DB is
updated only once progress says "done".

1. POST /analyze  -> clear old data, create DB record, send to GPU (fire and forget)
2. The GPU writes progress to GCS every 200 frames
3. GET /progress  -> read the GCS progress file, sync the DB when done
4. DELETE /analyze -> write a cancel flag the GPU checks
5. GET /pose-data -> stream the pose JSON from GCS
"""
import json
import threading
from datetime import datetime, timedelta, timezone

import requests
from fastapi import APIRouter, Body, Depends, HTTPException
from fastapi.responses import StreamingResponse

from backend.deps import current_user_id, require_admin
from backend.helpers import POSE_SERVICE_URL, pose_auth_headers
from core.adapters.analyses import AnalysesAdapter
from core.adapters.repository import get_repo
from core.adapters.storage import BUCKET_NAME, _get_client as _gcs
from core.adapters.users import UsersAdapter
from core.adapters.videos import VideosAdapter

router = APIRouter(prefix="/api", tags=["analysis"])


def video_for(video_id: int, user_id: int) -> dict:
    """The video, if the user owns it or is an admin (Control works across all users)."""
    repo = get_repo()
    video = VideosAdapter(repo).get(video_id)
    if not video:
        raise HTTPException(status_code=404, detail="video not found")
    if video["user_id"] != user_id:
        user = UsersAdapter(repo).get(user_id)
        if not user or user.get("role") != "admin":
            raise HTTPException(status_code=404, detail="video not found")
    return video


def _read_progress(video_id: int) -> dict | None:
    try:
        blob = _gcs().bucket(BUCKET_NAME).blob(f"progress/{video_id}.json")
        blob.reload()  # fetch the latest generation, avoid stale reads
        return json.loads(blob.download_as_bytes(if_generation_match=blob.generation))
    except Exception:
        return None


def _delete_blob(path: str) -> None:
    try:
        blob = _gcs().bucket(BUCKET_NAME).blob(path)
        if blob.exists():
            blob.delete()
    except Exception:
        pass


def _summary(analysis: dict) -> dict | None:
    summary = analysis.get("summary")
    return json.loads(summary) if isinstance(summary, str) else summary


def _load_pose(video_id: int, analysis: dict) -> dict:
    summary = _summary(analysis)
    path = summary.get("pose_gcs_path") if summary else f"poses/{video_id}.json"
    return json.loads(_gcs().bucket(BUCKET_NAME).blob(path).download_as_bytes())


def _sync_db_if_done(video_id: int) -> None:
    """If GCS says done, make sure the DB matches (summary, has_pose, body focus, features)."""
    prog = _read_progress(video_id)
    if not prog or prog.get("status") != "done":
        return
    repo = get_repo()
    aa = AnalysesAdapter(repo)
    analysis = aa.get_by_video(video_id)
    if not analysis or analysis["status"] == "done":
        return
    summary = {
        "pose_gcs_path": prog.get("pose_gcs_path", f"poses/{video_id}.json"),
        "pose_size_kb": prog.get("pose_size_kb", 0),
    }
    aa.set_summary(analysis["id"], summary)
    update = {"has_pose": True}
    try:
        from core.classification import classify_body_focus
        pose_data = json.loads(_gcs().bucket(BUCKET_NAME).blob(summary["pose_gcs_path"]).download_as_bytes())
        update["body_focus"] = classify_body_focus(pose_data.get("frames", []))
        try:
            from core.pose_features import compute_and_store_features
            if compute_and_store_features(video_id, pose_data):
                update["has_features"] = True
        except Exception:
            pass
    except Exception:
        pass
    repo.update("bachata.videos", video_id, update)


# ── Analysis lifecycle ───────────────────────────────────────────────────────

@router.post("/videos/{video_id}/detect")
def detect_first_frame(video_id: int, user_id: int = Depends(current_user_id)):
    """Detect people in the first frame, so roles can be labelled before analysis."""
    video = video_for(video_id, user_id)
    if not video.get("filename"):
        raise HTTPException(status_code=400, detail="video has no file")
    try:
        resp = requests.post(
            f"{POSE_SERVICE_URL}/detect-first-frame",
            json={"gcs_bucket": BUCKET_NAME, "gcs_blob": video["filename"]},
            headers=pose_auth_headers(),
            timeout=120,
        )
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))
    if resp.status_code != 200:
        raise HTTPException(status_code=502, detail=f"GPU returned {resp.status_code}: {resp.text[:200]}")
    return resp.json()


@router.post("/videos/{video_id}/analyze", status_code=202)
def run_analysis(video_id: int, body: dict | None = Body(default=None), user_id: int = Depends(current_user_id)):
    video = video_for(video_id, user_id)
    if not video.get("filename"):
        raise HTTPException(status_code=400, detail="video has no file")
    body = body or {}
    bucket = _gcs().bucket(BUCKET_NAME)

    # Stop any existing run, then start from a clean slate
    try:
        bucket.blob(f"cancel/{video_id}").upload_from_string("1")
    except Exception:
        pass
    _delete_blob(f"progress/{video_id}.json")
    _delete_blob(f"poses/{video_id}.json")
    try:
        bucket.blob(f"cancel/{video_id}").delete()
    except Exception:
        pass

    repo = get_repo()
    aa = AnalysesAdapter(repo)
    for old in aa.select(video_id=video_id):
        aa.delete(old["id"])

    person_roles = body.get("person_roles")  # {person_index: "lead" | "follow"}
    max_persons = body.get("max_persons")
    analysis = aa.create(video_id=video_id, model="yolo26x-pose")
    aa.set_status(analysis["id"], "running")
    if person_roles:
        repo.update("bachata.videos", video_id, {"role_labels": json.dumps(person_roles)})

    payload = {
        "gcs_bucket": BUCKET_NAME,
        "gcs_blob": video["filename"],
        "video_id": video_id,
        "sample_every_n": body.get("sample_every_n", 2),
        "resolution": body.get("resolution", 640),
    }
    if person_roles:
        payload["person_roles"] = person_roles
    if max_persons:
        payload["max_persons"] = max_persons

    def send():
        try:
            requests.post(f"{POSE_SERVICE_URL}/analyze", json=payload,
                          headers=pose_auth_headers(), timeout=3600)
        except Exception:
            pass

    threading.Thread(target=send, daemon=True).start()
    return {"status": "started", "analysis_id": analysis["id"]}


@router.delete("/videos/{video_id}/analyze")
def cancel_analysis(video_id: int, user_id: int = Depends(current_user_id)):
    video_for(video_id, user_id)
    try:
        _gcs().bucket(BUCKET_NAME).blob(f"cancel/{video_id}").upload_from_string("1", content_type="text/plain")
    except Exception:
        pass
    repo = get_repo()
    aa = AnalysesAdapter(repo)
    for a in aa.select(video_id=video_id):
        if a["status"] != "done":
            aa.delete(a["id"])
    _delete_blob(f"poses/{video_id}.json")
    repo.update("bachata.videos", video_id, {"has_pose": False})
    return {"status": "cancelled"}


@router.get("/videos/{video_id}/progress")
def get_progress(video_id: int, user_id: int = Depends(current_user_id)):
    video_for(video_id, user_id)
    prog = _read_progress(video_id)
    if prog:
        if prog.get("status") == "done":
            _sync_db_if_done(video_id)
        return prog

    repo = get_repo()
    analysis = AnalysesAdapter(repo).get_by_video(video_id)
    if analysis:
        status = analysis["status"]
        if status == "done":
            return {"status": "done", "percent": 100, "step": "Complete"}
        if status == "running":
            created = analysis.get("created_at")
            if created and (datetime.now(timezone.utc) - created) > timedelta(minutes=30):
                AnalysesAdapter(repo).set_status(analysis["id"], "error")
                return {"status": "error", "percent": 0, "step": "Timed out — GPU never responded"}
            return {"status": "running", "percent": 0, "step": "Waiting for GPU..."}
        if status == "error":
            return {"status": "error", "percent": 0, "step": "Error"}
    return {"status": "idle", "percent": 0}


@router.get("/videos/{video_id}/pose-data")
def pose_data(video_id: int, user_id: int = Depends(current_user_id)):
    """Stream the pose JSON from GCS."""
    video_for(video_id, user_id)
    _sync_db_if_done(video_id)
    analysis = AnalysesAdapter(get_repo()).get_by_video(video_id)
    if not analysis or analysis["status"] != "done":
        raise HTTPException(status_code=404, detail="no pose data")
    summary = _summary(analysis)
    path = summary.get("pose_gcs_path") if summary else None
    if not path:
        raise HTTPException(status_code=404, detail="no pose file")
    blob = _gcs().bucket(BUCKET_NAME).blob(path)
    if not blob.exists():
        raise HTTPException(status_code=404, detail="pose file missing from storage")

    def stream():
        with blob.open("rb") as f:
            while chunk := f.read(1024 * 1024):
                yield chunk

    return StreamingResponse(stream(), media_type="application/json")


@router.get("/videos/{video_id}/role-labels")
def role_labels(video_id: int, user_id: int = Depends(current_user_id)):
    rl = video_for(video_id, user_id).get("role_labels")
    if isinstance(rl, str):
        try:
            rl = json.loads(rl)
        except Exception:
            rl = None
    return {"labels": rl}


# ── Move matching ────────────────────────────────────────────────────────────

@router.post("/videos/{video_id}/compute-features")
def compute_features(video_id: int, user_id: int = Depends(current_user_id)):
    """Compute pose feature vectors for move matching."""
    video = video_for(video_id, user_id)
    if not video.get("has_pose"):
        raise HTTPException(status_code=400, detail="no pose data — run analysis first")
    repo = get_repo()
    analysis = AnalysesAdapter(repo).get_by_video(video_id)
    if not analysis or analysis["status"] != "done":
        raise HTTPException(status_code=400, detail="analysis not complete")
    try:
        data = _load_pose(video_id, analysis)
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"failed to load pose data: {e}")
    from core.pose_features import compute_and_store_features
    if not compute_and_store_features(video_id, data):
        raise HTTPException(status_code=400, detail="no pose frames to extract features from")
    repo.update("bachata.videos", video_id, {"has_features": True})
    return {"status": "done"}


@router.post("/videos/{video_id}/find-similar")
def find_similar(video_id: int, body: dict | None = Body(default=None), user_id: int = Depends(current_user_id)):
    """Find similar move segments across other videos (DTW over pose features)."""
    video_for(video_id, user_id)
    body = body or {}
    start_sec, end_sec = body.get("start_sec"), body.get("end_sec")
    if start_sec is None or end_sec is None:
        raise HTTPException(status_code=400, detail="start_sec and end_sec required")
    if end_sec - start_sec < 0.5:
        raise HTTPException(status_code=400, detail="selection too short (min 0.5s)")

    from core.pose_features import load_features_from_gcs
    query = load_features_from_gcs(video_id)
    if query is None:
        raise HTTPException(status_code=400, detail="no features — compute features first")

    va = VideosAdapter(get_repo())
    candidates = [v["id"] for v in va.select(has_features=True) if v["id"] != video_id]
    if not candidates:
        return {"matches": [], "message": "no other videos with features"}

    from core.pose_matching import find_matches
    matches = find_matches(
        query_features=query["features"],
        query_timestamps=query["timestamps"],
        start_sec=start_sec,
        end_sec=end_sec,
        candidate_video_ids=candidates,
        person_id=body.get("person_id", 0),
        top_k=min(body.get("top_k", 5), 10),
    )
    for m in matches:
        v = va.get(m["video_id"])
        if v:
            m["title"] = v.get("title", "")
            m["thumbnail_url"] = v.get("thumbnail_url", "")
            m["gcs_url"] = v.get("gcs_url", "")
    return {"matches": matches}


# ── Admin: jobs and backfill ─────────────────────────────────────────────────

@router.get("/admin/jobs", dependencies=[Depends(require_admin)])
def list_jobs():
    repo = get_repo()
    va = VideosAdapter(repo)
    result = []
    for a in AnalysesAdapter(repo).select(order_by="id DESC"):
        video = va.get(a["video_id"])
        gcs_progress = _read_progress(a["video_id"])
        result.append({
            "id": a["id"],
            "video_id": a["video_id"],
            "video_title": video["title"] if video else "?",
            "status": gcs_progress["status"] if gcs_progress else a["status"],
            "model": a.get("model"),
            "created_at": str(a["created_at"]) if a.get("created_at") else None,
            "summary": _summary(a),
            "gcs_progress": gcs_progress,
        })
    return result


@router.delete("/admin/jobs/{analysis_id}", dependencies=[Depends(require_admin)])
def delete_job(analysis_id: int):
    aa = AnalysesAdapter(get_repo())
    analysis = aa.get(analysis_id)
    if not analysis:
        raise HTTPException(status_code=404, detail="not found")
    _delete_blob(f"progress/{analysis['video_id']}.json")
    _delete_blob(f"poses/{analysis['video_id']}.json")
    aa.delete(analysis_id)
    return {"status": "deleted", "id": analysis_id}


@router.post("/admin/jobs/cleanup", dependencies=[Depends(require_admin)])
def cleanup_jobs():
    """Mark runs that died (no progress, or running for over 30 min) as errors."""
    aa = AnalysesAdapter(get_repo())
    cleaned = 0
    for a in aa.select(status="running"):
        prog = _read_progress(a["video_id"])
        if prog and prog.get("status") == "running":
            created = a.get("created_at")
            if created and (datetime.now(timezone.utc) - created) < timedelta(minutes=30):
                continue
        _delete_blob(f"progress/{a['video_id']}.json")
        aa.set_status(a["id"], "error")
        cleaned += 1
    return {"cleaned": cleaned}


@router.post("/admin/compute-all-features", dependencies=[Depends(require_admin)])
def compute_all_features():
    """Backfill features for every analysed video that is missing them."""
    repo = get_repo()
    aa = AnalysesAdapter(repo)
    from core.pose_features import compute_and_store_features
    computed = errors = 0
    for v in VideosAdapter(repo).select(has_pose=True):
        if v.get("has_features"):
            continue
        analysis = aa.get_by_video(v["id"])
        if not analysis or analysis["status"] != "done":
            continue
        try:
            if compute_and_store_features(v["id"], _load_pose(v["id"], analysis)):
                repo.update("bachata.videos", v["id"], {"has_features": True})
                computed += 1
            else:
                errors += 1
        except Exception:
            errors += 1
    return {"computed": computed, "errors": errors}
