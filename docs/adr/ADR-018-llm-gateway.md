# ADR-018: LLM gateway — free-tier default, hard budget breaker

- **Status:** Accepted/implemented — baseline; amended by ADR-021
- **Implements:** model access seam; AGENT_SAFETY.md §7

## Context

LLM quality matters for drafting and classification, but costs must stay bounded
and the platform must work with no LLM at all. Provider lock-in would also make
prompt-regression evidence meaningless when models change.

## Decision

All model access goes through an `LLMGateway` interface:
`generate_structured(schema, prompt, *, model_config) -> validated output`.

- **Providers:** Gemini via Google AI Studio **free tier (default)**; Ollama
  local models (fully offline, $0); OpenAI/Anthropic as explicit paid opt-ins.
- **Accounting:** every call persists tokens + estimated USD in `agent_run`; a
  **daily budget breaker** (default $2, DECISIONS O6) refuses further paid calls
  and switches drafting to deterministic templates — it never blocks sends of
  already-approved drafts.
- **Validation:** structured output validated by Pydantic; one repair retry on
  schema failure, then deterministic fallback. Schema validity is not factual
  grounding; ADR-021 provides the strict compiler and sentence ledger.
- **Privacy posture:** minimum-necessary payloads; no credentials; no unrelated
  inbox content; provider configured for no-training/minimal retention; prompts
  and outputs versioned (`prompt_version` in every `agent_run`).
- **Governance target:** an approved model registry binds provider/model version,
  data/region/retention policy, allowed agent use cases, budgets, evaluation bundle,
  schema/prompt/compiler/policy versions and effective/retirement dates. A model swap
  is a controlled release, not an unreviewed configuration change.
- **Kill switch:** `AUTOMAIL_LLM=off` disables all calls; deterministic behavior and CI
  remain available.

## Consequences

- $0 default operation with a working offline story.
- Model swaps are config changes with regression-harness evidence (ADR-016).

## Alternatives considered

Direct SDK calls per agent (rejected: un-budgeted, unswappable); a single blessed
provider (rejected: free tiers and rate limits change often).
