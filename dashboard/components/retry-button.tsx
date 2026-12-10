"use client";

import { useState, useTransition } from "react";

import { retryClaim } from "@/app/actions";

export function RetryButton({ claimId }: { claimId: string }) {
  const [error, setError] = useState<string | null>(null);
  const [pending, start] = useTransition();
  const retry = () => start(async () => setError((await retryClaim(claimId)).error));
  return (
    <>
      <button className="button" onClick={retry} disabled={pending}>{pending ? "Starting…" : "Try again"}</button>
      {error && <p role="alert" className="error">{error}</p>}
    </>
  );
}
