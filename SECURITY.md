# Security Policy

## Project status

AutoMail is pre-1.0 and is **not yet an enterprise-supported release**. Current
capabilities and security targets are documented in
`docs/ENTERPRISE_READINESS.md` and `docs/THREAT_MODEL.md`.

## Reporting a vulnerability

Do not open a public issue for vulnerabilities, leaked credentials, wrong-recipient
send paths, cross-workspace access, prompt-injection bypasses, unsupported factual
claims that can be sent, suppression bypasses, duplicate sends, or sensitive-data
exposure.

Use the repository's private security-advisory feature when available. **No separate
security email/PSIRT contact is currently published; this is a stable-release blocker.**
If private advisories are not enabled, do not paste exploit details or private data into
a public issue—request a private contact from the repository owner first. Never include
real recruiter/candidate PII, OAuth
credentials, message bodies, resumes, or production database dumps in a report.

Include when safe:

- affected commit/version and deployment profile;
- impact and trust boundary;
- minimal reproduction using fake providers/synthetic data;
- required privileges and configuration;
- logs with secrets/PII removed;
- suggested mitigation if known.

## Response targets

These are best-effort targets until maintainers publish a supported release/SLA:

- acknowledge a credible report within 3 business days;
- triage severity and containment within 7 business days;
- coordinate disclosure and remediation according to impact.

A critical issue may require disabling sending, models, a provider/source, or a release.

## Supported versions

No stable security-supported release line is declared yet. Before 1.0, fixes normally
land on the latest maintained branch. The release plan requires a published support
window before a stable/open-source enterprise claim.

## Security-sensitive changes

Changes to authentication/authorization, workspace isolation, cryptography/secrets,
sending, suppression, provider outcomes, research egress, grounded generation,
attachments, audit/retention, migrations or release infrastructure require:

- threat-model update;
- regression/failure/security tests;
- architecture/ADR review;
- no real-recipient testing outside approved staging;
- explicit capability-status update.

## Safe testing

- Use fake providers and synthetic contacts by default.
- Staging recipients must be explicitly allowlisted and controlled by the tester.
- Do not scan or attack infrastructure you do not own or have permission to test.
- Do not scrape or profile real recruiters as security fixtures.
- Stop immediately if testing may send unintended email or expose data.

## Non-claims

Fernet encryption, a local API token, human review, or an LLM QA pass do not by
themselves make the system enterprise-secure. See the readiness and threat-model docs
for current limitations.