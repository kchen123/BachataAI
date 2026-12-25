"""Serve the built React app (frontend/dist) at the site root, with client-side routing fallback.

Registered after every API router, so it only sees paths no router matched. /api/* paths
never fall back to the app: an unknown API path is a JSON 404, not an HTML page.
"""
from pathlib import Path

from fastapi import APIRouter, HTTPException
from fastapi.responses import FileResponse

DIST = Path(__file__).resolve().parent.parent / "frontend" / "dist"


def build_router(dist: Path = DIST) -> APIRouter:
    router = APIRouter(include_in_schema=False)
    root = dist.resolve()

    @router.get("/{path:path}")
    def app_files(path: str):
        if path == "api" or path.startswith("api/"):
            raise HTTPException(404)
        if not (root / "index.html").is_file():
            raise HTTPException(503, "Frontend not built: run `npm run build` in frontend/")
        target = (root / path).resolve()
        if path and target.is_file() and target.is_relative_to(root):
            # Hashed bundles never change; index.html must always be fresh
            cache = "public, max-age=31536000, immutable" if path.startswith("assets/") else "no-cache"
            return FileResponse(target, headers={"Cache-Control": cache})
        if path.startswith("assets/"):
            raise HTTPException(404)
        return FileResponse(root / "index.html", headers={"Cache-Control": "no-cache"})

    return router
