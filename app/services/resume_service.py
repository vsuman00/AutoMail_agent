"""Reviewed PDF asset storage (T12): bounded, encrypted and hash-bound."""

import base64
import hashlib
import uuid

from cryptography.fernet import Fernet
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.crypto import decrypt_str, encrypt_str
from app.db.models import ResumeAsset, ResumeVersion

PDF_CONTENT_TYPES = frozenset({"application/pdf", "application/octet-stream", ""})


class ResumeError(ValueError):
    """Stable user-facing resume asset error."""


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
        scan_status="clean",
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
    return version, asset, content
