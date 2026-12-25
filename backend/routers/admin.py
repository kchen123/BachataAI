"""Control panel (admin only): overview, users, tiers, global configs."""
import json

import requests
from fastapi import APIRouter, Body, Depends, HTTPException
from pydantic import BaseModel

from backend.deps import require_admin
from backend.helpers import POSE_SERVICE_URL, empty, pose_auth_headers, public_user, serialize
from backend.ownership import media_view
from core.adapters.analyses import AnalysesAdapter
from core.adapters.repository import get_repo
from core.adapters.storage import BUCKET_NAME, _get_client as _gcs
from core.adapters.tiers import TiersAdapter, UserTiersAdapter
from core.adapters.users import UsersAdapter
from core.adapters.videos import VideosAdapter

router = APIRouter(prefix="/api/admin", tags=["admin"], dependencies=[Depends(require_admin)])

CONFIGS_TABLE = "bachata.global_configs"


class UserIn(BaseModel):
    username: str | None = None
    password: str | None = None
    display_name: str | None = None
    email: str | None = None
    role: str | None = None
    tier_id: int | None = None


class TierIn(BaseModel):
    name: str | None = None
    month_rev: float | None = None
    year_rev: float | None = None


# ── Overview (what the Control page shows on load) ───────────────────────────

@router.get("/overview")
def overview():
    repo = get_repo()
    users = UsersAdapter(repo).select(order_by="id ASC")
    videos = VideosAdapter(repo).select()
    analyses = AnalysesAdapter(repo).select()
    tiers = TiersAdapter(repo).select(order_by="id ASC")
    tier_names = {t["id"]: t["name"] for t in tiers}
    user_tier = {ut["user_id"]: ut["tier_id"] for ut in UserTiersAdapter(repo).select()}
    video_owner = {v["id"]: v["user_id"] for v in videos}

    rows = []
    for u in users:
        row = public_user(u)
        row["tier_id"] = user_tier.get(u["id"])
        row["tier_name"] = tier_names.get(row["tier_id"])
        row["video_count"] = sum(1 for v in videos if v["user_id"] == u["id"])
        row["analysis_count"] = sum(1 for a in analyses if video_owner.get(a.get("video_id")) == u["id"])
        rows.append(row)

    return {
        "stats": {
            "users": len(users),
            "videos": len(videos),
            "analyses_done": sum(1 for a in analyses if a.get("status") == "done"),
            "analyses_running": sum(1 for a in analyses if a.get("status") == "running"),
            "analyses_error": sum(1 for a in analyses if a.get("status") == "error"),
        },
        "users": rows,
        "tiers": [serialize(t) for t in tiers],
        # Through media_view: the browser never receives a permanent storage URL
        "analyzed_videos": [serialize(media_view(v)) for v in videos if v.get("has_pose")],
    }


# ── Users ────────────────────────────────────────────────────────────────────

@router.get("/users")
def list_users():
    return [public_user(u) for u in UsersAdapter(get_repo()).select(order_by="id ASC")]


@router.post("/users", status_code=201)
def create_user(body: UserIn):
    username = (body.username or "").strip()
    password = (body.password or "").strip()
    if not username or not password:
        raise HTTPException(status_code=400, detail="username and password required")
    # Whitelisted roles only; anything else becomes a plain user (as in the Flask version)
    role = body.role if body.role in ("admin", "user") else "user"
    repo = get_repo()
    users = UsersAdapter(repo)
    if users.get_by_username(username):
        raise HTTPException(status_code=409, detail="username already exists")
    user = users.create(username=username, password=password,
                        display_name=body.display_name or username, email=body.email, role=role)
    if body.tier_id:
        UserTiersAdapter(repo).add(user_id=user["id"], tier_id=body.tier_id)
    return public_user(user)


@router.patch("/users/{user_id}")
def update_user(user_id: int, body: dict = Body(...), admin_id: int = Depends(require_admin)):
    repo = get_repo()
    users = UsersAdapter(repo)
    if not users.get(user_id):
        raise HTTPException(status_code=404, detail="not found")

    profile = {k: body[k] for k in ("username", "display_name", "email", "role") if k in body}
    if "role" in profile and profile["role"] not in ("admin", "user"):
        raise HTTPException(status_code=400, detail="invalid role")
    if user_id == admin_id and profile.get("role") == "user":
        raise HTTPException(status_code=400, detail="cannot remove your own admin role")
    if profile:
        users.update_profile(user_id, profile)

    if body.get("password"):
        users.set_password(user_id, body["password"])  # hash only; clears any legacy plaintext

    if "tier_id" in body:  # present means set (or clear, when null)
        uta = UserTiersAdapter(repo)
        existing = uta.get_by_user(user_id)
        tier_id = body["tier_id"]
        if tier_id:
            if existing:
                uta.update(existing["id"], tier_id=tier_id)
            else:
                uta.add(user_id=user_id, tier_id=tier_id)
        elif existing:
            uta.delete(existing["id"])

    return public_user(users.get(user_id))


@router.delete("/users/{user_id}")
def delete_user(user_id: int, admin_id: int = Depends(require_admin)):
    users = UsersAdapter(get_repo())
    if not users.get(user_id):
        raise HTTPException(status_code=404, detail="not found")
    if user_id == admin_id:
        raise HTTPException(status_code=400, detail="cannot delete yourself")
    users.delete(user_id)
    return empty()


# ── Tiers ────────────────────────────────────────────────────────────────────

@router.post("/tiers", status_code=201)
def create_tier(body: TierIn):
    name = (body.name or "").strip()
    if not name:
        raise HTTPException(status_code=400, detail="name required")
    tier = TiersAdapter(get_repo()).add(name=name, month_rev=body.month_rev or 0, year_rev=body.year_rev or 0)
    return serialize(tier)


@router.patch("/tiers/{tier_id}")
def update_tier(tier_id: int, body: TierIn):
    ta = TiersAdapter(get_repo())
    if not ta.get(tier_id):
        raise HTTPException(status_code=404, detail="not found")
    fields = body.model_dump(exclude_unset=True)
    if fields:
        ta.update(tier_id, **fields)
    return serialize(ta.get(tier_id))


@router.delete("/tiers/{tier_id}")
def delete_tier(tier_id: int):
    TiersAdapter(get_repo()).delete(tier_id)
    return empty()


# ── Global configs (DB-backed JSON documents) ────────────────────────────────

def _value(row: dict):
    val = row["value"]
    return json.loads(val) if isinstance(val, str) else val


@router.get("/configs")
def list_configs():
    rows = get_repo().select(CONFIGS_TABLE, order_by="key")
    return [{"key": r["key"], "value": _value(r),
             "updated_at": str(r["updated_at"]) if r.get("updated_at") else None} for r in rows]


@router.get("/configs/{key}")
def get_config(key: str):
    rows = get_repo().select(CONFIGS_TABLE, {"key": key})
    if not rows:
        raise HTTPException(status_code=404, detail="not found")
    return _value(rows[0])


@router.put("/configs/{key}")
def save_config(key: str, data=Body(...)):
    repo = get_repo()
    repo.execute(
        """INSERT INTO bachata.global_configs (key, value, updated_at) VALUES (%s, %s, NOW())
           ON CONFLICT (key) DO UPDATE SET value = EXCLUDED.value, updated_at = NOW()""",
        [key, json.dumps(data)],
    )
    # pose_config also goes to GCS, and the GPU service hot-reloads it
    if key == "pose_config":
        try:
            _gcs().bucket(BUCKET_NAME).blob("config/pose_config.json").upload_from_string(
                json.dumps(data, indent=2), content_type="application/json")
            requests.post(f"{POSE_SERVICE_URL}/reload-config", headers=pose_auth_headers(), timeout=10)
        except Exception:
            pass
    return {"status": "saved"}


@router.delete("/configs/{key}")
def delete_config(key: str):
    get_repo().execute("DELETE FROM bachata.global_configs WHERE key = %s", [key])
    return empty()
