"""AutoMail control-plane application factory."""

from fastapi import FastAPI

from app import __version__
from app.api.routes import health
from app.core.clock import SystemClock
from app.core.config import Settings, get_settings
from app.core.logging import configure_logging


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or get_settings()
    # D23: dev/staging can never reach real recipients — refuse to boot on violation.
    settings.assert_environment_rules()
    configure_logging(settings.log_level)

    app = FastAPI(title="AutoMail", version=__version__)
    app.state.settings = settings
    app.state.clock = SystemClock()
    app.include_router(health.router, prefix="/api")
    return app


app = create_app()
