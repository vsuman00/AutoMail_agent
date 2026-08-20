"""API smoke-test fixtures: a real app on an ASGI client."""

import pytest
from httpx import ASGITransport, AsyncClient

from app.core.config import Settings


@pytest.fixture
async def client() -> AsyncClient:
    from app.main import create_app

    app = create_app(Settings(env="dev", llm_mode="off"))
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as c:
        yield c
