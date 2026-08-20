"""Encrypted local backups (ARCH §23; criterion 12; ADR-017 zero-cost).

`pg_dump | gzip` is encrypted with the Fernet master key (macOS Keychain, env
fallback non-prod only — the same key custody as field encryption, ARCH §22), so a
stolen archive is useless without the Keychain. Archives are plain files under
`data/backups/`; retention prunes the oldest.

CLI (used by scripts/backup.sh and scripts/restore_drill.py):

    python -m app.core.backup encrypt <plaintext> <archive>
    python -m app.core.backup decrypt <archive> <plaintext>
    python -m app.core.backup prune <directory> --keep 14
    python -m app.core.backup verify <archive>
"""

import argparse
import sys
from datetime import datetime
from pathlib import Path

from cryptography.fernet import Fernet, InvalidToken

from app.core.crypto import get_fernet

ARCHIVE_SUFFIX = ".sql.gz.enc"
ARCHIVE_PREFIX = "automail-"
DEFAULT_KEEP = 14


class BackupError(RuntimeError):
    pass


def archive_name(now: datetime) -> str:
    """UTC, sortable, collision-free per second."""
    return f"{ARCHIVE_PREFIX}{now.strftime('%Y%m%dT%H%M%SZ')}{ARCHIVE_SUFFIX}"


def encrypt_file(fernet: Fernet, source: Path, target: Path) -> Path:
    """Encrypt `source` into `target`. Local single-user dumps are small enough to
    encrypt in one shot; Fernet has no streaming mode."""
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_bytes(fernet.encrypt(source.read_bytes()))
    target.chmod(0o600)  # operator-only: the archive holds every contact
    return target


def decrypt_file(fernet: Fernet, source: Path, target: Path) -> Path:
    try:
        plaintext = fernet.decrypt(source.read_bytes())
    except InvalidToken as exc:  # wrong key or tampered archive — never guess
        raise BackupError(f"cannot decrypt {source.name}: wrong master key or corrupt") from exc
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_bytes(plaintext)
    target.chmod(0o600)
    return target


def verify_archive(fernet: Fernet, source: Path) -> int:
    """Decrypt in memory only — proves the archive is restorable without writing
    plaintext to disk. Returns the plaintext size in bytes."""
    try:
        return len(fernet.decrypt(source.read_bytes()))
    except InvalidToken as exc:
        raise BackupError(f"archive not restorable: {source.name}") from exc


def list_archives(directory: Path) -> list[Path]:
    """Newest first."""
    if not directory.exists():
        return []
    archives = [p for p in directory.iterdir() if p.name.endswith(ARCHIVE_SUFFIX)]
    return sorted(archives, key=lambda p: p.name, reverse=True)


def latest_archive(directory: Path) -> Path | None:
    archives = list_archives(directory)
    return archives[0] if archives else None


def prune_archives(directory: Path, keep: int = DEFAULT_KEEP) -> list[Path]:
    """Delete all but the `keep` newest archives. Returns what was removed."""
    if keep < 1:
        raise BackupError("keep must be >= 1 — refusing to delete every backup")
    removed: list[Path] = []
    for archive in list_archives(directory)[keep:]:
        archive.unlink()
        removed.append(archive)
    return removed


def _fernet(env: str) -> Fernet:
    return get_fernet(env=env)


def main(argv: list[str] | None = None) -> int:  # pragma: no cover — CLI entrypoint
    parser = argparse.ArgumentParser(description="AutoMail encrypted backup helper")
    parser.add_argument("--env", default="dev", help="dev|staging|prod (key custody rules)")
    sub = parser.add_subparsers(dest="command", required=True)

    enc = sub.add_parser("encrypt")
    enc.add_argument("source")
    enc.add_argument("target")

    dec = sub.add_parser("decrypt")
    dec.add_argument("source")
    dec.add_argument("target")

    ver = sub.add_parser("verify")
    ver.add_argument("source")

    pru = sub.add_parser("prune")
    pru.add_argument("directory")
    pru.add_argument("--keep", type=int, default=DEFAULT_KEEP)

    args = parser.parse_args(argv)
    try:
        if args.command == "encrypt":
            out = encrypt_file(_fernet(args.env), Path(args.source), Path(args.target))
            print(f"encrypted → {out} ({out.stat().st_size} bytes)")
        elif args.command == "decrypt":
            out = decrypt_file(_fernet(args.env), Path(args.source), Path(args.target))
            print(f"decrypted → {out} ({out.stat().st_size} bytes)")
        elif args.command == "verify":
            size = verify_archive(_fernet(args.env), Path(args.source))
            print(f"restorable: {args.source} ({size} plaintext bytes)")
        elif args.command == "prune":
            removed = prune_archives(Path(args.directory), keep=args.keep)
            print(f"pruned {len(removed)} archive(s), kept {args.keep}")
    except BackupError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
