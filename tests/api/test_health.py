from httpx import AsyncClient


async def test_healthz(client: AsyncClient) -> None:
    resp = await client.get("/api/healthz")
    assert resp.status_code == 200
    body = resp.json()
    assert body["status"] == "ok"
    assert body["env"] == "dev"
    assert body["llm_mode"] == "off"
    assert body["version"]
    assert "now" in body
