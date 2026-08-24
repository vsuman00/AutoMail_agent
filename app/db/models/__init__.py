"""ORM models. Importing this package registers every model on Base.metadata."""

from app.db.models.campaign import (
    Campaign,
    CampaignBatch,
    CampaignBatchContact,
    CampaignContact,
    CampaignMembershipSnapshot,
)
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
from app.db.models.operations import Operation, RecurringJob, WorkerHeartbeat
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
from app.db.models.tenancy import (
    Organization,
    Permission,
    Principal,
    Role,
    RolePermission,
    ServiceCredential,
    Workspace,
    WorkspaceMembership,
)
from app.db.models.user import UserAccount

__all__ = [
    "AgentRun",
    "Approval",
    "AuditEvent",
    "Campaign",
    "CampaignBatch",
    "CampaignBatchContact",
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
    "Operation",
    "Organization",
    "OutboxEvent",
    "Outreach",
    "Permission",
    "PolicyDecision",
    "Principal",
    "ProviderConnection",
    "RateLimitBucket",
    "RecoveryRun",
    "RecurringJob",
    "ResumeAsset",
    "ResumeVersion",
    "Role",
    "RolePermission",
    "SafetyControl",
    "SendAttempt",
    "SendingIdentity",
    "ServiceCredential",
    "SpreadsheetConnection",
    "SpreadsheetDocument",
    "SpreadsheetRowMapping",
    "SuppressionEntry",
    "SyncAttempt",
    "SyncConflict",
    "SyncCursor",
    "TemplateVersion",
    "UserAccount",
    "WorkerHeartbeat",
    "Workspace",
    "WorkspaceMembership",
]
