// Mirrors backend/claims/api/schemas.py, unless a section says otherwise.

export type ClaimStatus = "on_track" | "due_soon" | "stale" | "escalated";
export type WaitingOn = "handler" | "claimant" | "third_party";

export type StageInfo = { key: string; number: string; label: string };

export type Deadline = {
  kind: "appeal_filing" | "appeal_resolution" | "decision_notice";
  due_on: string;
  days_left: number;
};

export type ClaimCard = {
  claim_id: string;
  policyholder_name: string;
  handler_id: string | null;
  handler_name: string | null;
  stage: StageInfo;
  waiting_on: WaitingOn;
  status: ClaimStatus;
  reasons: string[];
  limit_business_days: number | null;
  business_days_used: number | null;
  stale_at: string | null;
  escalates_at: string | null;
  deadlines: Deadline[];
};

export type Pipeline = { stages: StageInfo[]; claims: ClaimCard[] };

export type DocumentLine = {
  type: string;
  name: string;
  required: boolean;
  status: "verified" | "pending" | "rejected" | "missing";
  reason: string | null;
  received_at: string | null;
};

export type TimelineEntry = {
  key: string;
  occurred_at: string;
  kind: string;
  actor: string;
  summary: string;
};

// One event, opened from the timeline

export type EventEmail = {
  email_id: string;
  direction: "inbound" | "outbound";
  from_address: string;
  to_address: string;
  subject: string;
  body: string;
  sent_at: string;
  sent_automatically: boolean;
  attachments: { type: string; source_file: string; status: string }[];
};

export type EventDraft = {
  status: DraftStatus;
  to_address: string;
  subject: string;
  body: string;
  written_by_agent: boolean; // false for an email the handler wrote
  from_template: boolean;
  original_subject: string | null; // null when the first text wasn't recorded
  original_body: string | null;
  edited: boolean | null;
  handler_notes: string[];
};

/** From our own records. */
export type EventRecord = { key: string; emails: EventEmail[]; draft: EventDraft | null; has_trace: boolean };

/** One question to the AI model, as Langfuse recorded it. */
export type LlmCall = {
  step: string;
  model: string | null;
  seconds: number;
  tokens: number;
  cost_usd: number;
  error: string | null;
  instructions: string | null;
  facts: unknown;
  answer: unknown;
};

export type TracedRun = {
  trace_id: string;
  reason: string;
  started_at: string; // real time
  seconds: number;
  failed: boolean;
  error: string | null;
  url: string | null;
  calls: LlmCall[];
};

/** `missing` counts linked runs that Langfuse doesn't have, or not yet. */
export type EventTrace = { runs: TracedRun[]; missing: number };

/** Something nobody has settled yet. */
export type OpenItem = {
  item_id: string;
  kind: "promise" | "question";
  owed_by: WaitingOn;
  text: string;
  source_id: string; // the email ID or timeline key it comes from
  opened_at: string;
};

export type ClaimDetail = {
  card: ClaimCard;
  closed_at: string | null;
  stage_entered_at: string;
  clock_started_at: string;
  policy_number: string | null;
  loss_date: string | null;
  circumstances: string[];
  contacts: { name: string; email: string; party: WaitingOn; verified: boolean }[];
  brief: string | null;
  open_items: OpenItem[];
  documents: DocumentLine[];
  timeline: TimelineEntry[];
  findings: Findings;
  step: ClaimStep | null; // null once the claim is closed
  pending: DraftToApprove[];
  agent: AgentState;
  agent_error: string | null;
};

export type Decision = "approved" | "partially_approved" | "denied";
export type AppealOutcome = "upheld" | "overturned";

/** What people have recorded. Null means not recorded yet. */
export type Findings = {
  policy_active_on_loss_date: boolean | null;
  coverage_confirmed: boolean | null;
  liability_finding: string | null;
  recommended_amount: number | null; // internal
  decision: Decision | null;
  decision_reason: string | null;
  approved_amount: number | null;
  appeal_outcome: AppealOutcome | null;
};

export type HandlerRow = {
  user_id: string;
  name: string;
  open_claims: number;
  by_status: Record<ClaimStatus, number>;
  average_response_business_days: number | null;
  unanswered_emails: number;
};

export type Change = {
  claim_id: string;
  policyholder_name: string;
  handler_id: string | null;
  status: ClaimStatus;
  occurred_at: string;
  reason: string;
};

export type NewEmail = { from_address: string; subject: string; body: string };
export type InboxEmail = NewEmail & { email_id: string; sent_at: string };

// Mirrors backend/claims/agent/activity.py.
export type AgentRun = {
  trace_id: string;
  reason: string;
  started_at: string;
  seconds: number;
  failed: boolean;
  error: string | null;
  cost_usd: number;
  tokens: number;
  steps: {
    name: string;
    started_at: string;
    seconds: number;
    model: string | null; // null when the step made no LLM call
    tokens: number;
    cost_usd: number;
    error: string | null;
  }[];
  passages: { source: string; section: string; score: number }[];
  url: string | null;
};
export type ClaimActivity = { claim_id: string; runs: AgentRun[]; cost_usd: number };

export type Limits = {
  stage_limits_business_days: Record<string, number>;
  manager_alert_business_days: number;
};

export type SimulatorState = { now: string; limits: Limits };

/** Only on the public demo, which has a fixed AI budget. Mirrors `DemoBudget` in `claims/api/demo.py`. */
export type DemoBudget = { spent_usd: number; limit_usd: number; agent_on: boolean };
export type SimulatorUpdate = SimulatorState & { changes: Change[]; follow_ups_sent: number };

// People

export type Person = { user_id: string; name: string };
export type TeamInfo = { name: string; auto_send_enabled: boolean; manager: Person; handlers: Person[] };

// Approvals. Mirrors backend/claims/approvals/queues.py and backend/claims/models/records.py.

export type DraftStatus = "awaiting_handler" | "awaiting_manager" | "approved" | "sent" | "rejected" | "outdated";

export type EmailDraft = {
  draft_id: string;
  claim_id: string;
  type: string;
  to_address: string;
  subject: string;
  body: string;
  route: "send" | "handler" | "handler_then_manager" | "do_not_send";
  route_reasons: string[];
  status: DraftStatus;
  created_at: string;
  handler_approved_by: string | null;
  manager_approved_by: string | null;
  handler_notes: string[]; // never part of the email
  is_letter: boolean; // the official decision or final letter
};

export type Email = {
  email_id: string;
  claim_id: string | null;
  direction: "inbound" | "outbound";
  from_address: string;
  to_address: string;
  subject: string;
  body: string;
  sent_at: string;
};

/** A passage from the policy documents that the agent searched before writing a draft. */
export type PolicyPassage = {
  source: string; // the policy document's file name
  section: string;
  text: string;
  score: number | null; // higher is a closer match
};

export type DraftToApprove = {
  draft: EmailDraft;
  policyholder_name: string;
  handler_name: string | null;
  answers: Email[]; // oldest first
  notes: string[]; // why the manager sent it back, oldest first
  moved_since: boolean; // the claim changed stage after this was written
  passages: PolicyPassage[]; // what the agent read in the policies before writing it, closest first
};

export type MoveToConfirm = {
  proposal_key: string;
  claim_id: string;
  policyholder_name: string;
  from_stage: string;
  to_stage: string;
  evidence: string;
  confidence: number;
  proposed_at: string;
};

export type ClaimDocument = {
  document_id: string;
  claim_id: string;
  type: string;
  source_file: string;
  received_at: string;
  verification: "verified" | "pending" | "rejected";
  verification_reason: string | null;
  fields: Record<string, { value: unknown; confidence: number }>;
  text: string;
};

// What a claim needs from a person. Mirrors backend/claims/approvals/steps.py and the actions in schemas.py.

/** From the agent. Which answer it gives depends on the stage. */
export type Suggestion = {
  policy_active?: boolean | null;
  covered?: boolean | null;
  finding?: string | null;
  amount?: number | null;
  evidence: string[];
  check_first: string[];
};

export type StepKind =
  | "assign" | "details" | "acknowledgement" | "coverage" | "documents" | "liability" | "damage" | "amount"
  | "decision" | "letter_facts" | "letter" | "appeal_wait" | "appeal" | "appeal_decision" | "move" | "close";

export type ClaimStep = {
  claim_id: string;
  policyholder_name: string;
  stage: string;
  kind: StepKind;
  owner: "handler" | "manager";
  owner_id: string | null;
  ready: boolean; // false when there is nothing to do but wait
  since: string;
  waiting_for: string | null;
  to_stage: string | null;
  needs: string[];
  suggestion: Suggestion | null;
  suggested_handler_id: string | null;
  recommendation: {
    key: string;
    outcome: AppealOutcome;
    amount: number | null;
    reason: string;
    recommended_by: string;
    recommended_at: string;
  } | null;
  manager_note: string | null;
  can_request_documents: boolean;
};

export type ClaimAction =
  | { action: "assign"; handler_id: string }
  | { action: "details"; policy_number?: string; loss_date?: string }
  | { action: "coverage"; policy_active: boolean; covered: boolean; reason?: string }
  | { action: "liability"; finding: string }
  | { action: "amount"; amount: string }
  | { action: "decision"; decision: Decision; reason?: string; amount?: string }
  | { action: "letter_facts"; reason?: string; amount?: string }
  | { action: "appeal"; outcome: AppealOutcome; reason: string; amount?: string }
  | { action: "appeal_decision"; recommendation_key: string; approved: boolean; note?: string }
  | { action: "move"; to_stage: string; reason?: string }
  | { action: "close" }
  | { action: "note"; text: string; is_call: boolean; waiting_on?: WaitingOn }
  | { action: "email"; to_address: string; subject: string; body: string; waiting_on?: WaitingOn };

export type ActionResult = { stage: StageInfo; closed: boolean; email: DraftStatus | null };

export type NewClaim = {
  name: string;
  policy_number: string | null;
  vin: string | null;
  loss_date: string | null;
  circumstances: string[];
};
export type NewClaimGuess = Omit<NewClaim, "name"> & { name: string | null };

export type DocumentToCheck = { policyholder_name: string; document: ClaimDocument };
export type Queue = { drafts: DraftToApprove[]; moves: MoveToConfirm[]; documents: DocumentToCheck[]; steps: ClaimStep[] };

export type DraftDecision = {
  user_id: string;
  approved: boolean;
  note?: string;
  subject?: string;
  body?: string;
  waiting_on?: WaitingOn;
};

export type SentEmail = {
  email_id: string;
  claim_id: string;
  policyholder_name: string;
  handler_name: string | null;
  email_type: string;
  to_address: string;
  subject: string;
  body: string;
  sent_at: string;
};

// Demo mailbox

export type AgentState = "idle" | "working" | "failed";

export type MailboxEntry = {
  claim_id: string;
  name: string;
  address: string;
  stage: StageInfo;
  last_subject: string | null;
  last_text: string | null;
  last_at: string | null;
  unread_by_agent: number;
  drafts_waiting: number;
  agent: AgentState;
};

export type Reading = {
  summary: string;
  sensitive_topics: string[];
  next_actor: WaitingOn;
  unsure: boolean;
  is_automated: boolean;
};

export type MailboxMessage = {
  email_id: string;
  direction: "inbound" | "outbound"; // inbound is from the claimant
  from_name: string;
  subject: string;
  body: string;
  sent_at: string;
  sent_automatically: boolean;
  processed: boolean; // false while it waits for the agent
  reading: Reading | null;
};

export type Conversation = {
  claim_id: string;
  contact: { name: string; email: string; party: WaitingOn; verified: boolean };
  stage: StageInfo;
  handler: Person | null;
  agent: AgentState;
  agent_error: string | null;
  messages: MailboxMessage[]; // oldest first
  pending: DraftToApprove[];
};

// Swarm. Mirrors backend/claims/swarm/service.py.

export type JobState = "queued" | "working" | "done" | "waiting" | "busy" | "failed";

export type JobProgress = {
  claim_id: string;
  reason: string;
  state: JobState;
  started_after: number | null; // seconds from the start of the run
  seconds: number | null;
  tokens: number;
  cost_usd: number;
  error: string | null;
};

export type SwarmProgress = {
  running: boolean;
  started_at: string | null;
  finished_at: string | null;
  max_concurrency: number;
  jobs: JobProgress[];
  unmatched_emails: number;
  error: string | null;
};

export type RunSummary = {
  started_at: string;
  seconds: number;
  max_concurrency: number;
  claims: number;
  failed: number;
  tokens: number;
  cost_usd: number;
};

export type SwarmView = {
  model: string;
  waiting_emails: number;
  waiting_claims: number;
  current: SwarmProgress;
  history: RunSummary[];
};

export type RunEmail = { email_id: string; subject: string; body: string; sent_at: string };

/** What the latest run did on one claim. */
export type ReviewItem = {
  claim_id: string;
  policyholder_name: string;
  stage: StageInfo;
  handler: Person | null;
  error: string | null;
  received: RunEmail[]; // oldest first
  sent: RunEmail[];
  pending: DraftToApprove[];
};
