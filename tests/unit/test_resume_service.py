import pytest

from app.db.models import ResumeAsset
from app.services.resume_service import (
    ResumeError,
    ScanResult,
    apply_scan_result,
    validate_pdf,
)

PDF = b"%PDF-1.7\n1 0 obj\n<<>>\nendobj\n%%EOF"


def test_pdf_validation_requires_real_bounded_pdf() -> None:
    validate_pdf(
        filename="resume.pdf",
        content=PDF,
        content_type="application/pdf",
        max_bytes=1024,
    )

    with pytest.raises(ResumeError, match="invalid_pdf"):
        validate_pdf(
            filename="resume.pdf",
            content=b"not a pdf",
            content_type="application/pdf",
            max_bytes=1024,
        )


def test_pdf_validation_rejects_mismatch_and_size() -> None:
    with pytest.raises(ResumeError, match="content_type_mismatch"):
        validate_pdf(
            filename="resume.pdf",
            content=PDF,
            content_type="text/plain",
            max_bytes=1024,
        )
    with pytest.raises(ResumeError, match="file_too_large"):
        validate_pdf(
            filename="resume.pdf",
            content=PDF,
            content_type="application/pdf",
            max_bytes=4,
        )


def test_upload_scan_result_is_required_and_bound_to_the_asset_hash() -> None:
    asset = ResumeAsset(sha256="a" * 64, scan_status="pending")

    with pytest.raises(ResumeError, match="scan_metadata_required"):
        apply_scan_result(
            asset,
            ScanResult(
                outcome="clean",
                content_sha256="a" * 64,
                scanner_name="",
                scanner_version="1.0",
                policy_version="pdf-v1",
            ),
        )

    with pytest.raises(ResumeError, match="scan_hash_mismatch"):
        apply_scan_result(
            asset,
            ScanResult(
                outcome="clean",
                content_sha256="b" * 64,
                scanner_name="clamav",
                scanner_version="1.0",
                policy_version="pdf-v1",
            ),
        )


@pytest.mark.parametrize("outcome", ["infected", "scanner_error", "scanner_unavailable"])
def test_non_clean_scan_outcomes_never_become_reviewable(outcome: str) -> None:
    asset = ResumeAsset(sha256="a" * 64, scan_status="pending")

    apply_scan_result(
        asset,
        ScanResult(
            outcome=outcome,
            content_sha256="a" * 64,
            scanner_name="scanner",
            scanner_version="1.0",
            policy_version="pdf-v1",
        ),
    )

    assert asset.scan_status == outcome
