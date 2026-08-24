# Compliance and Responsible Outreach Boundary

**Status:** Product policy architecture; not legal advice or certification

AutoMail can enforce configurable policy and retain evidence. It cannot determine the
law for every jurisdiction, establish the operator's legal basis, guarantee inbox
placement, or make a campaign lawful merely because a gate passes. Operators should
obtain appropriate advice for their use and locations.

## Platform responsibilities

- default-deny jurisdiction/policy when required information is missing;
- contact provenance and source collection time;
- operator-supplied outreach basis/notes where policy requires it;
- sender identity and configured disclosure/footer;
- easy opt-out and suppression that every send path checks;
- unsubscribe/reply/bounce handling and audit;
- conservative limits, cooldown and prior-outreach controls;
- configurable retention, export/correction/deletion workflows;
- provider/model/source data-processing visibility;
- immutable policy decision/version/input hash.

## Operator responsibilities

- confirm lawful basis, jurisdiction and recipient source;
- provide accurate identity/contact disclosures;
- configure and review retention/data-processing choices;
- respect provider terms and changing sending limits;
- review drafts/evidence and avoid deceptive claims;
- monitor replies, objections, bounces and account reputation;
- respond to data/objection requests;
- secure self-hosted infrastructure and backups.

## Policy inputs

A versioned jurisdiction policy can define allowed/denied status, required basis,
footer/disclosure profile, sending window, follow-up limit, retention, approval level
and notes/effective dates. Unknown/ambiguous region remains denied or review-only.

## Suppression and objections

Suppression scope and reason are explicit. Opt-out, do-not-contact and hard-bounce
state must dominate all send paths and survive contact deletion/re-import according to
policy. Deactivation/override is rare, authorized and audited; it cannot be a normal
campaign action.

A `List-Unsubscribe` mailto header is not the same as standards-compliant HTTPS
one-click unsubscribe. Do not make that claim until implemented/tested for the
supported provider/deployment.

## Privacy

Minimize contact, message, source and model data. Encrypt sensitive fields; redact
telemetry; retain unrelated inbox mail never; provide workspace-scoped export,
correction and deletion; document suppression/audit/backup exceptions. Model/provider
retention, training and region are explicit operator-visible policy.

## Deliverability claims

Provider acceptance is not delivery. DSN and inferred delivery have uncertainty.
Consumer Gmail quotas/provider policies change. No architecture guarantees inbox
placement or prevents provider account action.

## Review and evidence

Policy changes are versioned and reviewed when laws/provider rules/product regions
change. A compliance gate stores rule version, input hash and reasons; it does not
store a conclusory claim of legal compliance.

## Governance and unresolved obligations

Before a production/enterprise profile can claim a compliance workflow, the owner and
operator must assign and document:

- jurisdiction-policy/legal owner and review cadence (DECISIONS O1–O2);
- data-class retention and raw-inbound policy (O3–O4), including evidence immutability
  and legal-hold handling;
- identity/provider compatibility and data-processing/subprocessor inventory,
  contracts/DPAs where required, training/retention/region/egress review;
- verified data-subject/export/correction/deletion request intake, requester identity
  checks, response targets and completion evidence;
- incident/breach assessment, notification ownership, contact paths and applicable
  timing; architecture does not determine legal notification duties;
- records of processing/decision provenance appropriate to the installation;
- key/backup custody, break-glass access review and periodic access review;
- RPO/RTO ownership and restore evidence (O14);
- abuse/spam escalation, provider-policy monitoring and campaign suspension authority.

Self-hosted operators remain responsible for their vendors, processing inventory and
notifications. A future hosted service requires a separate processor/subprocessor and
privacy program.

## Certifications

SOC 2, ISO 27001, GDPR compliance, HIPAA or other certification/conformance cannot be
claimed without the applicable organizational controls, legal analysis and independent
evidence. The architecture can support those programs but does not grant them.