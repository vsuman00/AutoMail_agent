"""ORM models. Importing this package registers every model on Base.metadata."""

from app.db.models.campaign import Campaign, CampaignContact, CampaignMembershipSnapshot
from app.db.models.contact import (
    Company,
    Contact,
    ContactAttribute,
    JurisdictionPolicy,
    SuppressionEntry,
)
from app.db.models.identity import CandidateClaim, CandidateProfile, ResumeAsset, ResumeVersion
from app.db.models.imports import ImportBatch, ImportRow
from app.db.models.messaging import (
    Approval,
    DraftClaimReference,
    MessageDraft,
    MessageTemplate,
    TemplateVersion,
)
from app.db.models.outreach import DeliveryEvent, FollowupSchedule, Outreach, SendAttempt
from app.db.models.provider import (
    ConversationThread,
    InboundMessage,
    InboxEvent,
    ProviderConnection,
)
from app.db.models.recovery import RecoveryRun
from app.db.models.reliability import (
    AgentRun,
    AuditEvent,
    DeadLetterItem,
    IdempotencyRecord,
    Job,
    OutboxEvent,
    PolicyDecision,
    RateLimitBucket,
)
from app.db.models.sending import SafetyControl, SendingIdentity
from app.db.models.sync import (
    SpreadsheetConnection,
    SpreadsheetDocument,
    SpreadsheetRowMapping,
    SyncAttempt,
    SyncConflict,
    SyncCursor,
)
from app.db.models.user import UserAccount

__all__ = [
    "AgentRun",
    "Approval",
    "AuditEvent",
    "Campaign",
    "CampaignContact",
    "CampaignMembershipSnapshot",
    "CandidateClaim",
    "CandidateProfile",
    "Company",
    "Contact",
    "ContactAttribute",
    "ConversationThread",
    "DeadLetterItem",
    "DeliveryEvent",
    "DraftClaimReference",
    "FollowupSchedule",
    "IdempotencyRecord",
    "ImportBatch",
    "ImportRow",
    "InboundMessage",
    "InboxEvent",
    "Job",
    "JurisdictionPolicy",
    "MessageDraft",
    "MessageTemplate",
    "OutboxEvent",
    "Outreach",
    "PolicyDecision",
    "ProviderConnection",
    "RateLimitBucket",
    "RecoveryRun",
    "ResumeAsset",
    "ResumeVersion",
    "SafetyControl",
    "SendAttempt",
    "SendingIdentity",
    "SpreadsheetConnection",
    "SpreadsheetDocument",
    "SpreadsheetRowMapping",
    "SuppressionEntry",
    "SyncAttempt",
    "SyncConflict",
    "SyncCursor",
    "TemplateVersion",
    "UserAccount",
]
