import "server-only";

import { cache } from "react";

import type {
  ClaimActivity,
  ClaimDetail,
  HandlerRow,
  InboxEmail,
  Limits,
  NewEmail,
  Pipeline,
  SimulatorState,
  SimulatorUpdate,
} from "./types";

const API_URL = process.env.API_URL ?? "http://127.0.0.1:8000";

const ask = (path: string, init?: RequestInit) => fetch(`${API_URL}${path}`, { cache: "no-store", ...init });

async function read<T>(response: Response): Promise<T> {
  if (!response.ok) throw new Error(`The claims API answered ${response.status} for ${response.url}`);
  return response.json();
}

const get = async <T>(path: string) => read<T>(await ask(path));

const send = async <T>(method: string, path: string, body?: unknown) =>
  read<T>(
    await ask(path, { method, headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) }),
  );

/** Returns null when the API answers with `status`. */
async function getUnless<T>(status: number, path: string): Promise<T | null> {
  const response = await ask(path);
  return response.status === status ? null : read<T>(response);
}

export const getPipeline = () => get<Pipeline>("/claims");
// Cached for one request, because the header, the page and the role check all need it.
export const getHandlers = cache(() => get<HandlerRow[]>("/handlers"));
export const getInbox = () => get<InboxEmail[]>("/inbox");
export const getSimulator = () => get<SimulatorState>("/simulator");
export const advanceClock = (days: number) => send<SimulatorUpdate>("POST", "/simulator/advance", { days });
export const saveLimits = (limits: Limits) => send<SimulatorUpdate>("PUT", "/simulator/limits", limits);
export const resetSimulator = () => send<SimulatorState>("POST", "/simulator/reset");
export const sendToInbox = (email: NewEmail) => send<InboxEmail>("POST", "/inbox", email);

/** Null when there is no such claim. */
export const getClaim = (id: string) => getUnless<ClaimDetail>(404, `/claims/${encodeURIComponent(id)}`);

/** Null when Langfuse is off or can't be reached. */
export const getActivity = (id: string) =>
  getUnless<ClaimActivity>(503, `/claims/${encodeURIComponent(id)}/activity`);
