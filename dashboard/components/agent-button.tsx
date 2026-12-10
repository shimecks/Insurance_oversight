"use client";

import { askAgent } from "@/app/actions";

import { useDecision } from "./use-decision";

/** Have the agent do the current stage's work again, such as a new suggestion or letter. */
export function AgentButton({ claimId, label }: { claimId: string; label: string }) {
  const { decide, pending, error } = useDecision();
  return (
    <>
      <button
        type="button"
        className="button"
        onClick={() => decide(() => askAgent(claimId), "The agent is working on it")}
        disabled={pending}
      >
        {pending ? "Starting…" : label}
      </button>
      {error && <p role="alert" className="error">{error}</p>}
    </>
  );
}
