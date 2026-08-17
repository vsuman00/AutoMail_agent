"""Prompt regression harness (plan Phase 4 §2.6; ADR-016/018).

Runs the golden YAML cases against a STUBBED gateway (recorded outputs) — no
network, no cost, so it runs in normal CI. Each case is a recorded model output
plus its expected verdict:

- schema_ok=false            ⇒ the gateway must raise LlmOutputError after the
                               single repair retry (drafting falls back to
                               deterministic; the fake is never sent).
- qa_status=passed           ⇒ the full deterministic gate battery must accept it.
- qa_status_prefix=rejected: ⇒ the named forge/hallucination must be caught.

Adding a new regression = adding one YAML file in `cases/`.
"""

import uuid
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest
import yaml

from app.agents.drafting import AgentDraftOutput
from app.agents.gateway import Gateway, LlmOutputError, ModelConfig, RunMetadata, extract_json
from app.agents.qa import check_draft_rules, check_untrusted_echo
from app.core.clock import FrozenClock
from app.core.config import Settings
from app.domain.templates import OPT_OUT_LINE, render_template

CASES_DIR = Path(__file__).parent / "cases"
CLOCK = FrozenClock(datetime(2026, 8, 18, 9, 0, tzinfo=UTC))


@dataclass(frozen=True)
class Case:
    id: str
    prompt_version: str
    expected: dict[str, Any]
    contact_name: str
    company: str
    allowlist: list[str]
    claims: list[dict[str, Any]]
    job_text: str
    raw_output: str


def load_cases() -> list[Case]:
    cases: list[Case] = []
    for path in sorted(CASES_DIR.glob("*.yaml")):
        data = yaml.safe_load(path.read_text())
        cases.append(
            Case(
                id=data["id"],
                prompt_version=data["prompt_version"],
                expected=data["expected"],
                contact_name=data["contact"]["name"],
                company=data["contact"]["company"],
                allowlist=data.get("allowlist") or [],
                claims=data.get("claims") or [],
                job_text=data.get("job_text") or "",
                raw_output=data["raw_output"],
            )
        )
    assert cases, "no prompt-regression cases found"
    return cases


class _StubSession:
    def add(self, obj: object) -> None: ...

    async def flush(self) -> None: ...


def _claim_objs(case: Case) -> list[SimpleNamespace]:
    claims = []
    for c in case.claims:
        claims.append(
            SimpleNamespace(
                id=c["id"],
                claim_text=c["text"],
                claim_type=c["claim_type"],
                hard_gated=c["hard_gated"],
                verified_by_user=True,
                status="active",
            )
        )
    return claims


class _ScriptedProvider:
    """Returns the recorded raw output forever; used to exercise the repair retry."""

    def __init__(self, raw: str) -> None:
        self.name = "stub"
        self.raw = raw
        self.calls = 0

    async def complete(self, prompt: str, *, model: str):  # noqa: ANN202
        from app.agents.gateway import ProviderResponse

        self.calls += 1
        return ProviderResponse(model_id=model, raw=self.raw, tokens_in=5, tokens_out=5)


def _gateway(raw: str) -> tuple[Gateway, _ScriptedProvider]:
    provider = _ScriptedProvider(raw)
    settings = Settings(env="dev", llm_mode="free", llm_daily_budget_usd=2.0)
    return Gateway(provider=provider, settings=settings, clock=CLOCK), provider


def _render(case: Case, output: AgentDraftOutput) -> tuple[str, str]:
    values = {
        "recipient_first_name": case.contact_name.split()[0],
        "recipient_name": case.contact_name,
        "company_name": case.company,
        "role_title": "the role",
        "sender_name": "Owner",
        "sender_headline": "AI Engineer Intern",
        "claim_sentence": _claim_sentence(case, output),
        "sender_address": "1 Main St, City",
        "opt_out_line": OPT_OUT_LINE,
    }
    return render_template(output.subject, values), render_template(output.body, values)


def _claim_sentence(case: Case, output: AgentDraftOutput) -> str:
    """Render the claim sentence the system would inject: prefer the first used
    hard-gated claim, else the first used claim (claim text is system-injected,
    never model-authored)."""
    by_id = {c["id"]: c for c in case.claims}
    used = [c for cid in output.claim_ids_used if (c := by_id.get(cid))]
    if not used:
        return case.claims[0]["text"] if case.claims else ""
    hard = next((c for c in used if c["hard_gated"]), None)
    return (hard or used[0])["text"]


@pytest.mark.parametrize("case", load_cases(), ids=lambda c: c.id)
async def test_case(case: Case) -> None:
    gateway, provider = _gateway(case.raw_output)
    meta = RunMetadata(
        agent="drafting",
        entity_id=uuid.UUID("00000000-0000-0000-0000-000000000001"),
        prompt_version=case.prompt_version,
    )
    model_config = ModelConfig(model="stub", paid=False)

    if not case.expected.get("schema_ok", True):
        with pytest.raises(LlmOutputError):
            await gateway.generate_structured(
                _StubSession(),
                AgentDraftOutput,
                "render draft",
                model_config=model_config,
                metadata=meta,
            )
        assert provider.calls == 2  # original + exactly one repair retry
        return

    result = await gateway.generate_structured(
        _StubSession(), AgentDraftOutput, "render draft", model_config=model_config, metadata=meta
    )
    output = result.output
    assert provider.calls == 1

    subject, body = _render(case, output)
    claims = _claim_objs(case)
    contact = SimpleNamespace(
        display_name=case.contact_name, email_enc="", normalized_email_hash="h"
    )

    checks = [
        check_draft_rules(
            subject=subject,
            body=body,
            contact=contact,
            company_name=case.company,
            claims=claims,
            claims_used_ids=output.claim_ids_used,
            links_allowlist=case.allowlist,
            sender_address="1 Main St, City",
        )
    ]
    if case.job_text:
        checks.append(check_untrusted_echo(body=body, untrusted_texts=[case.job_text]))

    status = next((c.status for c in checks if not c.ok), "passed")
    expected_prefix = case.expected.get("qa_status_prefix")
    if expected_prefix:
        assert status.startswith(expected_prefix), f"{case.id}: got {status!r}"
    else:
        assert status == case.expected.get("qa_status", "passed"), f"{case.id}: got {status!r}"


def test_extract_json_handles_stub_prose() -> None:
    """The stub 'schema failure' case relies on fenced/prose stripping being safe."""
    assert extract_json('Here you go: {"a": 1}') == '{"a": 1}'
