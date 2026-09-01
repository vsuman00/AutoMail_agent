"""JSON serializers for the `/api/v1` control-plane API (consumed by the Next.js UI).

Every serializer is explicit — ORM objects are never passed to the encoder
wholesale, so the API contract stays stable even when columns change. Datetimes
are emitted as ISO-8601 strings (or None), UUIDs as strings, Decimals as floats.
"""

import uuid
from datetime import date, datetime
from decimal import Decimal
from typing import Any

from app.db.models import (
    Approval,
    AuditEvent,
    Campaign,
    CampaignContact,
    CandidateClaim,
    Contact,
    ConversationThread,
    DeadLetterItem,
    DeliveryEvent,
    InboundMessage,
    MessageDraft,
    Outreach,
    RecoveryRun,
    SafetyControl,
    SendAttempt,
    SendingIdentity,
    SpreadsheetDocument,
    SyncConflict,
    TemplateVersion,
)


def _iso(value: datetime | date | None) -> str | None:
    return value.isoformat() if value is not None else None


def _uuid(value: uuid.UUID | None) -> str | None:
    return str(value) if value is not None else None


def _float(value: Decimal | None) -> float | None:
    return float(value) if value is not None else None


def campaign_json(c: Campaign) -> dict[str, Any]:
    return {
        "id": str(c.id),
        "name": c.name,
        "description": c.description,
        "state": c.state,
        "template_version_id": str(c.template_version_id),
        "sending_identity_id": str(c.sending_identity_id),
        "followup_template_version_id": _uuid(c.followup_template_version_id),
        "followup_delay_days": c.followup_delay_days,
        "max_followups": c.max_followups,
        "daily_cap": c.daily_cap,
        "dry_run": c.dry_run,
        "approved_by": c.approved_by,
        "approved_at": _iso(c.approved_at),
        "created_at": _iso(c.created_at),
        "updated_at": _iso(c.updated_at),
    }


def template_version_json(tv: TemplateVersion, template_name: str) -> dict[str, Any]:
    return {
        "id": str(tv.id),
        "template_id": str(tv.template_id),
        "template_name": template_name,
        "version_no": tv.version_no,
        "footer_variant": tv.footer_variant,
        "lint_status": tv.lint_status,
        "active": tv.active,
        "created_at": _iso(tv.created_at),
    }


def identity_json(identity: SendingIdentity, email: str | None = None) -> dict[str, Any]:
    return {
        "id": str(identity.id),
        "email": email,
        "display_name": identity.display_name,
        "health": identity.health,
        "first_send_at": _iso(identity.first_send_at),
        "daily_cap_override": identity.daily_cap_override,
        "created_at": _iso(identity.created_at),
    }


def contact_json(contact: Contact, email: str | None = None) -> dict[str, Any]:
    """`email` is decrypted by the caller (fernet lives with the route deps)."""
    return {
        "id": str(contact.id),
        "email": email,
        "display_name": contact.display_name,
        "job_title": contact.job_title,
        "company_id": _uuid(contact.company_id),
        "source_type": contact.source_type,
        "source_reference": contact.source_reference,
        "source_collected_at": _iso(contact.source_collected_at),
        "region": contact.region,
        "status": contact.status,
        "validation": contact.validation,
        "redacted_at": _iso(contact.redacted_at),
        "created_at": _iso(contact.created_at),
    }


def campaign_member_json(
    member: CampaignContact, contact: Contact, email: str | None
) -> dict[str, Any]:
    return {
        "id": str(member.id),
        "eligibility": member.eligibility,
        "policy_decision_id": _uuid(member.policy_decision_id),
        "created_at": _iso(member.created_at),
        "contact": contact_json(contact, email),
    }


def outreach_json(o: Outreach) -> dict[str, Any]:
    return {
        "id": str(o.id),
        "campaign_contact_id": str(o.campaign_contact_id),
        "state": o.state,
        "rfc_message_id": o.rfc_message_id,
        "provider_message_id": o.provider_message_id,
        "thread_id": o.thread_id,
        "followup_count": o.followup_count,
        "next_action_at": _iso(o.next_action_at),
        "version": o.version,
        "created_at": _iso(o.created_at),
        "updated_at": _iso(o.updated_at),
    }


def draft_json(draft: MessageDraft) -> dict[str, Any]:
    return {
        "id": str(draft.id),
        "outreach_id": str(draft.outreach_id),
        "stage": draft.stage,
        "attachment_mode": draft.attachment_mode,
        "attachment_sha256": draft.attachment_sha256,
        "origin": draft.origin,
        "agent_run_id": _uuid(draft.agent_run_id),
        "qa_status": draft.qa_status,
        "warnings": list(draft.warnings or []),
        "content_hash": draft.content_hash,
        "created_at": _iso(draft.created_at),
    }


def claim_json(claim: CandidateClaim) -> dict[str, Any]:
    return {
        "id": str(claim.id),
        "claim_text": claim.claim_text,
        "claim_type": claim.claim_type,
        "hard_gated": claim.hard_gated,
        "source": claim.source,
        "source_date": _iso(claim.source_date),
        "verified_by_user": claim.verified_by_user,
        "status": claim.status,
        "created_at": _iso(claim.created_at),
    }


def approval_json(approval: Approval) -> dict[str, Any]:
    return {
        "id": str(approval.id),
        "draft_id": str(approval.draft_id),
        "decision": approval.decision,
        "decided_by": approval.decided_by,
        "expires_at": _iso(approval.expires_at),
        "note": approval.note,
        "created_at": _iso(approval.created_at),
    }


def sync_document_json(document: SpreadsheetDocument) -> dict[str, Any]:
    return {
        "id": str(document.id),
        "external_id": document.external_id,
        "title": document.title,
        "sheet_tab": document.sheet_tab,
        "header_map": document.header_map,
        "sync_state": document.sync_state,
        "last_sync_at": _iso(document.last_sync_at),
        "created_at": _iso(document.created_at),
    }


def sync_conflict_json(conflict: SyncConflict, external_row_id: str | None) -> dict[str, Any]:
    return {
        "id": str(conflict.id),
        "document_id": str(conflict.document_id),
        "row_mapping_id": str(conflict.row_mapping_id),
        "external_row_id": external_row_id,
        "field": conflict.field,
        "sheet_value": conflict.sheet_value,
        "platform_value": conflict.platform_value,
        "detected_at": _iso(conflict.detected_at),
    }


def safety_control_json(control: SafetyControl) -> dict[str, Any]:
    return {
        "id": str(control.id),
        "scope": control.scope,
        "scope_id": _uuid(control.scope_id),
        "halted": control.halted,
        "reason": control.reason,
        "set_by": control.set_by,
        "set_at": _iso(control.set_at),
        "cleared_by": control.cleared_by,
        "cleared_at": _iso(control.cleared_at),
    }


def dlq_item_json(item: DeadLetterItem) -> dict[str, Any]:
    return {
        "id": str(item.id),
        "job_id": str(item.job_id),
        "entity_id": _uuid(item.entity_id),
        "queue": item.queue,
        "attempts": item.attempts,
        "error_class": item.error_class,
        "redacted_detail": item.redacted_detail,
        "state": item.state,
        "suggested_action": item.suggested_action,
        "first_failed_at": _iso(item.first_failed_at),
    }


def paused_thread_json(thread: ConversationThread, latest: InboundMessage | None) -> dict[str, Any]:
    return {
        "id": str(thread.id),
        "outreach_id": _uuid(thread.outreach_id),
        "provider_thread_id": thread.provider_thread_id,
        "state": thread.state,
        "created_at": _iso(thread.created_at),
        "latest_inbound": (
            {
                "id": str(latest.id),
                "classification": latest.classification,
                "classification_confidence": _float(latest.classification_confidence),
                "received_at": _iso(latest.received_at),
            }
            if latest is not None
            else None
        ),
    }


def recovery_run_json(run: RecoveryRun) -> dict[str, Any]:
    return {
        "id": str(run.id),
        "source_archive": run.source_archive,
        "state": run.state,
        "steps": list(run.steps or []),
        "started_by": run.started_by,
        "confirmed_by": run.confirmed_by,
        "resumed_by": run.resumed_by,
        "started_at": _iso(run.started_at),
        "reconciled_at": _iso(run.reconciled_at),
        "resumed_at": _iso(run.resumed_at),
        "notes": run.notes,
    }


def audit_event_json(event: AuditEvent) -> dict[str, Any]:
    return {
        "id": str(event.id),
        "actor": event.actor,
        "action": event.action,
        "entity_type": event.entity_type,
        "entity_id": str(event.entity_id),
        "correlation": event.correlation,
        "detail": event.detail,
        "created_at": _iso(event.created_at),
    }


def send_attempt_json(attempt: SendAttempt) -> dict[str, Any]:
    return {
        "id": str(attempt.id),
        "outreach_id": str(attempt.outreach_id),
        "stage": attempt.stage,
        "result": attempt.result,
        "error_class": attempt.error_class,
        "gate_snapshot": attempt.gate_snapshot,
        "created_at": _iso(attempt.created_at),
    }


def delivery_event_json(event: DeliveryEvent) -> dict[str, Any]:
    return {
        "id": str(event.id),
        "outreach_id": str(event.outreach_id),
        "kind": event.kind,
        "provider": event.provider,
        "external_key": event.external_key,
        "raw_ref": event.raw_ref,
        "occurred_at": _iso(event.occurred_at),
    }
