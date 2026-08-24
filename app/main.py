"""AutoMail control-plane application factory."""

from collections.abc import Awaitable, Callable

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse, Response
from fastapi.templating import Jinja2Templates

from app import __version__
from app.api.routes import (
    api_v1,
    api_v1_campaigns,
    api_v1_controls,
    api_v1_operations,
    api_v1_ops,
    api_v1_settings,
    api_v1_sync,
    health,
    ui,
    ui_campaigns,
    ui_claims,
    ui_drafts,
    ui_ops,
    ui_settings,
    ui_sync,
)
from app.core.clock import SystemClock
from app.core.config import Settings, get_settings
from app.core.logging import configure_logging
from app.core.security import extract_token, requires_auth, resolve_api_token, token_matches
from app.db.session import make_engine, make_session_factory


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or get_settings()
    # D23: dev/staging can never reach real recipients — refuse to boot on violation.
    settings.assert_environment_rules()
    configure_logging(settings.log_level)

    app = FastAPI(title="AutoMail", version=__version__)
    app.state.settings = settings
    app.state.clock = SystemClock()
    app.state.engine = make_engine(settings)
    app.state.session_factory = make_session_factory(app.state.engine)
    app.state.templates = Jinja2Templates(directory="app/ui/templates")
    # Resolved once at boot: Keychain-preferred API token (ARCH §22).
    app.state.api_token = resolve_api_token(settings)

    app.include_router(health.router, prefix="/api")
    app.include_router(ui.router)
    app.include_router(ui_campaigns.router)
    app.include_router(ui_drafts.router)
    app.include_router(ui_claims.router)
    app.include_router(ui_sync.router)
    app.include_router(ui_ops.router)
    app.include_router(ui_settings.router)
    # JSON API for the Next.js control-plane UI (web/) — same services, JSON in/out.
    app.include_router(api_v1.router, prefix="/api/v1")
    app.include_router(api_v1_campaigns.router, prefix="/api/v1")
    app.include_router(api_v1_sync.router, prefix="/api/v1")
    app.include_router(api_v1_controls.router, prefix="/api/v1")
    app.include_router(api_v1_ops.router, prefix="/api/v1")
    app.include_router(api_v1_settings.router, prefix="/api/v1")
    # Durable operation resources (Phase 3): workspace-scoped async work.
    app.include_router(api_v1_operations.router, prefix="/api/v1")

    @app.middleware("http")
    async def token_auth(
        request: Request, call_next: Callable[[Request], Awaitable[Response]]
    ) -> Response:
        """Single local user, one token (ARCH §22). The token comes from the
        Keychain when present (env fallback for CI/containers). Every route except
        liveness requires it; dev with no token configured stays open on localhost.
        """
        token: str = app.state.api_token
        if token and requires_auth(request.url.path):
            if not token_matches(token, extract_token(request.headers)):
                return JSONResponse({"detail": "unauthorized"}, status_code=401)
        return await call_next(request)

    if settings.env == "dev" and settings.auto_drain_jobs:

        @app.middleware("http")
        async def dev_drain_jobs(
            request: Request, call_next: Callable[[Request], Awaitable[Response]]
        ) -> Response:
            """Dev-only: after every mutating request, drain all queued jobs
            inline so you never need a separate worker process. Sheet syncs,
            draft QA, sends, retention — everything runs before the response
            (or redirect) reaches the browser."""
            response = await call_next(request)
            if request.method in ("POST", "PUT", "PATCH", "DELETE"):
                from app.workers.dev_runner import drain_jobs

                await drain_jobs(
                    app.state.session_factory,
                    app.state.settings,
                    clock=app.state.clock,
                )
            return response

    return app


app = create_app()
