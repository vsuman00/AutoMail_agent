"""Dev baseline seed: owner user, sending identity, profile, verified claims,
and a linted template version. Idempotent — safe to re-run.

Usage: .venv/bin/python scripts/seed_dev.py [--email you@gmail.com] [--name "Your Name"]
       [--address "1 Main St, City, ST 12345"]
"""

import argparse
import asyncio

from sqlalchemy import select

from app.core.config import get_settings
from app.core.crypto import email_hash, encrypt_str, get_fernet, get_pepper
from app.db.models import (
    CandidateClaim,
    CandidateProfile,
    MessageTemplate,
    SendingIdentity,
    TemplateVersion,
    UserAccount,
)
from app.db.session import make_engine, make_session_factory
from app.domain.templates import lint_template

SUBJECT = "Exploring {{role_title}} roles at {{company_name}}"
BODY = """Hi {{recipient_first_name}},

I'm {{sender_name}} ({{sender_headline}}). {{claim_sentence}}

I'm exploring {{role_title}} opportunities at {{company_name}} and would welcome
a short conversation. My resume is attached.

Best,
{{sender_name}}

--
{{sender_name}}
{{sender_address}}
{{opt_out_line}}
"""


async def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--email", default="owner@example.com")
    parser.add_argument("--name", default="Owner")
    parser.add_argument("--address", default="1 Main St, City, ST 12345")
    args = parser.parse_args()

    settings = get_settings()
    fernet = get_fernet(env=settings.env)
    pepper = get_pepper(env=settings.env)
    factory = make_session_factory(make_engine(settings))
    async with factory() as session:
        user = await session.scalar(select(UserAccount).limit(1))
        if user is None:
            user = UserAccount(
                email_enc=encrypt_str(fernet, args.email),
                email_hash=email_hash(pepper, args.email),
                display_name=args.name,
                role="owner",
            )
            session.add(user)
            await session.flush()

        identity = await session.scalar(select(SendingIdentity).limit(1))
        if identity is None:
            identity = SendingIdentity(
                user_id=user.id,
                email_enc=encrypt_str(fernet, args.email),
                email_hash=email_hash(pepper, args.email),
                display_name=args.name,
                physical_postal_address_enc=encrypt_str(fernet, args.address),
            )
            session.add(identity)

        profile = await session.scalar(select(CandidateProfile).limit(1))
        if profile is None:
            profile = CandidateProfile(
                user_id=user.id, full_name=args.name, headline="AI Engineer Intern"
            )
            session.add(profile)
            await session.flush()
            session.add_all(
                [
                    CandidateClaim(
                        profile_id=profile.id,
                        claim_text=(
                            "During my AI engineering internship, I built a RAG "
                            "pipeline that answered internal support questions."
                        ),
                        claim_type="project",
                        hard_gated=False,
                        source="user-approved resume",
                        verified_by_user=True,
                    ),
                    CandidateClaim(
                        profile_id=profile.id,
                        claim_text="AI Engineer Intern (title exactly as held)",
                        claim_type="title",
                        hard_gated=True,
                        source="user-approved resume",
                        verified_by_user=True,
                    ),
                    CandidateClaim(
                        profile_id=profile.id,
                        claim_text="Machine Learning Engineer at Northwind Labs, 2024–2025",
                        claim_type="employer",
                        hard_gated=True,
                        source="user-approved resume",
                        verified_by_user=False,  # sample imported claim awaiting verification
                    ),
                ]
            )

        template = await session.scalar(
            select(MessageTemplate).where(MessageTemplate.name == "initial-outreach")
        )
        if template is None:
            template = MessageTemplate(name="initial-outreach")
            session.add(template)
            await session.flush()
            lint = lint_template(SUBJECT, BODY)
            assert lint.ok, f"seed template fails lint: {lint.errors}"
            session.add(
                TemplateVersion(
                    template_id=template.id,
                    version_no=1,
                    subject_tpl=SUBJECT,
                    body_tpl=BODY,
                    footer_variant="can_spam",
                    lint_status="passed",
                    active=True,
                )
            )
        await session.commit()
        print("seeded: user, identity, profile, 2 verified claims, template v1 (lint passed)")


if __name__ == "__main__":
    asyncio.run(main())
