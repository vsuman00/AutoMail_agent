"""Backup archive helpers (Phase 6; ARCH §23). No DB needed."""

from datetime import UTC, datetime
from pathlib import Path

import pytest
from cryptography.fernet import Fernet

from app.core.backup import (
    BackupError,
    archive_name,
    decrypt_file,
    encrypt_file,
    latest_archive,
    list_archives,
    prune_archives,
    verify_archive,
)


@pytest.fixture
def fernet() -> Fernet:
    return Fernet(Fernet.generate_key())


def test_archive_name_is_sortable_and_utc() -> None:
    name = archive_name(datetime(2026, 8, 18, 3, 4, 5, tzinfo=UTC))
    assert name == "automail-20260818T030405Z.sql.gz.enc"
    later = archive_name(datetime(2026, 8, 18, 3, 4, 6, tzinfo=UTC))
    assert sorted([later, name]) == [name, later]  # lexical order == chronological


def test_encrypt_decrypt_round_trip(tmp_path: Path, fernet: Fernet) -> None:
    source = tmp_path / "dump.sql.gz"
    source.write_bytes(b"-- pg_dump payload with recruiter@acme.com")
    archive = encrypt_file(fernet, source, tmp_path / "backups" / archive_name(datetime.now(UTC)))

    # The archive must not contain the plaintext PII.
    assert b"recruiter@acme.com" not in archive.read_bytes()
    assert archive.stat().st_mode & 0o077 == 0  # operator-only

    restored = decrypt_file(fernet, archive, tmp_path / "restored.sql.gz")
    assert restored.read_bytes() == source.read_bytes()


def test_verify_archive_detects_wrong_key_and_tampering(tmp_path: Path, fernet: Fernet) -> None:
    source = tmp_path / "dump.sql.gz"
    source.write_bytes(b"payload")
    archive = encrypt_file(fernet, source, tmp_path / "a.sql.gz.enc")
    assert verify_archive(fernet, archive) == len(b"payload")

    other = Fernet(Fernet.generate_key())
    with pytest.raises(BackupError, match="not restorable"):
        verify_archive(other, archive)

    archive.write_bytes(archive.read_bytes()[:-4] + b"XXXX")  # tamper
    with pytest.raises(BackupError):
        verify_archive(fernet, archive)


def test_prune_keeps_newest_and_refuses_zero(tmp_path: Path, fernet: Fernet) -> None:
    stamps = [datetime(2026, 8, day, 3, 0, 0, tzinfo=UTC) for day in (14, 15, 16, 17, 18)]
    for stamp in stamps:
        (tmp_path / archive_name(stamp)).write_bytes(b"x")
    (tmp_path / "unrelated.txt").write_bytes(b"keep me")

    assert len(list_archives(tmp_path)) == 5
    assert latest_archive(tmp_path) is not None
    assert latest_archive(tmp_path).name == archive_name(stamps[-1])  # type: ignore[union-attr]

    removed = prune_archives(tmp_path, keep=2)
    assert len(removed) == 3
    remaining = [p.name for p in list_archives(tmp_path)]
    assert remaining == [archive_name(stamps[4]), archive_name(stamps[3])]
    assert (tmp_path / "unrelated.txt").exists()  # non-archives untouched

    with pytest.raises(BackupError, match="refusing to delete"):
        prune_archives(tmp_path, keep=0)


def test_list_archives_on_missing_directory(tmp_path: Path) -> None:
    assert list_archives(tmp_path / "nope") == []
    assert latest_archive(tmp_path / "nope") is None
