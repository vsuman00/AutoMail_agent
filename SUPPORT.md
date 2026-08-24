# Support Policy

## Current status

AutoMail is pre-1.0 and currently provides a local/single-user implementation baseline
plus an enterprise target architecture. It does not yet offer a commercial SLA,
managed service, enterprise certification or stable compatibility promise.

## Community support

Use public issues/discussions for:

- reproducible bugs using synthetic data;
- documentation problems;
- feature/architecture proposals;
- supported provider/version compatibility questions.

Do not post security issues or private data publicly; use `SECURITY.md`.

## Support boundaries

Community maintainers may reasonably request:

- exact AutoMail commit/version;
- deployment profile, OS/runtime/PostgreSQL/browser versions;
- migration revision;
- redacted configuration and stable error/correlation ids;
- reproduction with fake providers;
- relevant logs with PII/secrets removed.

The project cannot support:

- modified forks without a minimal upstream reproduction;
- unreviewed plugins/providers/models;
- mass-email abuse, scraping, purchased lists or policy evasion;
- legal/compliance advice;
- Gmail/Google/LLM provider outages or account enforcement decisions;
- data recovery without usable backups/keys;
- production exposure using development defaults;
- hosted SaaS behavior not present in the supported matrix.

## Enterprise support target

Before an enterprise-supported release, the project will publish:

- supported versions and upgrade window;
- deployment/provider/IdP compatibility matrix;
- severity and response targets;
- release/security maintenance policy;
- support bundle and runbooks;
- clear community versus commercial obligations if commercial support exists.

Documentation of a target is not a support commitment.

## Useful references

- `docs/ENTERPRISE_READINESS.md`
- `docs/OPERATIONS.md`
- `docs/THREAT_MODEL.md`
- `docs/IMPLEMENTATION_PLAN.md`
