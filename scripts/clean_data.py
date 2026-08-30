"""Clean database tables and reset test data for production-ready / fresh usage.

Usage:
    # 1. Preview the local cleanup target and rows that would be removed.
    .venv/bin/python scripts/clean_data.py --dry-run --confirm CLEAN-LOCAL-DATA

    # 2. Wipe local test data (campaigns, contacts, drafts, claims, sheets, logs, etc.)
    .venv/bin/python scripts/clean_data.py --confirm CLEAN-LOCAL-DATA

    # 3. Wipe and initialize your real owner account & sending identity:
    .venv/bin/python scripts/clean_data.py \
        --confirm CLEAN-LOCAL-DATA \
        --email "you@gmail.com" --name "Your Name" --address "123 Main St" \
        --links "https://drive.google.com/your-resume,https://linkedin.com/in/you"
"""

import argparse
import asyncio

from sqlalchemy import text
from sqlalchemy.engine import make_url

import app.db.models  # noqa: F401 — register every table for complete cleanup coverage
from app.core.config import Settings, get_settings
from app.core.crypto import email_hash, encrypt_str, get_fernet, get_pepper
from app.db.base import Base
from app.db.models import (
    CandidateProfile,
    MessageTemplate,
    SendingIdentity,
    TemplateVersion,
    UserAccount,
)
from app.db.session import make_engine, make_session_factory
from app.domain.templates import lint_template
from app.services.tenancy import get_or_create_default_installation

CLEANUP_CONFIRMATION = "CLEAN-LOCAL-DATA"
LOCAL_HOSTS = {"localhost", "127.0.0.1", "::1"}
PRESERVED_TABLES = {
    "organization",
    "workspace",
    "principal",
    "role",
    "permission",
    "role_permission",
    "workspace_membership",
    "jurisdiction_policy",
}


def cleanup_target(settings: Settings, confirmation: str) -> str:
    """Return a safe display target or reject before opening a DB connection."""
    if confirmation != CLEANUP_CONFIRMATION:
        raise ValueError(f"confirmation must be exactly {CLEANUP_CONFIRMATION}")
    env = settings.env
    url = make_url(settings.database_url)
    if env == "prod":
        raise ValueError("production cleanup is forbidden")
    if url.host not in LOCAL_HOSTS:
        raise ValueError("cleanup requires a local host")
    if url.database != "automail_dev":
        raise ValueError("cleanup is restricted to the automail_dev database")
    return f"{env} {url.host}:{url.port or 5432}/{url.database}"


def data_tables() -> list[str]:
    """All application tables except installation/RBAC and static policy rows."""
    return sorted(set(Base.metadata.tables) - PRESERVED_TABLES)


DEFAULT_TEMPLATE_SUBJECT = "Exploring {{role_title}} roles at {{company_name}}"
DEFAULT_TEMPLATE_BODY = """Hi {{recipient_first_name}},

I'm {{sender_name}} ({{sender_headline}}). {{claim_sentence}}

I'm exploring {{role_title}} opportunities at {{company_name}} and would welcome
a short conversation.

Best,
{{sender_name}}

--
{{sender_name}}
{{sender_address}}
{{opt_out_line}}
"""


async def clean_database(
    *,
    confirmation: str,
    dry_run: bool = False,
    email: str | None = None,
    name: str | None = None,
    address: str | None = None,
    headline: str = "",
    links: list[str] | None = None,
) -> None:
    settings = get_settings()
    target = cleanup_target(settings, confirmation)
    engine = make_engine(settings)
    tables_to_truncate = data_tables()

    async with engine.begin() as conn:
        counts: dict[str, int] = {}
        for table in tables_to_truncate:
            counts[table] = int(
                (await conn.execute(text(f'SELECT count(*) FROM "{table}"'))).scalar_one()
            )
        populated = {table: count for table, count in counts.items() if count}
        print(f"Target: {target}")
        print(
            "Rows selected: "
            + (", ".join(f"{table}={count}" for table, count in populated.items()) or "none")
        )
        if dry_run:
            print("Dry run only; no rows were removed.")
        else:
            quoted = ", ".join(f'"{table}"' for table in tables_to_truncate)
            await conn.execute(text(f"TRUNCATE TABLE {quoted} RESTART IDENTITY CASCADE"))
            print(f"Cleaned {sum(populated.values())} local application rows.")

    if dry_run:
        await engine.dispose()
        return

    if email and name:
        fernet = get_fernet(env=settings.env)
        pepper = get_pepper(env=settings.env)
        factory = make_session_factory(engine)
        async with factory() as session:
            workspace = await get_or_create_default_installation(session)
            user = UserAccount(
                email_enc=encrypt_str(fernet, email.strip()),
                email_hash=email_hash(pepper, email.strip()),
                display_name=name.strip(),
                role="owner",
            )
            session.add(user)
            await session.flush()

            identity = SendingIdentity(
                user_id=user.id,
                workspace_id=workspace.id,
                email_enc=encrypt_str(fernet, email.strip()),
                email_hash=email_hash(pepper, email.strip()),
                display_name=name.strip(),
                physical_postal_address_enc=encrypt_str(
                    fernet, (address or "Remote / Worldwide").strip()
                ),
            )
            session.add(identity)

            profile = CandidateProfile(
                user_id=user.id,
                full_name=name.strip(),
                headline=headline.strip(),
                links_allowlist=[lnk.strip() for lnk in (links or []) if lnk.strip()],
            )
            session.add(profile)
            await session.flush()

            # Base starter template (lint-checked & ready)
            template = MessageTemplate(name="initial-outreach")
            session.add(template)
            await session.flush()

            lint = lint_template(DEFAULT_TEMPLATE_SUBJECT, DEFAULT_TEMPLATE_BODY)
            session.add(
                TemplateVersion(
                    template_id=template.id,
                    version_no=1,
                    subject_tpl=DEFAULT_TEMPLATE_SUBJECT,
                    body_tpl=DEFAULT_TEMPLATE_BODY,
                    footer_variant="can_spam",
                    lint_status="passed" if lint.ok else "draft",
                    active=True,
                )
            )

            await session.commit()
            print(f"✓ Initialized clean profile & sending identity for: {name} <{email}>")
            if links:
                print(f"✓ Whitelisted {len(links)} resume / portfolio URLs for emails.")
            print("✓ Claims and Contacts are 100% clean and ready for your real data via the UI.")
    await engine.dispose()


def main() -> None:
    parser = argparse.ArgumentParser(description="Clean database test data and reset for usage.")
    parser.add_argument(
        "--confirm",
        default="",
        help=f"Required destructive-action confirmation: {CLEANUP_CONFIRMATION}",
    )
    parser.add_argument("--dry-run", action="store_true", help="Show target/counts only")
    parser.add_argument("--email", help="Your actual email address (optional starter identity)")
    parser.add_argument("--name", help="Your full name")
    parser.add_argument("--address", default="", help="Physical postal address for CAN-SPAM")
    parser.add_argument(
        "--headline", default="", help="Professional headline (e.g. 'Software Engineer')"
    )
    parser.add_argument(
        "--links",
        default="",
        help="Comma-separated resume PDF URL, portfolio, and LinkedIn links to allowlist in emails",
    )
    args = parser.parse_args()

    if bool(args.email) != bool(args.name):
        parser.error("--email and --name must be supplied together")

    links_list = (
        [item.strip() for item in args.links.split(",") if item.strip()] if args.links else []
    )

    asyncio.run(
        clean_database(
            confirmation=args.confirm,
            dry_run=args.dry_run,
            email=args.email,
            name=args.name,
            address=args.address,
            headline=args.headline,
            links=links_list,
        )
    )


if __name__ == "__main__":
    main()
