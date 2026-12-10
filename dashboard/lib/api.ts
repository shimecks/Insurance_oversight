import "server-only";

import type { ClaimDetail, HandlerRow, Limits, Pipeline, SimulatorState, SimulatorUpdate } from "./types";

const API_URL = process.env.API_URL ?? "http://127.0.0.1:8000";

async function call<T>(path: string, init?: RequestInit): Promise<T> {
  const response = await fetch(`${API_URL}${path}`, { cache: "no-store", ...init });
  if (!response.ok) throw new Error(`The claims API answered ${response.status} for ${path}`);
  return response.json();
}

const send = (method: string, body?: unknown): RequestInit => ({
  method,
  headers: { "Content-Type": "application/json" },
  body: JSON.stringify(body),
});

export const getPipeline = () => call<Pipeline>("/claims");
export const getHandlers = () => call<HandlerRow[]>("/handlers");
export const getSimulator = () => call<SimulatorState>("/simulator");
export const advanceClock = (days: number) => call<SimulatorUpdate>("/simulator/advance", send("POST", { days }));
export const saveLimits = (limits: Limits) => call<SimulatorUpdate>("/simulator/limits", send("PUT", limits));
export const resetSimulator = () => call<SimulatorState>("/simulator/reset", send("POST"));

/** Returns null when there is no such claim. */
export async function getClaim(id: string): Promise<ClaimDetail | null> {
  const response = await fetch(`${API_URL}/claims/${encodeURIComponent(id)}`, { cache: "no-store" });
  if (response.status === 404) return null;
  if (!response.ok) throw new Error(`The claims API answered ${response.status} for claim ${id}`);
  return response.json();
}
