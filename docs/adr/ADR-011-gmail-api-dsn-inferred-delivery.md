# ADR-011: Gmail API with DSN parsing, inferred delivery, and polling inbound

- **Status:** Accepted/implemented — partial baseline
- **Refines:** ADR-008; constrains DECISIONS D5/D6/D7
- **Current evidence:** `PARTIAL` in ENTERPRISE_READINESS.md

## Context

The original design assumed provider webhooks for delivered/bounce/complaint.
**Mailbox APIs do not provide those events** — bounces arrive as DSN mail in the
sender's own inbox, delivery is unobservable, and complaints are not exposed for
consumer Gmail. A public webhook endpoint also conflicts with the zero-cost,
local-only constraint (it would require a tunnel and a signature-verification
surface).

## Decision

- **Transport:** official Gmail API, scopes `gmail.send` + `gmail.readonly` only.
- **Threading:** stable pre-generated RFC `Message-ID`; follow-ups use
  `threadId` + `In-Reply-To`/`References` + `Re:` subject.
- **Bounces:** inbound DSN parser (RFC 3464; 5.x.x hard ⇒ bounce + suppression +
  follow-up cancel; 4.x.x soft ⇒ defer). Unparseable/unmatched DSNs quarantine.
- **Delivery:** inferred — no DSN within 24h ⇒ `ASSUMED_DELIVERED` (never claimed
  as true delivery).
- **Inbound:** polling via `history.list` with stored cursor; cursor expiry ⇒
  watermark resync. No public endpoint anywhere in the system.
- **Complaints/reputation:** not observable on consumer Gmail; mitigated by tiny
  caps and instant opt-out. Custom domain + Workspace + Postmaster Tools is the
  documented paid upgrade path.

## Consequences

- Honest state machine (`ASSUMED_DELIVERED`, DSN-sourced bounces).
- No DNS/SPF/DKIM/DMARC work for the owner — Google authenticates gmail.com.
- DSN parser correctness is critical ⇒ contract tests with a real DSN corpus.

## Alternatives considered

Transactional provider (SES/SendGrid): rich events but no mailbox threading,
inbound, or free personal identity — rejected for this product. Pub/Sub push:
deferred option requiring a separate approved security/operations decision.
