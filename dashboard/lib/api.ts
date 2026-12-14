import "server-only";

import { cache } from "react";

import type {
  ActionResult,
  ClaimAction,
  ClaimActivity,
  ClaimDetail,
  Conversation,
  DemoBudget,
  DraftDecision,
  EmailDraft,
  HandlerRow,
  InboxEmail,
  Limits,
  MailboxEntry,
  NewClaim,
  NewClaimGuess,
  NewEmail,
  Pipeline,
  Queue,
  ReviewItem,
  SentEmail,
  SimulatorState,
  SimulatorUpdate,
  SwarmView,
  TeamInfo,
} from "./types";

const API_URL = process.env.API_URL ?? "http://127.0.0.1:8000";

/** `detail` is set when the API explains the problem in words that are safe to show. */
export class ApiError extends Error {
  constructor(readonly status: number, url: string, readonly detail: string | null) {
    super(`The claims API answered ${status} for ${url}${detail ? `: ${detail}` : ""}`);
  }
}

const ask = (path: string, init?: RequestInit) => fetch(`${API_URL}${path}`, { cache: "no-store", ...init });

async function read<T>(response: Response): Promise<T> {
  if (!response.ok) {
    const body = await response.json().catch(() => null);
    throw new ApiError(response.status, response.url, typeof body?.detail === "string" ? body.detail : null);
  }
  return response.status === 204 ? (undefined as T) : response.json();
}

const get = async <T>(path: string) => read<T>(await ask(path));

const send = async <T>(method: string, path: string, body?: unknown) =>
  read<T>(
    await ask(path, { method, headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) }),
  );

/** Returns null when the API answers with one of these statuses. */
async function getUnless<T>(statuses: number[], path: string): Promise<T | null> {
  const response = await ask(path);
  return statuses.includes(response.status) ? null : read<T>(response);
}

const id = encodeURIComponent;

// Cached for one request, because the header, the page and the role check can all need them.
export const getTeam = cache(() => get<TeamInfo>("/team"));
export const getQueue = cache((userId: string) => get<Queue>(`/queue?user_id=${id(userId)}`));
export const getUnmatched = cache(() => get<InboxEmail[]>("/unmatched"));
export const getInbox = cache(() => get<InboxEmail[]>("/inbox"));
export const getPipeline = cache(() => get<Pipeline>("/claims"));

export const getHandlers = () => get<HandlerRow[]>("/handlers");
export const getSimulator = () => get<SimulatorState>("/simulator");
/** Null except on the public demo. */
export const getDemoBudget = () => getUnless<DemoBudget>([404], "/demo");
export const advanceClock = (days: number) => send<SimulatorUpdate>("POST", "/simulator/advance", { days });
export const saveLimits = (limits: Limits) => send<SimulatorUpdate>("PUT", "/simulator/limits", limits);
export const resetSimulator = () => send<SimulatorState>("POST", "/simulator/reset");
export const sendToInbox = (email: NewEmail) => send<InboxEmail>("POST", "/inbox", email);

/** Null when there is no such claim. */
export const getClaim = (claimId: string) => getUnless<ClaimDetail>([404], `/claims/${id(claimId)}`);

/** Null when Langfuse is off or can't be reached. */
export const getActivity = (claimId: string) => getUnless<ClaimActivity>([503], `/claims/${id(claimId)}/activity`);

export const actOnClaim = (claimId: string, userId: string, action: ClaimAction) =>
  send<ActionResult>("POST", `/claims/${id(claimId)}/actions`, { user_id: userId, do: action });
export const askAgent = (claimId: string) => send<void>("POST", `/claims/${id(claimId)}/agent`);
/** The agent searches the policies and drafts it in the background. The draft then waits on the claim page. */
export const askForDraft = (claimId: string, body: { user_id: string; to_address: string; instruction?: string }) =>
  send<void>("POST", `/claims/${id(claimId)}/draft`, body);

export const decideDraft = (draftId: string, decision: DraftDecision) =>
  send<EmailDraft>("POST", `/drafts/${id(draftId)}/decision`, decision);
export const decideMove = (claimId: string, body: { user_id: string; proposal_key: string; approved: boolean }) =>
  send<unknown>("POST", `/claims/${id(claimId)}/move`, body);
export const decideDocument = (
  claimId: string,
  documentId: string,
  body: { user_id: string; verified: boolean; reason?: string },
) => send<unknown>("POST", `/claims/${id(claimId)}/documents/${id(documentId)}`, body);
export const fileEmail = (emailId: string, claimId: string) =>
  send<void>("POST", `/unmatched/${id(emailId)}/file`, { claim_id: claimId });

export const readUnmatched = (emailId: string) => send<NewClaimGuess>("POST", `/unmatched/${id(emailId)}/read`);
export const openClaim = (emailId: string, userId: string, claim: NewClaim) =>
  send<{ claim_id: string }>("POST", `/unmatched/${id(emailId)}/claim`, { user_id: userId, ...claim });

export const getSent = () => get<SentEmail[]>("/sent");
export const setAutoSend = (enabled: boolean) => send<TeamInfo>("PUT", "/team/auto-send", { enabled });

export type ClaimantMessage = { subject: string; body: string; documents: string[] };

export const getMailbox = () => get<MailboxEntry[]>("/mailbox");
/** Null when the claim doesn't exist, is closed or has no claimant. */
export const getConversation = (claimId: string) =>
  getUnless<Conversation>([404, 409], `/mailbox/${id(claimId)}`);
export const sendAsClaimant = (claimId: string, message: ClaimantMessage) =>
  send<Conversation>("POST", `/mailbox/${id(claimId)}`, message);

/** An email from someone who has no claim yet. */
export const sendAsSomeoneNew = (email: NewEmail) => send<InboxEmail>("POST", "/mailbox", email);
export const retryClaim = (claimId: string) => send<Conversation>("POST", `/mailbox/${id(claimId)}/retry`);

export const getSwarm = () => get<SwarmView>("/swarm");
export const getRunReview = () => get<ReviewItem[]>("/swarm/review");
/** Runs every waiting claim if `claims` is null. */
export const startSwarm = (agents: number, claims: number | null) =>
  send<SwarmView>("POST", "/swarm/run", { max_concurrency: agents, max_claims: claims });

/** Passes the API's answer on as it is, so the page can tell "Langfuse is off" from "no such event". */
async function relay(path: string): Promise<Response> {
  const response = await ask(path);
  return new Response(response.body, {
    status: response.status,
    headers: { "Content-Type": "application/json", "Cache-Control": "no-store" },
  });
}

export const askForEvent = (claimId: string, key: string) =>
  relay(`/claims/${id(claimId)}/event?key=${id(key)}`);
export const askForEventTrace = (claimId: string, key: string) =>
  relay(`/claims/${id(claimId)}/event/trace?key=${id(key)}`);
