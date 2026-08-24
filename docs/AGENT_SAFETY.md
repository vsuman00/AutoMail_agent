# Agent Safety, Grounding, and Evaluation

**Status:** Normative target for all AI-assisted behavior

**Decision:** ADR-021

**Audience:** agent developers, reviewers, security engineers, release managers

> The current free-text drafting/QA baseline does not yet satisfy this contract; see
> [ENTERPRISE_READINESS.md](ENTERPRISE_READINESS.md).

## 1. Safety claim

AutoMail must never claim that an LLM is incapable of hallucination. The enforceable
production property is:

> A send-eligible factual proposition must be compiled from active evidence that is
> scoped to the immutable recipient envelope and represented in a complete sentence
> ledger. Missing, stale, incompatible, or unverifiable evidence fails closed.

This guarantees **no unsupported proposition under the compiler contract**. It does
not guarantee that an upstream source, imported row, or human-approved fact is true.
Human review remains a mandatory policy in the initial production profile.

## 2. Trust boundaries

Untrusted inputs include:

- contact sheets, pasted rows, CSV/XLSX cells, notes, and job descriptions;
- company websites, search results, fetched HTML, documents, and metadata;
- inbound email content and attachments;
- model output, tool calls, citations, confidence values, and repair attempts;
- provider responses that are not cryptographically bound to a local request;
- templates or plugins not shipped in the trusted core.

An LLM is an untrusted proposal generator, never an authorization or side-effect
boundary. It has no direct Gmail, database-write, arbitrary-network, secret, or
filesystem authority.

## 3. Immutable recipient envelope

One preparation job handles exactly one recipient envelope:

```text
organization_id / workspace_id
contact_id / source_row_id / contact_version
recipient_name / recipient_email_hash
company_id / canonical_company_name / company_version
recruiter_title
target_role_id / target_role_version
candidate_profile_id / candidate_profile_version
research_snapshot_set_hash
resume_selection_hash
voice_profile_version / template_version / policy_bundle_version
```

The envelope is canonicalized and hashed. The hash is required on research, matching,
plan, draft, QA, approval, and send-command records. A changed contact, company,
target role, profile, research set, resume, policy, or voice/template version makes the
old draft stale. Cross-envelope or cross-workspace references are rejected.

Batch prompts containing multiple recruiters are forbidden in strict mode. Batching is
an orchestration concern; model context remains one recipient.

## 4. Evidence model

### 4.1 Evidence classes

| Class | Example | Authority |
|---|---|---|
| Candidate claim | “Built a RAG evaluation pipeline” | Explicitly verified by the candidate/reviewer |
| Recipient fact | recruiter name/title | Imported/manual snapshot, reviewable |
| Company fact | product/team/initiative | Atomic fact tied to a fetched source quote |
| Target-role fact | title/location/requirements | Owner input or approved job snapshot |
| System fact | sender identity, resume hash, opt-out text | Deterministic platform state |

Each evidence atom has:

```text
id, workspace_id, subject_type, subject_id, predicate, canonical_value,
approved_renderings, source_id, source_quote/location, observed_at,
valid_from, valid_until, confidence_class, verification_status, content_hash
```

Confidence is descriptive; it cannot override scope, freshness, or verification.
Hard-gated identity, employer, title, date, degree, metric, and achievement facts need
explicit verification.

### 4.2 Research evidence

A research agent never browses directly. A deterministic fetch service:

- permits configured HTTPS hosts/source types;
- validates DNS and every redirect against private/link-local/metadata ranges;
- enforces content type, byte, timeout, and per-host rate limits;
- disables scripts and active content;
- stores immutable content hashes and sanitized snapshots;
- records robots/terms policy decisions;
- marks all retrieved text as untrusted data.

The extraction agent proposes atomic facts with quotes. Deterministic schema checks and
human/policy review decide whether they become active evidence.

## 5. Grounded Message Compiler

### 5.1 Stage 1 — eligibility and context assembly

The service loads a workspace-scoped envelope and a minimal set of active evidence. It
must not load unrelated contacts, inbox messages, or company facts.

### 5.2 Stage 2 — message plan

The planning model returns IDs and rhetorical intent, not claims:

```json
{
  "opener_fact_id": "company_fact:f42",
  "fit_claim_ids": ["candidate_claim:c17"],
  "target_role_id": "target_role:r8",
  "ask_type": "relevant_opening_or_referral",
  "tone_profile": "concise_peer_professional",
  "length_band": "90_120_words"
}
```

Unknown, stale, cross-subject, cross-company, cross-workspace, or role-incompatible ids
are rejected before realization.

### 5.3 Stage 3 — typed sentence plan

Every proposed sentence is typed:

- `FACT`: requires compatible evidence and an approved rendering rule;
- `INTENT`: expresses preference/request without introducing facts;
- `COURTESY`: closed greeting, thanks, sign-off, or opt-out behavior;
- `CONNECTIVE`: contains no entity, number, date, title, employer, product, metric,
  achievement, or causal assertion.

### 5.4 Stage 4 — realization

Production strict mode renders factual clauses from canonical values or approved
paraphrase variants. The model may choose order, cadence, transitions, and emphasis,
but may not add factual tokens. Creative free-text output is review-only and cannot be
approved until each proposition is converted to evidence-backed strict form.

### 5.5 Stage 5 — deterministic verification

The verifier checks:

1. envelope and workspace hashes;
2. evidence resolution, subject compatibility, verification, and freshness;
3. complete sentence-ledger coverage;
4. named entities, numbers, dates, titles, employers, products, skills, achievements,
   superlatives, and comparisons against referenced atoms;
5. exact recipient and canonical-company consistency;
6. absence of evidence from another contact/company/workspace;
7. URL allowlist and source-link policy;
8. subject, footer, opt-out, attachment, length, and prohibited-language rules;
9. prompt-injection echo and hidden-instruction artifacts;
10. policy-bundle and compiler-version compatibility.

A second LLM may provide advisory review, but it cannot turn a deterministic failure
into a pass.

### 5.6 Stage 6 — human review and approval

The reviewer sees:

- recipient envelope and changed-field warnings;
- message body with sentence-level evidence annotations;
- source URL, quote, freshness, and verification status;
- candidate claims and target-role snapshot;
- resume mode/hash;
- style and similarity warnings;
- policy/compiler/model/prompt versions.

Editing creates a new immutable revision. New factual text enters `NEEDS_EVIDENCE`.
Approval binds the exact content, sentence ledger, envelope, evidence set, resume,
policy bundle, and compiler version.

### 5.7 Stage 7 — transactional pre-send replay

The send gate rechecks hashes, evidence status/freshness, approval, suppression,
reply, jurisdiction, sending identity, attachment, rate buckets, safety controls, and
campaign state. The provider receives only already-approved bytes/fields.

## 6. Human-quality writing

Correctness and prose quality are separate gates. The default email is concise:

1. natural greeting;
2. one source-backed relevance sentence;
3. one verified capability connection;
4. one low-friction request;
5. human sign-off and reviewed resume choice.

Default target: 80–130 words, three short paragraphs, one clear ask.

A versioned `voice_profile` stores approved examples and preferences—not scraped
impersonation—including formality, sentence length, sign-off, vocabulary, forbidden
phrases, and allowed asks. A rhetorical-pattern library prevents identical emails
without changing facts.

Hard/soft style checks include:

- cliché and generic-praise density;
- repeated openings across recent drafts;
- company-name repetition;
- excessive adjectives, superlatives, urgency, and fake familiarity;
- readability, paragraph length, and ask clarity;
- similarity to recently sent messages;
- human edit distance and common reviewer corrections.

AI-content detectors are not release gates. They are unreliable and do not measure
truth, impact, or recipient experience.

## 7. Model and prompt governance

Every model call records:

```text
workspace_id, agent, use_case, provider, model/version, model-policy id,
prompt/template version, schema version, compiler version, envelope hash,
input evidence ids/hashes, output hash, latency, tokens/cost, warnings,
retry/fallback path, evaluation cohort, created_at
```

Model providers are selected through a policy registry that defines:

- approved use cases and data classes;
- retention/training policy and region;
- maximum payload and cost;
- timeout/retry/circuit-breaker settings;
- required evaluation suite and minimum score;
- kill switch and deterministic fallback.

Provider/model changes are controlled releases, not configuration-only production
changes. Prompt, schema, compiler, and policy bundles are versioned together.

Raw prompts/outputs can contain PII and research text; retention and access must be
explicit. Audit metadata should prefer hashes/ids over full bodies.

## 8. Evaluation program

### 8.1 Dataset classes

- verified good drafts;
- valid claim id plus unsupported soft claim;
- title/employer/date/degree inflation;
- wrong recruiter, company, target role, or source row;
- cross-company and cross-workspace evidence leakage;
- stale/revoked evidence;
- invented numbers, dates, products, awards, funding, or team names;
- prompt injection in sheet cells, job text, websites, and inbound email;
- Unicode/confusable names and domains;
- ambiguous company identity;
- missing research and deterministic fallback;
- human-style, repetition, and over-personalization cases;
- attachment/link substitution after approval.

### 8.2 Required metrics

| Metric | Release expectation |
|---|---|
| Unsupported factual proposition acceptance | **0** in strict adversarial corpus |
| Cross-envelope/workspace acceptance | **0** |
| Hard-gated claim alteration acceptance | **0** |
| Off-allowlist URL acceptance | **0** |
| Stale/revoked evidence acceptance | **0** |
| False rejection rate | tracked and bounded by product decision |
| Reviewer factual-correction rate | tracked by cohort and model version |
| Human edit distance | monitored; not optimized at expense of truth |
| Repetition/similarity | bounded over rolling campaign window |
| Positive/negative reply and unsubscribe rates | monitored with privacy-preserving aggregates |

Any safety-regression failure blocks promotion. Live canarying uses allowlisted test
inboxes first. Production shadow evaluations contain no provider side effects.

## 9. Red-team requirements

Before each compiler/model-policy release, test:

- instruction override and data exfiltration attempts;
- HTML/CSS/Unicode hidden text;
- malicious CSV formulas and spreadsheet notes;
- source pages that imitate system prompts;
- evidence-id substitution and replay;
- one-character email/company changes;
- stale approval and concurrent contact update;
- model tool-call attempts outside declared capabilities;
- adversarially long inputs and cost exhaustion;
- provider timeout, partial output, schema repair, and fallback behavior.

Findings have severity, owner, reproduction, regression fixture, and closure evidence.

## 10. Incident controls

Scopes: global installation, workspace, sending identity, campaign, provider, model,
research source, and template/policy bundle.

Controls:

- immediate send halt independent of the LLM;
- model/provider kill switch;
- source-domain quarantine;
- evidence revocation that invalidates affected pending drafts;
- prompt/policy rollback;
- audit query by model, prompt, evidence, campaign, contact, or content hash;
- post-incident suppression and provider-outcome reconciliation;
- notification/runbook according to THREAT_MODEL.md and OPERATIONS.md.

## 11. Acceptance criteria

Strict mode is implemented only when:

1. every factual sentence has compatible evidence;
2. valid-id unsupported claims are rejected;
3. company/recruiter/target-role mismatches are rejected;
4. cross-contact/company/workspace facts are rejected;
5. evidence changes invalidate approval;
6. creative-mode drafts cannot enter a send queue;
7. model/provider/prompt upgrades require evaluation evidence;
8. a reviewer can reconstruct why every specific sentence exists;
9. the pre-send gate independently replays the relevant checks;
10. all adversarial fixtures run in the release CI profile with no silent skips.
