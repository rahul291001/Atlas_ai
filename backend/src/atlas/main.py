"""FastAPI application factory."""

from __future__ import annotations

import logging
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from starlette.middleware.trustedhost import TrustedHostMiddleware

from atlas import __version__
from atlas.config import PROJECT_ROOT, Settings, get_settings

log = logging.getLogger("atlas")
CLIENT_HEADER = "x-atlas-client"
CLIENT_VALUE = "atlas-web"
SAFE_METHODS = {"GET", "HEAD", "OPTIONS"}


def bootstrap(settings: Settings, *, start_worker: bool = True) -> None:
    """Everything needed before serving: dirs, DB + migrations, registries, worker."""
    from atlas import jobs, modules, tools
    from atlas.db import init_engine, session_factory
    from atlas.migrate import upgrade
    from atlas.services import scheduler

    settings.ensure_dirs()
    from atlas.services import notify

    notify.DESKTOP_ENABLED = notify.DESKTOP_ENABLED and settings.desktop_notifications
    init_engine(settings.db_url)
    upgrade(settings.db_url)
    tools.load_all()
    modules.load_all()
    jobs.load_all()
    with session_factory()() as s:
        scheduler.ensure_jobs(s)
        _apply_saved_preferences(s)
    if start_worker and settings.worker_enabled:
        w = scheduler.Worker(settings)
        scheduler.set_worker(w)
        w.start()


def _apply_saved_preferences(session) -> None:
    from atlas import llm
    from atlas.services.memory import get_value

    model = get_value(session, "preference", "llm_model")
    if model:
        llm.set_model(model)


def create_app(settings: Settings | None = None, *, start_worker: bool = True) -> FastAPI:
    settings = settings or get_settings()
    # The UI is served by this same server, so its own origin is always allowed.
    for host in ("127.0.0.1", "localhost"):
        own = f"http://{host}:{settings.port}"
        if own not in settings.cors_origins:
            settings.cors_origins.append(own)

    @asynccontextmanager
    async def lifespan(_app: FastAPI):
        bootstrap(settings, start_worker=start_worker)
        yield
        from atlas.services import scheduler

        w = scheduler.get_worker()
        if w:
            w.stop()
            scheduler.set_worker(None)

    app = FastAPI(title="ATLAS", version=__version__, lifespan=lifespan,
                  docs_url="/api/docs", openapi_url="/api/openapi.json", redoc_url=None)

    app.add_middleware(TrustedHostMiddleware, allowed_hosts=settings.allowed_hosts)
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins,
        allow_methods=["GET", "POST", "PATCH", "PUT", "DELETE"],
        allow_headers=["content-type", CLIENT_HEADER],
    )

    @app.middleware("http")
    async def guard(request: Request, call_next):
        # CSRF / drive-by protection: any page in the browser can *send* requests to
        # localhost, but only our client sets this header, and CORS blocks other
        # origins from setting it.
        if request.url.path.startswith("/api/") and request.method not in SAFE_METHODS:
            origin = request.headers.get("origin")
            if request.headers.get(CLIENT_HEADER) != CLIENT_VALUE or (origin and origin not in settings.cors_origins):
                return JSONResponse({"detail": "request blocked: missing client header or foreign origin"}, 403)
        response = await call_next(request)
        response.headers.setdefault("X-Content-Type-Options", "nosniff")
        response.headers.setdefault("X-Frame-Options", "DENY")
        response.headers.setdefault("Referrer-Policy", "no-referrer")
        return response

    @app.exception_handler(Exception)
    async def unhandled(_request: Request, exc: Exception):
        log.exception("unhandled error")
        return JSONResponse({"detail": f"Internal error ({type(exc).__name__}). Details are in the server log."}, 500)

    from atlas.api import activity, approvals, assistant, memory, system, tasks
    from atlas.modules import routers as module_routers

    for r in (system.router, tasks.router, approvals.router, activity.router, assistant.router, memory.router,
              *module_routers()):
        app.include_router(r)

    _mount_frontend(app)
    return app


def _mount_frontend(app: FastAPI) -> None:
    dist = PROJECT_ROOT / "frontend" / "dist"
    if not (dist / "index.html").exists():
        return
    app.mount("/assets", StaticFiles(directory=dist / "assets"), name="assets")

    @app.get("/{path:path}", include_in_schema=False)
    async def spa(path: str):
        if path.startswith("api/"):
            return JSONResponse({"detail": "not found"}, 404)
        candidate = (dist / path).resolve()
        if path and candidate.is_file() and Path(dist.resolve()) in candidate.parents:
            return FileResponse(candidate)
        return FileResponse(dist / "index.html")
