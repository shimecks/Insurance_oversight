import type { AppealOutcome, ClaimCard, ClaimStatus, Deadline, Decision, StepKind, WaitingOn } from "./types";

// Times are shown in the office's time zone, whatever the viewer's computer uses.
const TIME_ZONE = "America/New_York";

export const STATUSES: ClaimStatus[] = ["escalated", "stale", "due_soon", "on_track"];

export const STATUS_LABEL: Record<ClaimStatus, string> = {
  on_track: "On track",
  due_soon: "Due soon",
  stale: "Stale",
  escalated: "Escalated",
};

export const WAITING_LABEL: Record<WaitingOn, string> = {
  handler: "handler",
  claimant: "claimant",
  third_party: "third party",
};

export const DECISION_LABEL: Record<Decision, string> = {
  approved: "Approved",
  partially_approved: "Partly approved",
  denied: "Denied",
};

export const APPEAL_LABEL: Record<AppealOutcome, string> = {
  upheld: "Our decision stands",
  overturned: "Our decision was wrong",
};

export const STEP_TITLE: Record<StepKind, string> = {
  assign: "Assign a handler",
  details: "Fill in the claim's details",
  acknowledgement: "Acknowledge the claim",
  coverage: "Check the coverage",
  documents: "Collect the documents",
  liability: "Record who is liable",
  damage: "Confirm the damage",
  amount: "Recommend an amount",
  decision: "Decide the claim",
  letter_facts: "Complete the letter's facts",
  letter: "Send the letter",
  appeal_wait: "Wait for an appeal",
  appeal: "Review the appeal",
  appeal_decision: "Decide the appeal",
  move: "Confirm the next stage",
  close: "Close the claim",
};

const DEADLINE_LABEL: Record<Deadline["kind"], string> = {
  appeal_filing: "Appeal window",
  appeal_resolution: "Appeal decision",
  decision_notice: "Decision notice",
};

const shortDayFormat = new Intl.DateTimeFormat("en-US", { month: "short", day: "numeric", timeZone: TIME_ZONE });
const dayFormat = new Intl.DateTimeFormat("en-US", { dateStyle: "medium", timeZone: TIME_ZONE });
const longDayFormat = new Intl.DateTimeFormat("en-US", {
  weekday: "short",
  month: "short",
  day: "numeric",
  year: "numeric",
  timeZone: TIME_ZONE,
});
const momentFormat = new Intl.DateTimeFormat("en-US", {
  month: "short",
  day: "numeric",
  hour: "numeric",
  minute: "2-digit",
  timeZone: TIME_ZONE,
});
// A date with no time must not shift across time zones.
const dateOnlyFormat = new Intl.DateTimeFormat("en-US", { dateStyle: "medium", timeZone: "UTC" });

export const formatShortDay = (iso: string) => shortDayFormat.format(new Date(iso));
export const formatDay = (iso: string) => dayFormat.format(new Date(iso));
export const formatLongDay = (iso: string) => longDayFormat.format(new Date(iso));
export const formatMoment = (iso: string) => momentFormat.format(new Date(iso));
export const formatDateOnly = (date: string) => dateOnlyFormat.format(new Date(`${date}T00:00:00Z`));

export const humanize = (value: string) => {
  const text = value.replaceAll("_", " ");
  return text.charAt(0).toUpperCase() + text.slice(1);
};

export const plural = (count: number, noun: string) => `${count} ${noun}${count === 1 ? "" : "s"}`;

const round = (days: number) => Math.round(days * 10) / 10;

export const isPastLimit = (status: ClaimStatus) => status === "stale" || status === "escalated";

export function clockText(card: ClaimCard): string | null {
  if (card.business_days_used === null || card.limit_business_days === null) return null;
  return `${round(card.business_days_used)} of ${card.limit_business_days} days`;
}

export function deadlineText(deadline: Deadline): string {
  const { days_left: left } = deadline;
  const when =
    left < 0 ? `missed by ${plural(-left, "day")}` : left === 0 ? "due today" : `${plural(left, "day")} left`;
  return `${DEADLINE_LABEL[deadline.kind]}: ${when}`;
}

/** Share of the limit used. Only sorts cards; the status always comes from the API. */
export const urgency = (card: ClaimCard) =>
  card.business_days_used !== null && card.limit_business_days
    ? card.business_days_used / card.limit_business_days
    : 0;

export const formatSeconds = (value: number) =>
  value < 60 ? `${value < 10 ? value.toFixed(1) : Math.round(value)}s` : `${Math.floor(value / 60)}m ${Math.floor(value % 60)}s`;

export const formatCost = (usd: number) =>
  usd === 0 ? "$0" : usd < 0.0001 ? "under $0.0001" : `$${usd.toFixed(usd < 0.01 ? 4 : 3)}`;

const dollarFormat = new Intl.NumberFormat("en-US", {
  style: "currency",
  currency: "USD",
  trailingZeroDisplay: "stripIfInteger",
});
export const formatDollars = (value: number) => dollarFormat.format(value);

export const formatNumber = (value: number) => value.toLocaleString("en-US");

export const formatPercent = (share: number) => `${Math.round(share * 100)}%`;

const AGENT_ERROR: Record<string, string> = {
  OutOfCredit: "The AI model's account is out of credit. Add credit, then try again.",
  DemoBudgetSpent: "This demo's AI budget is used up, so the agent is off. Everything else still works.",
  ClaimBusy: "Someone else was working on this claim the whole time. Try again in a few minutes.",
};

/** The API gives the name of the error. The ones a person can act on are put in plain words. */
export const agentErrorText = (error: string) => AGENT_ERROR[error] ?? `Something went wrong (${error}).`;

export const firstName = (name: string) => name.split(" ")[0];
