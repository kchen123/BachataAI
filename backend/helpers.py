"""Helpers shared by the routers: JSON-safe rows, error responses, GPU service auth."""
import datetime
import os

import google.auth.transport.requests
import google.oauth2.id_token
from fastapi.responses import JSONResponse, Response

POSE_SERVICE_URL = os.environ.get("POSE_SERVICE_URL", "http://localhost:8080")


def serialize(row: dict | None) -> dict | None:
    """Convert datetime values to strings for JSON."""
    if row is None:
        return None
    return {k: (str(v) if isinstance(v, (datetime.datetime, datetime.date)) else v)
            for k, v in row.items()}


def public_user(user: dict | None) -> dict | None:
    """A user row without password fields."""
    if user is None:
        return None
    return serialize({k: v for k, v in user.items() if k not in ("password_hash", "password_plain")})


def error(status: int, message: str) -> JSONResponse:
    return JSONResponse({"error": message}, status_code=status)


def empty(status: int = 204) -> Response:
    return Response(status_code=status)


def pose_auth_headers() -> dict:
    """Auth headers for calling the pose GPU service (Cloud Run IAM)."""
    if POSE_SERVICE_URL.startswith("http://localhost"):
        return {}
    try:
        auth_req = google.auth.transport.requests.Request()
        token = google.oauth2.id_token.fetch_id_token(auth_req, POSE_SERVICE_URL)
        return {"Authorization": f"Bearer {token}"}
    except Exception:
        import shutil
        import subprocess
        gcloud_path = shutil.which("gcloud") or "gcloud"
        token = subprocess.check_output(
            [gcloud_path, "auth", "print-identity-token"], text=True, shell=True
        ).strip()
        return {"Authorization": f"Bearer {token}"}
