"use client";

import { useState, useTransition } from "react";

import { resetDemo } from "@/app/actions";

import { useNotify } from "./notices";

/** Asks once, because a reset discards everything done in the demo. */
export function ResetButton() {
  const [asking, setAsking] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [pending, start] = useTransition();
  const notify = useNotify();

  const reset = () =>
    start(async () => {
      const outcome = await resetDemo();
      setError(outcome.error);
      setAsking(false);
      if (!outcome.error) notify("Demo reset to its original claims, emails and date");
    });

  if (!asking) {
    return (
      <span className="row">
        <button type="button" className="button plain" onClick={() => { setAsking(true); setError(null); }}>
          Reset demo
        </button>
        {error && <span role="alert" className="error note">{error}</span>}
      </span>
    );
  }
  return (
    <span className="row" role="group" aria-label="Reset the demo?">
      <button type="button" className="button danger" onClick={reset} disabled={pending} autoFocus>
        {pending ? "Resetting…" : "Discard all changes"}
      </button>
      <button type="button" className="button plain" onClick={() => setAsking(false)} disabled={pending}>Cancel</button>
    </span>
  );
}
