"""Shared FastAPI dependencies and middleware: login, admin check, DB connection per request, CSRF."""
from urllib.parse import urlparse

from fastapi import Depends, HTTPException, Request
from starlette.responses import PlainTextResponse

from core.adapters.repository import _request_repo, get_repo
from core.adapters.users import UsersAdapter


def session_data(request: Request) -> dict:
    return request.app.state.sessions.load(request)


def require_login(session: dict = Depends(session_data)) -> dict:
    if not session.get("logged_in") or not session.get("user_id"):
        raise HTTPException(status_code=401, detail="unauthorized")
    return session


def current_user_id(session: dict = Depends(require_login)) -> int:
    return int(session["user_id"])


def require_admin(user_id: int = Depends(current_user_id)) -> int:
    """The logged-in user's id, if that user is an admin; 403 otherwise."""
    user = UsersAdapter(get_repo()).get(user_id)
    if not user or user.get("role") != "admin":
        raise HTTPException(status_code=403, detail="forbidden")
    return user_id


class RequestRepoMiddleware:
    """Gives each request one lazily opened Repository and closes it at the end."""

    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            return await self.app(scope, receive, send)
        slot: list = []
        token = _request_repo.set(slot)
        try:
            await self.app(scope, receive, send)
        finally:
            _request_repo.reset(token)
            for r in slot:
                r.close()


class SameOriginWritesMiddleware:
    """CSRF guard: state-changing browser requests must come from this site."""

    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] == "http" and scope["method"] not in ("GET", "HEAD", "OPTIONS"):
            headers = {k.decode("latin-1"): v.decode("latin-1") for k, v in scope["headers"]}
            src = headers.get("origin") or headers.get("referer")
            if src and urlparse(src).netloc != headers.get("host", ""):
                return await PlainTextResponse("Cross-site request blocked", 403)(scope, receive, send)
        await self.app(scope, receive, send)
