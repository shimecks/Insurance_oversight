import "server-only";

import type { AdvanceResult, ClaimDetail, HandlerRow, Pipeline, Simulator } from "./types";

const API_URL = process.env.API_URL ?? "http://127.0.0.1:8000";

async function call<T>(path: string, init?: RequestInit): Promise<T> {
  const response = await fetch(`${API_URL}${path}`, { cache: "no-store", ...init });
  if (!response.ok) throw new Error(`The claims API answered ${response.status} for ${path}`);
  return response.json();
}

const post = (body?: unknown): RequestInit => ({
  method: "POST",
  headers: { "Content-Type": "application/json" },
  body: JSON.stringify(body ?? {}),
});

export const getPipeline = () => call<Pipeline>("/claims");
export const getHandlers = () => call<HandlerRow[]>("/handlers");
export const getSimulator = () => call<Simulator>("/simulator");
export const advanceClock = (days: number) => call<AdvanceResult>("/simulator/advance", post({ days }));
export const resetSimulator = () => call<Simulator>("/simulator/reset", post());

/** Returns null when there is no such claim. */
export async function getClaim(id: string): Promise<ClaimDetail | null> {
  const response = await fetch(`${API_URL}/claims/${encodeURIComponent(id)}`, { cache: "no-store" });
  if (response.status === 404) return null;
  if (!response.ok) throw new Error(`The claims API answered ${response.status} for claim ${id}`);
  return response.json();
}
