"""BachataAI ASGI entry point.

FastAPI serves the JSON API under /api/* and the built React app (frontend/dist) at the
root for every other path.

Run: uvicorn backend.main:app
"""
from collections.abc import Iterable
from contextlib import asynccontextmanager

from fastapi import APIRouter, Depends, FastAPI
from fastapi.encoders import jsonable_encoder
from fastapi.exceptions import RequestValidationError
from fastapi.openapi.docs import get_swagger_ui_html
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException

from backend.deps import RequestRepoMiddleware, SameOriginWritesMiddleware, require_login
from backend.routers import (
    academy, admin, analysis, arena, auth, coach, knowledge, media, movement, musicality, poc, progress, pulse,
    repertoire, studio, testing_lab, todo, videos,
)
from backend.session import SessionCodec
from backend.spa import build_router as spa_router


@asynccontextmanager
async def lifespan(_app: FastAPI):
    from core.startup import run_migrations, seed_admin
    run_migrations()
    seed_admin()
    yield


def create_app(run_startup: bool = True, override_routers: Iterable[APIRouter] = ()) -> FastAPI:
    """override_routers are matched before every other route (used by the local founder build,
    core/local_lab, to swap cloud-only endpoints for local ones). Production passes none."""
    # API docs sit behind the login like everything else
    app = FastAPI(title="BachataAI", docs_url=None, redoc_url=None, openapi_url=None,
                  lifespan=lifespan if run_startup else None)
    app.state.sessions = SessionCodec()

    app.add_middleware(RequestRepoMiddleware)
    app.add_middleware(SameOriginWritesMiddleware)

    # Errors are {"error": message} (the shape the app has always used); "detail" is kept for FastAPI clients.
    @app.exception_handler(StarletteHTTPException)
    async def http_error(_request, exc: StarletteHTTPException):
        msg = exc.detail if isinstance(exc.detail, str) else "error"
        return JSONResponse({"error": msg, "detail": exc.detail}, status_code=exc.status_code,
                            headers=getattr(exc, "headers", None))

    @app.exception_handler(RequestValidationError)
    async def validation_error(_request, exc: RequestValidationError):
        first = exc.errors()[0] if exc.errors() else {}
        field = ".".join(str(p) for p in first.get("loc", [])[1:]) or "request"
        return JSONResponse({"error": f"invalid {field}: {first.get('msg', 'bad value')}", "detail": jsonable_encoder(exc.errors())},
                            status_code=400)

    @app.get("/api/health", include_in_schema=False)
    def health():
        return {"ok": True}

    @app.get("/api/openapi.json", include_in_schema=False, dependencies=[Depends(require_login)])
    def openapi():
        return app.openapi()

    @app.get("/api/docs", include_in_schema=False, dependencies=[Depends(require_login)])
    def docs():
        return get_swagger_ui_html(openapi_url="/api/openapi.json", title="BachataAI API")

    for extra in override_routers:
        app.include_router(extra)
    app.include_router(auth.router)
    app.include_router(videos.router)
    app.include_router(analysis.router)
    app.include_router(admin.router)
    app.include_router(poc.router)
    app.include_router(media.router)
    for feature in (studio, movement, testing_lab, musicality, knowledge, coach, repertoire, arena, pulse, progress,
                    academy, todo):
        app.include_router(feature.router)
    # Unknown /media/* paths (e.g. an encoded "../") are a 404, never the React app
    @app.get("/media/{path:path}", include_in_schema=False)
    def media_not_found(path: str):
        raise StarletteHTTPException(404, "not found")

    # Must stay last: the React app answers every path the routers above don't
    app.include_router(spa_router())
    return app


app = create_app()
