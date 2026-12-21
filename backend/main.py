"""BachataAI ASGI entry point.

FastAPI serves the JSON API under /api/* and the built React app (frontend/dist) at the
root for every other path.

Run: uvicorn backend.main:app
"""
from contextlib import asynccontextmanager

from fastapi import Depends, FastAPI
from fastapi.openapi.docs import get_swagger_ui_html

from backend.deps import RequestRepoMiddleware, SameOriginWritesMiddleware, require_login
from backend.routers import admin, analysis, auth, poc, videos
from backend.session import SessionCodec
from backend.spa import build_router as spa_router


@asynccontextmanager
async def lifespan(_app: FastAPI):
    from core.startup import run_migrations, seed_admin
    run_migrations()
    seed_admin()
    yield


def create_app(run_startup: bool = True) -> FastAPI:
    # API docs sit behind the login like everything else
    app = FastAPI(title="BachataAI", docs_url=None, redoc_url=None, openapi_url=None,
                  lifespan=lifespan if run_startup else None)
    app.state.sessions = SessionCodec()

    app.add_middleware(RequestRepoMiddleware)
    app.add_middleware(SameOriginWritesMiddleware)

    @app.get("/api/health", include_in_schema=False)
    def health():
        return {"ok": True}

    @app.get("/api/openapi.json", include_in_schema=False, dependencies=[Depends(require_login)])
    def openapi():
        return app.openapi()

    @app.get("/api/docs", include_in_schema=False, dependencies=[Depends(require_login)])
    def docs():
        return get_swagger_ui_html(openapi_url="/api/openapi.json", title="BachataAI API")

    app.include_router(auth.router)
    app.include_router(videos.router)
    app.include_router(analysis.router)
    app.include_router(admin.router)
    app.include_router(poc.router)
    # Must stay last: the React app answers every path the routers above don't
    app.include_router(spa_router())
    return app


app = create_app()
