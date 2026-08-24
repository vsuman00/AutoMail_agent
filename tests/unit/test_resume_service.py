import pytest

from app.services.resume_service import ResumeError, validate_pdf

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
