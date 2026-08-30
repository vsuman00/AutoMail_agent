"""Create and edit sender identities without weakening the Gmail send boundary."""

from __future__ import annotations

import uuid
from typing import Any

from cryptography.fernet import Fernet
from sqlalchemy import or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings
from app.core.crypto import decrypt_str, email_hash, encrypt_str
from app.db.models import ProviderConnection, SendingIdentity, UserAccount
from app.domain import audit
from app.domain.emails import EmailNormalizationError, normalize_email, syntax_ok
from app.services.tenancy import WorkspaceContext


class SendingIdentityError(RuntimeError):
    """Stable user-facing validation or conflict error."""


def _validated_email(raw: str) -> str:
    try:
        normalized = normalize_email(raw)
    except EmailNormalizationError as exc:
        raise SendingIdentityError("invalid_email") from exc
    if not syntax_ok(normalized):
        raise SendingIdentityError("invalid_email")
    return normalized.address


def _required(value: str, error: str, *, max_length: int) -> str:
    cleaned = value.strip()
    if not cleaned or len(cleaned) > max_length:
        raise SendingIdentityError(error)
    return cleaned


async def _gmail_account(db: AsyncSession) -> str | None:
    connection = await db.scalar(
        select(ProviderConnection).where(
            ProviderConnection.provider == "gmail",
            ProviderConnection.status == "valid",
        )
    )
    return connection.account_email if connection is not None else None


async def _health_for_email(db: AsyncSession, settings: Settings, email: str) -> str:
    if settings.provider_kind != "gmail":
        return "healthy"
    connected = await _gmail_account(db)
    if connected is None:
        return "auth_failed"
    try:
        return "healthy" if _validated_email(connected) == email else "auth_failed"
    except SendingIdentityError:
        return "auth_failed"


async def list_identities(
    db: AsyncSession,
    *,
    context: WorkspaceContext,
    fernet: Fernet,
    settings: Settings,
) -> list[dict[str, Any]]:
    rows = (
        await db.scalars(
            select(SendingIdentity)
            .where(
                or_(
                    SendingIdentity.workspace_id == context.workspace_id,
                    SendingIdentity.workspace_id.is_(None),
                )
            )
            .order_by(SendingIdentity.created_at, SendingIdentity.id)
        )
    ).all()
    connected = await _gmail_account(db) if settings.provider_kind == "gmail" else None
    result: list[dict[str, Any]] = []
    for identity in rows:
        email = decrypt_str(fernet, identity.email_enc)
        result.append(
            {
                "id": str(identity.id),
                "email": email,
                "display_name": identity.display_name,
                "physical_postal_address": decrypt_str(
                    fernet, identity.physical_postal_address_enc or ""
                ),
                "health": identity.health,
                "daily_cap_override": identity.daily_cap_override,
                "matches_connected_gmail": (
                    settings.provider_kind != "gmail"
                    or (connected is not None and email.casefold() == connected.casefold())
                ),
                "created_at": identity.created_at.isoformat() if identity.created_at else None,
            }
        )
    return result


async def create_identity(
    db: AsyncSession,
    *,
    context: WorkspaceContext,
    settings: Settings,
    fernet: Fernet,
    pepper: bytes,
    email: str,
    display_name: str,
    physical_postal_address: str,
) -> SendingIdentity:
    normalized = _validated_email(email)
    name = _required(display_name, "display_name_required", max_length=200)
    address = _required(
        physical_postal_address, "physical_postal_address_required", max_length=1000
    )
    hashed = email_hash(pepper, normalize_email(normalized).hash_input)
    if await db.scalar(select(SendingIdentity.id).where(SendingIdentity.email_hash == hashed)):
        raise SendingIdentityError("sending_identity_email_exists")

    user = await db.scalar(select(UserAccount).order_by(UserAccount.created_at).limit(1))
    if user is None:
        user = UserAccount(
            email_enc=encrypt_str(fernet, normalized),
            email_hash=hashed,
            display_name=name,
            role="owner",
        )
        db.add(user)
        await db.flush()

    identity = SendingIdentity(
        user_id=user.id,
        workspace_id=context.workspace_id,
        email_enc=encrypt_str(fernet, normalized),
        email_hash=hashed,
        display_name=name,
        physical_postal_address_enc=encrypt_str(fernet, address),
        health=await _health_for_email(db, settings, normalized),
    )
    db.add(identity)
    await db.flush()
    await audit.record(
        db,
        actor="user:owner",
        action="sending_identity.created",
        entity_type="sending_identity",
        entity_id=identity.id,
        detail={"health": identity.health},
    )
    await db.commit()
    return identity


async def update_identity(
    db: AsyncSession,
    *,
    identity_id: uuid.UUID,
    context: WorkspaceContext,
    settings: Settings,
    fernet: Fernet,
    pepper: bytes,
    email: str,
    display_name: str,
    physical_postal_address: str,
) -> SendingIdentity:
    identity = await db.scalar(
        select(SendingIdentity).where(
            SendingIdentity.id == identity_id,
            or_(
                SendingIdentity.workspace_id == context.workspace_id,
                SendingIdentity.workspace_id.is_(None),
            ),
        )
    )
    if identity is None:
        raise SendingIdentityError("sending_identity_not_found")
    normalized = _validated_email(email)
    name = _required(display_name, "display_name_required", max_length=200)
    address = _required(
        physical_postal_address, "physical_postal_address_required", max_length=1000
    )
    hashed = email_hash(pepper, normalize_email(normalized).hash_input)
    duplicate = await db.scalar(
        select(SendingIdentity.id).where(
            SendingIdentity.email_hash == hashed,
            SendingIdentity.id != identity.id,
        )
    )
    if duplicate is not None:
        raise SendingIdentityError("sending_identity_email_exists")

    old_hash = identity.email_hash
    identity.workspace_id = context.workspace_id
    identity.email_enc = encrypt_str(fernet, normalized)
    identity.email_hash = hashed
    identity.display_name = name
    identity.physical_postal_address_enc = encrypt_str(fernet, address)
    provider_health = await _health_for_email(db, settings, normalized)
    if identity.health not in {"halted", "rate_limited"}:
        identity.health = provider_health

    user = await db.get(UserAccount, identity.user_id)
    if user is not None and user.email_hash == old_hash:
        user.email_enc = encrypt_str(fernet, normalized)
        user.email_hash = hashed
        user.display_name = name

    await audit.record(
        db,
        actor="user:owner",
        action="sending_identity.updated",
        entity_type="sending_identity",
        entity_id=identity.id,
        detail={"email_changed": old_hash != hashed, "health": identity.health},
    )
    await db.commit()
    return identity


async def reconcile_gmail_identity_health(
    db: AsyncSession, account_email: str, *, fernet: Fernet
) -> None:
    """Only the verified Gmail account is sendable; preserve manual/rate-limit halts."""
    try:
        connected = _validated_email(account_email)
    except SendingIdentityError:
        return
    rows = (await db.scalars(select(SendingIdentity))).all()
    for identity in rows:
        if identity.health not in {"healthy", "auth_failed"}:
            continue
        sender = decrypt_str(fernet, identity.email_enc)
        identity.health = "healthy" if sender.casefold() == connected.casefold() else "auth_failed"
