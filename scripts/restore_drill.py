"""Scripted restore drill (ARCH §23; acceptance criterion 12).

Proves — on a scratch database, never on the live one — that an encrypted archive
restores and that the platform refuses to resume sending until reconciliation is
confirmed:

    make restore-drill                      # latest archive, scratch DB
    .venv/bin/python scripts/restore_drill.py --archive data/backups/x.sql.gz.enc
    .venv/bin/python scripts/restore_drill.py --keep-db   # leave the scratch DB

Steps: decrypt → create scratch DB → psql restore → begin recovery (global halt)
→ prove resume is refused → reconcile → operator confirm → resume → report.
Exit code is non-zero if any invariant fails, so this is CI/cron-safe.
"""

import argparse
import asyncio
import gzip
import subprocess
import sys
import tempfile
from datetime import UTC, datetime
from pathlib import Path

from sqlalchemy import text
from sqlalchemy.ext.asyncio import create_async_engine

from app.core.backup import decrypt_file, latest_archive
from app.core.clock import SystemClock
from app.core.config import get_settings
from app.core.crypto import get_fernet
from app.db.session import make_session_factory
from app.services import recovery_service
from app.services.recovery_service import RecoveryError

DRILL_DB = "automail_restore_drill"


def _libpq(url: str) -> str:
    return url.replace("postgresql+asyncpg:", "postgresql:")


def _admin_url(url: str) -> str:
    """Same server, `postgres` database — for CREATE/DROP DATABASE."""
    base, _, _ = _libpq(url).rpartition("/")
    return f"{base}/postgres"


def _run(cmd: list[str], *, stdin_path: Path | None = None) -> None:
    if stdin_path is not None:
        with stdin_path.open("rb") as stdin:
            result = subprocess.run(cmd, stdin=stdin, capture_output=True, text=True)
    else:
        result = subprocess.run(cmd, stdin=subprocess.DEVNULL, capture_output=True, text=True)
    if result.returncode != 0:
        raise RuntimeError(f"{cmd[0]} failed: {result.stderr.strip()[:400]}")


def _psql_available() -> bool:
    return subprocess.run(["which", "psql"], capture_output=True, text=True).returncode == 0


def restore_archive(archive: Path, *, env: str, database_url: str, workdir: Path) -> str:
    """Decrypt + load the archive into a scratch database. Returns its URL."""
    fernet = get_fernet(env=env)
    encrypted_bytes = archive.stat().st_size
    gz_path = decrypt_file(fernet, archive, workdir / "dump.sql.gz")
    sql_path = workdir / "dump.sql"
    with gzip.open(gz_path, "rb") as src, sql_path.open("wb") as dst:
        dst.write(src.read())
    print(
        f"  archive {archive.name}: {encrypted_bytes} bytes encrypted"
        f" → {sql_path.stat().st_size} bytes SQL"
    )

    admin = _admin_url(database_url)
    scratch = f"{_libpq(database_url).rpartition('/')[0]}/{DRILL_DB}"
    if _psql_available():
        drop_sql = f'DROP DATABASE IF EXISTS "{DRILL_DB}"'
        _run(["psql", admin, "-v", "ON_ERROR_STOP=1", "-c", drop_sql])
        _run(["psql", admin, "-v", "ON_ERROR_STOP=1", "-c", f'CREATE DATABASE "{DRILL_DB}"'])
        _run(["psql", scratch, "-v", "ON_ERROR_STOP=1", "-q", "-f", str(sql_path)])
    else:  # fall back to the Docker container's client (bootstrap starts it)
        _run(["docker", "exec", "automail-db", "dropdb", "-U", "automail", "--if-exists", DRILL_DB])
        _run(["docker", "exec", "automail-db", "createdb", "-U", "automail", DRILL_DB])
        _run(
            ["docker", "exec", "-i", "automail-db", "psql", "-U", "automail", "-q", "-d", DRILL_DB],
            stdin_path=sql_path,
        )
    return scratch.replace("postgresql:", "postgresql+asyncpg:")


async def drill(scratch_url: str, *, archive_name: str, operator: str) -> dict[str, object]:
    """Walk the documented recovery sequence against the restored database."""
    engine = create_async_engine(scratch_url)
    factory = make_session_factory(engine)
    clock = SystemClock()
    report: dict[str, object] = {"archive": archive_name}
    try:
        async with factory() as session:
            rows = await session.scalar(text("SELECT count(*) FROM contact"))  # sanity
            report["contacts_restored"] = int(rows or 0)

            run = await recovery_service.begin(
                session, source_archive=archive_name, started_by=operator, clock=clock
            )
            await session.commit()
            blocked = await recovery_service.blocks_resume(session)
            report["halted_on_restore"] = blocked is not None

            # Criterion 12: resume must be refused before reconciliation.
            try:
                await recovery_service.resume(session, run=run, operator=operator, clock=clock)
                report["resume_refused_before_reconcile"] = False
            except RecoveryError as exc:
                report["resume_refused_before_reconcile"] = True
                report["refusal"] = str(exc)
            await session.rollback()

            run = await recovery_service.open_run(session)
            assert run is not None
            counts = await recovery_service.reconcile(session, run=run, clock=clock)
            report["reconcile_counts"] = counts
            await recovery_service.confirm(session, run=run, operator=operator, clock=clock)
            await recovery_service.resume(session, run=run, operator=operator, clock=clock)
            await session.commit()
            report["state"] = run.state
            report["checklist"] = recovery_service.checklist(run)
    finally:
        await engine.dispose()
    return report


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="AutoMail restore drill")
    parser.add_argument("--archive", help="encrypted archive (default: newest in data/backups)")
    parser.add_argument("--backup-dir", default="data/backups")
    parser.add_argument("--operator", default="user:owner")
    parser.add_argument("--keep-db", action="store_true", help="keep the scratch database")
    args = parser.parse_args(argv)

    settings = get_settings()
    archive = Path(args.archive) if args.archive else latest_archive(Path(args.backup_dir))
    if archive is None or not archive.exists():
        print(
            f"error: no archive found (looked in {args.backup_dir}) — run scripts/backup.sh first",
            file=sys.stderr,
        )
        return 1

    print(f"restore drill @ {datetime.now(UTC).isoformat()}")
    with tempfile.TemporaryDirectory() as tmp:
        try:
            scratch_url = restore_archive(
                archive, env=settings.env, database_url=settings.database_url, workdir=Path(tmp)
            )
            report = asyncio.run(
                drill(scratch_url, archive_name=archive.name, operator=args.operator)
            )
        except Exception as exc:  # noqa: BLE001 — drill must report, not traceback
            print(f"DRILL FAILED: {exc}", file=sys.stderr)
            return 1

    ok = bool(report.get("halted_on_restore")) and bool(
        report.get("resume_refused_before_reconcile")
    )
    print(f"  contacts restored:      {report.get('contacts_restored')}")
    print(f"  global halt on restore: {report.get('halted_on_restore')}")
    print(f"  resume refused first:   {report.get('resume_refused_before_reconcile')}")
    print(f"  reconcile counts:       {report.get('reconcile_counts')}")
    print(f"  final state:            {report.get('state')}")
    if not args.keep_db:
        if _psql_available():
            _run(
                [
                    "psql",
                    _admin_url(settings.database_url),
                    "-c",
                    f'DROP DATABASE IF EXISTS "{DRILL_DB}"',
                ]
            )
        else:
            _run(
                [
                    "docker",
                    "exec",
                    "automail-db",
                    "dropdb",
                    "-U",
                    "automail",
                    "--if-exists",
                    DRILL_DB,
                ]
            )
        print("  scratch database dropped")
    print("DRILL PASSED (criterion 12 enforced)" if ok else "DRILL FAILED")
    return 0 if ok and report.get("state") == "resumed" else 1


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
