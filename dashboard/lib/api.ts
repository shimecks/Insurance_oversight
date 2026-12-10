import "server-only";

import { cache } from "react";

import type {
  ClaimActivity,
  ClaimDetail,
  Conversation,
  DraftDecision,
  EmailDraft,
  HandlerRow,
  InboxEmail,
  Limits,
  MailboxEntry,
  NewEmail,
  Pipeline,
  Queue,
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
export const advanceClock = (days: number) => send<SimulatorUpdate>("POST", "/simulator/advance", { days });
export const saveLimits = (limits: Limits) => send<SimulatorUpdate>("PUT", "/simulator/limits", limits);
export const resetSimulator = () => send<SimulatorState>("POST", "/simulator/reset");
export const sendToInbox = (email: NewEmail) => send<InboxEmail>("POST", "/inbox", email);

/** Null when there is no such claim. */
export const getClaim = (claimId: string) => getUnless<ClaimDetail>([404], `/claims/${id(claimId)}`);

/** Null when Langfuse is off or can't be reached. */
export const getActivity = (claimId: string) => getUnless<ClaimActivity>([503], `/claims/${id(claimId)}/activity`);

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

export const getSent = () => get<SentEmail[]>("/sent");
export const setAutoSend = (enabled: boolean) => send<TeamInfo>("PUT", "/team/auto-send", { enabled });

export const getMailbox = () => get<MailboxEntry[]>("/mailbox");
/** Null when the claim doesn't exist, is closed or has no claimant. */
export const getConversation = (claimId: string) =>
  getUnless<Conversation>([404, 409], `/mailbox/${id(claimId)}`);
export const sendAsClaimant = (claimId: string, message: { subject: string; body: string }) =>
  send<Conversation>("POST", `/mailbox/${id(claimId)}`, message);

export const retryClaim = (claimId: string) => send<Conversation>("POST", `/mailbox/${id(claimId)}/retry`);

export const getSwarm = () => get<SwarmView>("/swarm");
export const startSwarm = (agents: number) => send<SwarmView>("POST", "/swarm/run", { max_concurrency: agents });
