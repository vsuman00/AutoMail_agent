"""Meta endpoints: liveness for the control plane."""

from fastapi import APIRouter, Request

router = APIRouter(tags=["meta"])


@router.get("/healthz")
async def healthz(request: Request) -> dict[str, str]:
    settings = request.app.state.settings
    clock = request.app.state.clock
    return {
        "status": "ok",
        "env": settings.env,
        "version": request.app.version,
        "llm_mode": settings.llm_mode,
        "now": clock.now().isoformat(),
    }
