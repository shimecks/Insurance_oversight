// Mirrors backend/claims/api/schemas.py.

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
  documents: DocumentLine[];
  timeline: TimelineEntry[];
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
export type SimulatorUpdate = SimulatorState & { changes: Change[] };
