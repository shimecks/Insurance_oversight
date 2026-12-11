"use server";

import { refresh } from "next/cache";
import { cookies } from "next/headers";
import { redirect } from "next/navigation";

import * as api from "@/lib/api";
import { ROLE_COOKIE } from "@/lib/role";
import type {
  ActionResult,
  ClaimAction,
  DraftDecision,
  DraftStatus,
  NewClaim,
  NewClaimGuess,
  NewEmail,
  SimulatorUpdate,
} from "@/lib/types";

/** `error` is null when it worked. */
export type Outcome<T = null> = { result: T | null; error: string | null };

/** Run one change, then redraw the page. `fallback` is shown when the API gives no reason of its own. */
async function attempt<T>(change: () => Promise<T>, fallback: string): Promise<Outcome<T>> {
  try {
    const result = await change();
    refresh();
    return { result, error: null };
  } catch (error) {
    console.error(error);
    const detail = error instanceof api.ApiError ? error.detail : null;
    if (detail) refresh(); // the page was probably out of date
    return { result: null, error: detail ?? fallback };
  }
}

const CHECK_API = "Check that the claims API is running, then try again.";

export type UpdateState = Outcome<SimulatorUpdate>;

export const moveClock = async (_previous: UpdateState, form: FormData): Promise<UpdateState> =>
  attempt(() => api.advanceClock(Number(form.get("step"))), `The clock didn't move. ${CHECK_API}`);

export const resetDemo = async (): Promise<Outcome> =>
  attempt(async () => {
    await api.resetSimulator();
    return null;
  }, `The demo wasn't reset. ${CHECK_API}`);

export async function changeLimits(_previous: UpdateState, form: FormData): Promise<UpdateState> {
  const stages = [...form.entries()].filter(([name]) => name.startsWith("stage:"));
  return attempt(
    () =>
      api.saveLimits({
        stage_limits_business_days: Object.fromEntries(
          stages.map(([name, days]) => [name.slice("stage:".length), Number(days)]),
        ),
        manager_alert_business_days: Number(form.get("manager")),
      }),
    "The limits weren't saved. Use whole days of 1 or more, then try again.",
  );
}

export type EmailState = { addedId: string | null; error: string | null; values: NewEmail | null };

export async function addEmail(_previous: EmailState, form: FormData): Promise<EmailState> {
  const values = {
    from_address: String(form.get("from_address")),
    subject: String(form.get("subject")),
    body: String(form.get("body")),
  };
  const { result, error } = await attempt(() => api.sendToInbox(values), `The email wasn't added. Check the address. ${CHECK_API}`);
  return { addedId: result?.email_id ?? null, error, values: error ? values : null };
}

export async function switchRole(form: FormData) {
  (await cookies()).set(ROLE_COOKIE, String(form.get("role")), { httpOnly: true, sameSite: "lax" });
  const returnTo = String(form.get("return_to") ?? "/");
  redirect(/^\/(?![/\\])/.test(returnTo) ? returnTo : "/"); // only to a page of this dashboard
}

// Taking a claim through its stages

export const actOnClaim = async (
  claimId: string,
  userId: string,
  action: ClaimAction,
): Promise<Outcome<ActionResult>> =>
  attempt(() => api.actOnClaim(claimId, userId, action), `Nothing was saved. Check what you entered. ${CHECK_API}`);

export const askAgent = async (claimId: string): Promise<Outcome> =>
  attempt(async () => {
    await api.askAgent(claimId);
    return null;
  }, `The agent didn't start. ${CHECK_API}`);

export const askForDraft = async (
  claimId: string,
  request: { user_id: string; to_address: string; instruction?: string },
): Promise<Outcome> =>
  attempt(async () => {
    await api.askForDraft(claimId, request);
    return null;
  }, `The agent didn't start. ${CHECK_API}`);

export const readUnmatched = async (emailId: string): Promise<Outcome<NewClaimGuess>> =>
  attempt(() => api.readUnmatched(emailId), `The agent couldn't read this email. ${CHECK_API}`);

export const openClaim = async (emailId: string, userId: string, claim: NewClaim): Promise<Outcome<string>> =>
  attempt(
    async () => (await api.openClaim(emailId, userId, claim)).claim_id,
    `The claim wasn't opened. Check what you entered. ${CHECK_API}`,
  );

// Approvals

export const decideDraft = async (draftId: string, decision: DraftDecision): Promise<Outcome<DraftStatus>> =>
  attempt(async () => (await api.decideDraft(draftId, decision)).status, `Your decision wasn't saved. ${CHECK_API}`);

export const decideMove = async (
  claimId: string,
  decision: { user_id: string; proposal_key: string; approved: boolean },
): Promise<Outcome> =>
  attempt(async () => {
    await api.decideMove(claimId, decision);
    return null;
  }, `Your decision wasn't saved. ${CHECK_API}`);

export const decideDocument = async (
  claimId: string,
  documentId: string,
  decision: { user_id: string; verified: boolean; reason?: string },
): Promise<Outcome> =>
  attempt(async () => {
    await api.decideDocument(claimId, documentId, decision);
    return null;
  }, `Your decision wasn't saved. ${CHECK_API}`);

export const fileEmail = async (emailId: string, claimId: string): Promise<Outcome> =>
  attempt(async () => {
    await api.fileEmail(emailId, claimId);
    return null;
  }, `The email wasn't filed. ${CHECK_API}`);

export const setAutoSend = async (enabled: boolean): Promise<Outcome> =>
  attempt(async () => {
    await api.setAutoSend(enabled);
    return null;
  }, `The setting wasn't changed. ${CHECK_API}`);

// Demo mailbox and swarm

export const sendAsClaimant = async (
  claimId: string,
  message: api.ClaimantMessage,
): Promise<Outcome> =>
  attempt(async () => {
    await api.sendAsClaimant(claimId, message);
    return null;
  }, `The email wasn't sent. ${CHECK_API}`);

export const sendAsSomeoneNew = async (email: NewEmail): Promise<Outcome> =>
  attempt(async () => {
    await api.sendAsSomeoneNew(email);
    return null;
  }, `The email wasn't sent. Check the address. ${CHECK_API}`);

export const retryClaim = async (claimId: string): Promise<Outcome> =>
  attempt(async () => {
    await api.retryClaim(claimId);
    return null;
  }, `The agent didn't start. ${CHECK_API}`);

export const startSwarm = async (agents: number, claims: number | null): Promise<Outcome> =>
  attempt(async () => {
    await api.startSwarm(agents, claims);
    return null;
  }, `The agents didn't start. ${CHECK_API}`);
