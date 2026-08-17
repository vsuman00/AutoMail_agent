"""AutoMail control-plane application factory."""

from collections.abc import Awaitable, Callable

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse, Response
from fastapi.templating import Jinja2Templates

from app import __version__
from app.api.routes import health, ui, ui_campaigns, ui_claims, ui_drafts
from app.core.clock import SystemClock
from app.core.config import Settings, get_settings
from app.core.logging import configure_logging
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

    app.include_router(health.router, prefix="/api")
    app.include_router(ui.router)
    app.include_router(ui_campaigns.router)
    app.include_router(ui_drafts.router)
    app.include_router(ui_claims.router)

    @app.middleware("http")
    async def token_auth(
        request: Request, call_next: Callable[[Request], Awaitable[Response]]
    ) -> Response:
        # Local single-user token (ARCH §22). Empty in dev = open localhost.
        token = settings.api_token
        if token and request.url.path != "/api/healthz":
            if request.headers.get("x-automail-token") != token:
                return JSONResponse({"detail": "unauthorized"}, status_code=401)
        return await call_next(request)

    return app


app = create_app()
