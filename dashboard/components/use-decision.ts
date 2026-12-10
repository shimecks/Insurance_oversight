"use client";

import { useState, useTransition } from "react";

import type { Outcome } from "@/app/actions";

import { useNotify } from "./notices";

/** Runs one decision at a time. Shows `done` when it worked, and returns the error when it didn't. */
export function useDecision() {
  const [error, setError] = useState<string | null>(null);
  const [pending, start] = useTransition();
  const notify = useNotify();
  const decide = (change: () => Promise<Outcome>, done: string) =>
    start(async () => {
      const outcome = await change();
      setError(outcome.error);
      if (!outcome.error) notify(done);
    });
  return { decide, pending, error };
}
