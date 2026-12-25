"""Proof-of-concept: anime-style conversion of a video on the GPU service (admin only)."""
import json
import uuid

import requests
from fastapi import APIRouter, Body, Depends, File, HTTPException, UploadFile

from backend.deps import require_admin
from backend.helpers import POSE_SERVICE_URL, pose_auth_headers
from core.adapters.storage import BUCKET_NAME, _get_client as _gcs

router = APIRouter(prefix="/api/poc", tags=["poc"], dependencies=[Depends(require_admin)])


@router.post("/upload")
def upload(file: UploadFile = File(...)):
    """Upload a video to GCS through the server."""
    job_id = uuid.uuid4().hex[:8]
    blob_name = f"poc/{job_id}_{file.filename}"
    _gcs().bucket(BUCKET_NAME).blob(blob_name).upload_from_file(file.file, content_type="video/mp4")
    return {"blob_name": blob_name, "job_id": job_id}


@router.post("/convert")
def convert(body: dict = Body(...)):
    """Run the conversion. Blocks until the GPU is done; the page polls /progress meanwhile."""
    blob_name, job_id = body.get("blob_name"), body.get("job_id")
    if not blob_name or not job_id:
        raise HTTPException(status_code=400, detail="blob_name and job_id required")
    try:
        resp = requests.post(
            f"{POSE_SERVICE_URL}/animify",
            json={
                "gcs_bucket": BUCKET_NAME,
                "gcs_blob": blob_name,
                "job_id": job_id,
                "sample_every_n": int(body.get("sample_every_n", 2)),
                "strength": float(body.get("strength", 0.75)),
            },
            headers=pose_auth_headers(),
            timeout=600,
        )
        return {"ok": True, "job_id": job_id, "status": resp.status_code}
    except Exception as e:
        # Write the error where the page's polling will see it
        try:
            _gcs().bucket(BUCKET_NAME).blob(f"progress/anime-{job_id}.json").upload_from_string(
                json.dumps({"status": "error", "percent": 0, "step": str(e)}), content_type="application/json")
        except Exception:
            pass
        raise HTTPException(status_code=502, detail=str(e))


@router.get("/progress/{job_id}")
def progress(job_id: str):
    blob = _gcs().bucket(BUCKET_NAME).blob(f"progress/anime-{job_id}.json")
    if not blob.exists():
        return {"status": "pending", "percent": 0, "step": "Waiting..."}
    data = json.loads(blob.download_as_text())
    if data.get("result_url"):
        # Never hand out the permanent storage URL; use the authorised redirect.
        data["result_url"] = f"/media/anime/{job_id}"
    return data
