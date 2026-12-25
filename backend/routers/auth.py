"""Login, logout, the current user, and their own account."""
from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import BaseModel

from backend.deps import current_user_id, session_data
from backend.helpers import public_user
from core.adapters.repository import get_repo
from core.adapters.tiers import TiersAdapter, UserTiersAdapter
from core.adapters.users import UsersAdapter

router = APIRouter(prefix="/api", tags=["auth"])


class LoginIn(BaseModel):
    username: str
    password: str


class AccountIn(BaseModel):
    username: str | None = None
    display_name: str | None = None
    email: str | None = None


def _me(user_id: int | None) -> dict:
    if not user_id:
        return {"logged_in": False, "user": None, "is_admin": False, "tier": None}
    repo = get_repo()
    user = UsersAdapter(repo).get(user_id)
    if not user:
        return {"logged_in": False, "user": None, "is_admin": False, "tier": None}
    tier = None
    ut = UserTiersAdapter(repo).get_by_user(user_id)
    if ut:
        t = TiersAdapter(repo).get(ut["tier_id"])
        tier = t["name"] if t else None
    return {"logged_in": True, "user": public_user(user), "is_admin": user.get("role") == "admin", "tier": tier}


@router.post("/auth/login")
def login(body: LoginIn, request: Request, response: Response):
    user = UsersAdapter(get_repo()).verify(body.username, body.password)
    if not user:
        raise HTTPException(status_code=401, detail="Invalid username or password.")
    request.app.state.sessions.save(response, {
        "logged_in": True, "user_id": user["id"], "username": user["username"],
    })
    return _me(user["id"])


@router.post("/auth/logout")
def logout(request: Request, response: Response):
    request.app.state.sessions.clear(response)
    return _me(None)


@router.get("/auth/me")
def me(session: dict = Depends(session_data)):
    return _me(session.get("user_id") if session.get("logged_in") else None)


@router.patch("/account")
def update_account(body: AccountIn, request: Request, response: Response,
                   user_id: int = Depends(current_user_id)):
    """Edit your own profile. Role is not editable here (admins change it in Control)."""
    data = {k: v.strip() for k, v in body.model_dump().items() if v and v.strip()}
    if not data:
        raise HTTPException(status_code=400, detail="nothing to update")
    users = UsersAdapter(get_repo())
    if "username" in data:
        other = users.get_by_username(data["username"])
        if other and other["id"] != user_id:
            raise HTTPException(status_code=409, detail="username already exists")
    user = users.update_profile(user_id, data)
    if not user:
        raise HTTPException(status_code=404, detail="not found")
    request.app.state.sessions.save(response, {
        "logged_in": True, "user_id": user["id"], "username": user["username"],
    })
    return _me(user_id)


@router.get("/tiers/public")
def public_tiers():
    """Pricing tiers for the landing page (no login needed)."""
    tiers = TiersAdapter(get_repo()).select(order_by="id ASC")
    return [{"id": t["id"], "name": t["name"], "month_rev": t.get("month_rev"), "year_rev": t.get("year_rev"),
             "metadata": t.get("metadata") or {}}
            for t in tiers if t["name"] != "Admin"]
