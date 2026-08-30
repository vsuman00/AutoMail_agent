"""Reviewed PDF asset storage (T12): bounded, encrypted and hash-bound."""

import base64
import hashlib
import uuid
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Literal

from cryptography.fernet import Fernet
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.crypto import decrypt_str, encrypt_str
from app.db.models import ResumeAsset, ResumeVersion

PDF_CONTENT_TYPES = frozenset({"application/pdf", "application/octet-stream", ""})
ScanOutcome = Literal["clean", "infected", "scanner_error", "scanner_unavailable"]


class ResumeError(ValueError):
    """Stable user-facing resume asset error."""


@dataclass(frozen=True)
class ScanResult:
    """A scanner attestation for the exact encrypted asset payload."""

    outcome: ScanOutcome
    content_sha256: str
    scanner_name: str
    scanner_version: str
    policy_version: str
    detail: str = ""


def apply_scan_result(asset: ResumeAsset, result: ScanResult) -> ResumeAsset:
    """Apply a scanner result without ever treating format validation as a scan."""
    if result.content_sha256 != asset.sha256:
        raise ResumeError("scan_hash_mismatch")
    if not all(
        value.strip()
        for value in (result.scanner_name, result.scanner_version, result.policy_version)
    ):
        raise ResumeError("scan_metadata_required")

    asset.scan_status = result.outcome
    asset.scan_sha256 = result.content_sha256
    asset.scanner_name = result.scanner_name.strip()[:100]
    asset.scanner_version = result.scanner_version.strip()[:100]
    asset.scan_policy_version = result.policy_version.strip()[:100]
    asset.scan_detail = result.detail.strip()[:500] or None
    asset.scanned_at = datetime.now(UTC)
    return asset


async def record_scan_result(
    session: AsyncSession, *, asset_id: uuid.UUID, result: ScanResult
) -> ResumeAsset:
    """Persist an attestation supplied by the configured scanner adapter."""
    asset = await session.get(ResumeAsset, asset_id)
    if asset is None:
        raise ResumeError("resume_asset_not_found")
    apply_scan_result(asset, result)
    await session.flush()
    return asset


def _has_current_clean_scan(asset: ResumeAsset) -> bool:
    return (
        asset.scan_status == "clean"
        and asset.scan_sha256 == asset.sha256
        and bool(asset.scanner_name and asset.scanner_version and asset.scan_policy_version)
    )


def validate_pdf(
    *, filename: str, content: bytes, content_type: str | None, max_bytes: int
) -> None:
    name = (filename or "").strip()
    declared = (content_type or "").split(";", 1)[0].strip().lower()
    if not name.lower().endswith(".pdf"):
        raise ResumeError("unsupported_resume_extension")
    if "/" in name or "\\" in name or "\x00" in name:
        raise ResumeError("unsafe_resume_filename")
    if declared not in PDF_CONTENT_TYPES:
        raise ResumeError("resume_content_type_mismatch")
    if not content:
        raise ResumeError("empty_resume")
    if len(content) > max_bytes:
        raise ResumeError("resume_file_too_large")
    if not content.startswith(b"%PDF-") or b"%%EOF" not in content[-1024:]:
        raise ResumeError("invalid_pdf")


def _encrypt_bytes(fernet: Fernet, content: bytes) -> str:
    return encrypt_str(fernet, base64.b64encode(content).decode("ascii"))


def decrypt_resume_bytes(fernet: Fernet, asset: ResumeAsset) -> bytes:
    if not asset.blob_enc:
        raise ResumeError("resume_bytes_missing")
    try:
        return base64.b64decode(decrypt_str(fernet, asset.blob_enc), validate=True)
    except Exception as exc:
        raise ResumeError("resume_bytes_unreadable") from exc


async def upload_resume(
    session: AsyncSession,
    *,
    user_id: uuid.UUID,
    filename: str,
    content: bytes,
    content_type: str | None,
    label: str,
    max_bytes: int,
    fernet: Fernet,
) -> ResumeVersion:
    validate_pdf(filename=filename, content=content, content_type=content_type, max_bytes=max_bytes)
    digest = hashlib.sha256(content).hexdigest()
    asset = ResumeAsset(
        user_id=user_id,
        storage_path=f"resume/{uuid.uuid4()}.pdf",
        blob_enc=_encrypt_bytes(fernet, content),
        mime_type="application/pdf",
        size_bytes=len(content),
        scan_status="pending",
        sha256=digest,
    )
    session.add(asset)
    await session.flush()
    version = ResumeVersion(asset_id=asset.id, label=label.strip()[:200] or filename)
    session.add(version)
    await session.flush()
    return version


async def approve_resume(
    session: AsyncSession, *, version: ResumeVersion, fernet: Fernet
) -> ResumeVersion:
    asset = await session.get(ResumeAsset, version.asset_id)
    if asset is None or asset.scan_status != "clean":
        raise ResumeError("resume_not_clean")
    content = decrypt_resume_bytes(fernet, asset)
    if hashlib.sha256(content).hexdigest() != asset.sha256:
        raise ResumeError("resume_hash_mismatch")
    if not _has_current_clean_scan(asset):
        raise ResumeError("resume_not_clean")
    version.is_approved = True
    return version


async def verify_reviewed_resume(
    session: AsyncSession, *, version_id: uuid.UUID, fernet: Fernet
) -> tuple[ResumeVersion, ResumeAsset, bytes]:
    version = await session.get(ResumeVersion, version_id)
    asset = await session.get(ResumeAsset, version.asset_id) if version else None
    if version is None or asset is None or not version.is_approved:
        raise ResumeError("resume_not_reviewed")
    if asset.scan_status != "clean":
        raise ResumeError("resume_not_clean")
    content = decrypt_resume_bytes(fernet, asset)
    if hashlib.sha256(content).hexdigest() != asset.sha256:
        raise ResumeError("resume_hash_mismatch")
    if not _has_current_clean_scan(asset):
        raise ResumeError("resume_not_clean")
    return version, asset, content
