"""Clean database tables and reset test data for production-ready / fresh usage.

Usage:
    # 1. Wipe all test data (campaigns, contacts, drafts, claims, sheets, logs, etc.)
    .venv/bin/python scripts/clean_data.py

    # 2. Wipe and initialize your real owner account & sending identity:
    .venv/bin/python scripts/clean_data.py \
        --email "you@gmail.com" --name "Your Name" --address "123 Main St" \
        --links "https://drive.google.com/your-resume,https://linkedin.com/in/you"
"""

import argparse
import asyncio

from sqlalchemy import text

from app.core.config import get_settings
from app.core.crypto import email_hash, encrypt_str, get_fernet, get_pepper
from app.db.models import (
    CandidateProfile,
    MessageTemplate,
    SendingIdentity,
    TemplateVersion,
    UserAccount,
)
from app.db.session import make_engine, make_session_factory
from app.domain.templates import lint_template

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
    email: str | None = None,
    name: str | None = None,
    address: str | None = None,
    headline: str = "",
    links: list[str] | None = None,
) -> None:
    settings = get_settings()
    engine = make_engine(settings)

    # Ordered table truncation to clean all test data safely
    tables_to_truncate = [
        "approval",
        "draft_claim_reference",
        "message_draft",
        "followup_schedule",
        "delivery_event",
        "send_attempt",
        "outreach",
        "campaign_membership_snapshot",
        "campaign_contact",
        "campaign",
        "import_row",
        "import_batch",
        "contact_attribute",
        "contact",
        "company",
        "suppression_entry",
        "sync_conflict",
        "sync_attempt",
        "sync_cursor",
        "spreadsheet_row_mapping",
        "spreadsheet_document",
        "spreadsheet_connection",
        "inbound_message",
        "inbox_event",
        "conversation_thread",
        "provider_connection",
        "dead_letter_item",
        "outbox_event",
        "idempotency_record",
        "agent_run",
        "audit_event",
        "policy_decision",
        "rate_limit_bucket",
        "recovery_run",
        "safety_control",
        "job",
        "candidate_claim",
        "resume_asset",
        "resume_version",
        "candidate_profile",
        "template_version",
        "message_template",
        "sending_identity",
        "user_account",
    ]

    async with engine.begin() as conn:
        for tbl in tables_to_truncate:
            await conn.execute(text(f'TRUNCATE TABLE "{tbl}" CASCADE;'))
        print("✓ All test data cleaned from database.")

    if email and name:
        fernet = get_fernet(env=settings.env)
        pepper = get_pepper(env=settings.env)
        factory = make_session_factory(engine)
        async with factory() as session:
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


def main() -> None:
    parser = argparse.ArgumentParser(description="Clean database test data and reset for usage.")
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

    links_list = (
        [item.strip() for item in args.links.split(",") if item.strip()] if args.links else []
    )

    asyncio.run(
        clean_database(
            email=args.email,
            name=args.name,
            address=args.address,
            headline=args.headline,
            links=links_list,
        )
    )


if __name__ == "__main__":
    main()
