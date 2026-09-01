/** API contracts for the AutoMail `/api/v1` control-plane API.
 *  Mirrors app/api/serializers.py — keep the two in sync. */

export interface DashboardStats {
  contacts: number;
  campaigns: number;
  drafts_pending: number;
  sends: number;
  suppressions: number;
  halts: number;
  dlq_open: number;
}

/** GET /api/v1/settings — integration state (credentials never leave Keychain). */
export interface SettingsStatus {
  env: string;
  provider_kind: string;
  sheets_kind: string;
  sending_enabled: boolean;
  provider_capabilities: {
    provider: string;
    supports_pdf_attachments: boolean;
    attachment_modes: string[];
  };
  gmail_active: boolean;
  sheets_active: boolean;
  gmail: {
    connected: boolean;
    status: string | null;
    account_email: string | null;
    last_verified_at: string | null;
    history_id: string | null;
  };
  sheets: {
    connected: boolean;
    status: string | null;
    document: {
      external_id: string;
      sheet_tab: string;
      title: string;
      sync_state: string;
    } | null;
  };
  sending_identities: SendingIdentity[];
}

export interface SendingIdentity {
  id: string;
  email: string;
  display_name: string;
  physical_postal_address: string;
  health: string;
  daily_cap_override: number | null;
  matches_connected_gmail: boolean;
  created_at: string | null;
}

export interface Campaign {
  id: string;
  name: string;
  description: string;
  state: string;
  template_version_id: string;
  sending_identity_id: string;
  followup_template_version_id: string | null;
  followup_delay_days: number;
  max_followups: number;
  daily_cap: number;
  dry_run: boolean;
  approved_by: string | null;
  approved_at: string | null;
  created_at: string | null;
  updated_at: string | null;
}

export interface TemplateVersion {
  id: string;
  template_id: string;
  template_name: string;
  version_no: number;
  footer_variant: string;
  lint_status: string;
  active: boolean;
  created_at: string | null;
}

export interface Identity {
  id: string;
  email: string | null;
  display_name: string;
  health: string;
  first_send_at: string | null;
  daily_cap_override: number | null;
  created_at: string | null;
}

export interface Contact {
  id: string;
  email: string | null;
  display_name: string;
  job_title: string | null;
  company_id: string | null;
  source_type: string;
  source_reference: string;
  source_collected_at: string | null;
  region: string | null;
  status: string;
  validation: Record<string, unknown>;
  redacted_at: string | null;
  created_at: string | null;
}

export interface CampaignMember {
  id: string;
  eligibility: string;
  policy_decision_id: string | null;
  created_at: string | null;
  contact: Contact;
}

export interface Outreach {
  id: string;
  campaign_contact_id: string;
  state: string;
  rfc_message_id: string;
  provider_message_id: string | null;
  thread_id: string | null;
  followup_count: number;
  next_action_at: string | null;
  version: number;
  created_at: string | null;
  updated_at: string | null;
}

export interface Draft {
  id: string;
  outreach_id: string;
  stage: string;
  attachment_mode: string;
  attachment_sha256: string | null;
  origin: string;
  agent_run_id: string | null;
  qa_status: string;
  warnings: string[];
  content_hash: string;
  created_at: string | null;
}

export interface DraftQueueItem {
  draft: Draft;
  outreach: Outreach;
  contact: Contact;
  subject: string;
}

export interface Claim {
  id: string;
  claim_text: string;
  claim_type: string;
  hard_gated: boolean;
  source: string;
  source_date: string | null;
  verified_by_user: boolean;
  status: string;
  created_at: string | null;
}

export interface Approval {
  id: string;
  draft_id: string;
  decision: string;
  decided_by: string;
  expires_at: string | null;
  note: string | null;
  created_at: string | null;
}

export interface SyncDocument {
  id: string;
  external_id: string;
  title: string;
  sheet_tab: string;
  header_map: Record<string, string>;
  sync_state: string;
  last_sync_at: string | null;
  created_at: string | null;
}

export interface SyncDocumentRow {
  document: SyncDocument;
  mappings: number;
  pending: number;
  failed: number;
  conflicts: number;
}

export interface SyncConflict {
  id: string;
  document_id: string;
  row_mapping_id: string;
  external_row_id: string | null;
  field: string;
  sheet_value: string;
  platform_value: string;
  detected_at: string | null;
}

export interface SyncState {
  documents: SyncDocumentRow[];
  conflicts: SyncConflict[];
  resolutions: string[];
  matrix_default: Record<string, string>;
}

export interface SafetyControl {
  id: string;
  scope: string;
  scope_id: string | null;
  halted: boolean;
  reason: string;
  set_by: string;
  set_at: string | null;
  cleared_by: string | null;
  cleared_at: string | null;
}

export interface DlqItem {
  id: string;
  job_id: string;
  entity_id: string | null;
  queue: string;
  attempts: number;
  error_class: string;
  redacted_detail: string;
  state: string;
  suggested_action: string;
  first_failed_at: string | null;
}

export interface PausedThread {
  id: string;
  outreach_id: string | null;
  provider_thread_id: string;
  state: string;
  created_at: string | null;
  latest_inbound: {
    id: string;
    classification: string | null;
    classification_confidence: number | null;
    received_at: string | null;
  } | null;
}

export interface ControlsState {
  controls: SafetyControl[];
  dlq: DlqItem[];
  identities: Identity[];
  paused: PausedThread[];
}

export interface Alert {
  name: string;
  severity: string;
  detail: string;
  value: number;
  threshold: number;
}

export interface RecoveryRun {
  id: string;
  source_archive: string;
  state: string;
  steps: Array<Record<string, unknown>>;
  started_by: string;
  confirmed_by: string | null;
  resumed_by: string | null;
  started_at: string | null;
  reconciled_at: string | null;
  resumed_at: string | null;
  notes: string;
}

export interface ChecklistItem {
  step: string;
  done: boolean;
  at: string;
}

export interface RetentionReport {
  contact_cutoff: string;
  inbound_cutoff: string;
  contacts_due: number;
  contacts_redacted_total: number;
  inbound_due: number;
  import_rows_due: number;
  suppressions_active: number;
  [key: string]: unknown;
}

export interface OpsState {
  metrics: Record<string, number>;
  alerts: Alert[];
  recovery: RecoveryRun | null;
  checklist: ChecklistItem[];
  missing: string[];
  runs: RecoveryRun[];
  retention: RetentionReport;
  retention_policy: { contact_days: number; inbound_days: number };
}

export interface ImportSummary {
  batch_id: string;
  total: number;
  imported: number;
  duplicates: number;
  quarantined: Array<Record<string, unknown>>;
}

export interface CampaignsPayload {
  campaigns: Campaign[];
  templates: TemplateVersion[];
  identities: Identity[];
  contacts: Contact[];
  contact_count: number;
}

export interface CampaignDetailPayload {
  campaign: Campaign;
  members: CampaignMember[];
  outreaches: Outreach[];
  batches: CampaignBatch[];
  operations: Operation[];
}

export interface CampaignBatch {
  id: string;
  batch_no: number;
  state: string;
  attachment_mode: string;
  resume_version_id: string | null;
  selected_count: number;
  created_at: string | null;
}

export interface Operation {
  id: string;
  op_type: string;
  state: string;
  target_type: string | null;
  target_id: string | null;
  current_step: string | null;
  progress_done: number;
  progress_total: number | null;
  error_code: string | null;
  detail: Record<string, unknown>;
  created_at: string | null;
  finished_at: string | null;
}

export interface AuditEvent {
  id: string;
  actor: string;
  action: string;
  entity_type: string;
  entity_id: string;
  correlation: Record<string, unknown>;
  detail: Record<string, unknown>;
  created_at: string | null;
}

export interface SendAttempt {
  id: string;
  outreach_id: string;
  stage: string;
  result: string | null;
  error_class: string | null;
  gate_snapshot: Record<string, unknown>;
  created_at: string | null;
}

export interface DeliveryEvent {
  id: string;
  outreach_id: string;
  kind: string;
  provider: string;
  external_key: string;
  raw_ref: string | null;
  occurred_at: string | null;
}

export interface OutreachAuditPayload {
  outreach: Outreach;
  chain: AuditEvent[];
  attempts: SendAttempt[];
  delivery_events: DeliveryEvent[];
}

export interface Health {
  status: string;
  env: string;
  version: string;
  llm_mode: string;
  now: string;
}


export interface DraftDetail {
  draft: Draft;
  outreach: Outreach;
  contact: Contact;
  subject: string;
  body: string;
  claims: Claim[];
  decided: Approval | null;
}
