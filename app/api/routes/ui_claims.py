"""Claim registry UI (plan Phase 4 §2.3; ADR-016).

Claims are the only candidate facts the drafting agents may use. Import from a
pasted resume block (deterministic parse, `verified_by_user=false` until the
owner confirms), then verify/retire/dispute per claim. Hard-gated categories
(title/employer/date_range/degree) are badged — a draft sentence using one
without a claim reference is auto-rejected by QA (ARCH §9.3).
"""

import re
from typing import Annotated

from fastapi import APIRouter, Form, Request
from fastapi.responses import HTMLResponse, RedirectResponse
from sqlalchemy import select

from app.api.routes.ui import ACTOR, Db, render
from app.db.models import CandidateClaim, CandidateProfile, UserAccount
from app.domain import audit

router = APIRouter(tags=["ui-claims"])

HARD_GATED_TYPES = frozenset({"title", "employer", "date_range", "degree"})

_TYPE_HINTS: tuple[tuple[re.Pattern[str], str], ...] = (
    (
        re.compile(r"\b(intern(?:ship)?|engineer|manager|director|analyst|lead|head of)\b", re.I),
        "title",
    ),
    (
        re.compile(
            r"\b(graduated|degree|bachelor|master|phd|b\.?sc|m\.?sc|university|college)\b", re.I
        ),
        "degree",
    ),
    (re.compile(r"\b(20\d\d|19\d\d|present)\b"), "date_range"),
    (
        re.compile(
            r"\b(built|developed|led|created|shipped|designed|launched|implemented|automated)\b",
            re.I,
        ),
        "project",
    ),
)


def _redirect(path: str) -> RedirectResponse:
    return RedirectResponse(path, status_code=303)


def guess_claim_type(text: str) -> str:
    lowered = text.lower()
    for pattern, kind in _TYPE_HINTS:
        if pattern.search(lowered):
            return kind
    return "skill"


def parse_resume_block(block: str) -> list[tuple[str, str]]:
    """Deterministic line/section parser → [(claim_text, claim_type)]. Empty and
    header-ish lines are skipped. No LLM involved (works with AUTOMAIL_LLM=off)."""
    claims: list[tuple[str, str]] = []
    for raw in block.splitlines():
        line = raw.strip().lstrip("-*•·> ").strip()
        if not line or len(line) < 6:
            continue
        if line.endswith(":") and len(line) < 40:
            continue  # section header like "Experience:"
        if len(line.split()) < 3:
            continue  # bare section words like "Experience" / "Skills"
        claims.append((line, guess_claim_type(line)))
    return claims


@router.get("/ui/claims", response_class=HTMLResponse)
async def list_claims(request: Request, db: Db) -> HTMLResponse:
    claims = (
        (await db.execute(select(CandidateClaim).order_by(CandidateClaim.created_at.desc())))
        .scalars()
        .all()
    )
    return render(request, "claims.html", {"claims": claims, "error": None})


@router.post("/ui/claims/import")
async def import_claims(
    request: Request,
    db: Db,
    resume_block: Annotated[str, Form()],
) -> RedirectResponse:
    profile = await db.scalar(select(CandidateProfile).limit(1))
    if profile is None:
        user = await db.scalar(select(UserAccount).limit(1))
        if user is None:
            return _redirect("/ui/claims")
        profile = CandidateProfile(user_id=user.id, full_name=user.display_name, headline="")
        db.add(profile)
        await db.flush()
    parsed = parse_resume_block(resume_block)
    for text, kind in parsed:
        db.add(
            CandidateClaim(
                profile_id=profile.id,
                claim_text=text,
                claim_type=kind,
                hard_gated=kind in HARD_GATED_TYPES,
                source="resume_import",
                verified_by_user=False,
                status="active",
            )
        )
    await audit.record(
        db,
        actor=ACTOR,
        action="claims.imported",
        entity_type="candidate_claim",
        entity_id=profile.id,
        detail={"count": len(parsed), "source": "resume_import"},
    )
    await db.commit()
    return _redirect("/ui/claims")


@router.post("/ui/claims/{claim_id}/{action}")
async def claim_action(
    request: Request,
    db: Db,
    claim_id: str,
    action: str,
) -> RedirectResponse:
    from uuid import UUID

    try:
        cid = UUID(claim_id)
    except ValueError:
        return _redirect("/ui/claims")
    claim = await db.get(CandidateClaim, cid)
    if claim is None or action not in ("verify", "retire", "dispute", "reactivate"):
        return _redirect("/ui/claims")
    if action == "verify":
        claim.verified_by_user = True
        claim.status = "active"
    elif action == "retire":
        claim.status = "retired"
    elif action == "dispute":
        claim.status = "disputed"
    elif action == "reactivate":
        claim.status = "active"
    await audit.record(
        db,
        actor=ACTOR,
        action=f"claim.{action}d",
        entity_type="candidate_claim",
        entity_id=claim.id,
        detail={"claim_type": claim.claim_type},
    )
    await db.commit()
    return _redirect("/ui/claims")
