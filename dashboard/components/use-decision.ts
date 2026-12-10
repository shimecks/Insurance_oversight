"use client";

import { useRouter } from "next/navigation";
import { useState, useTransition } from "react";

import type { Outcome } from "@/app/actions";

import { useNotify } from "./notices";

/**
 * Runs one decision at a time. Shows `done` when it worked, and returns the error when it didn't.
 * `next` opens another page once it worked, such as the next item in a queue.
 */
export function useDecision(next?: string) {
  const router = useRouter();
  const [error, setError] = useState<string | null>(null);
  const [pending, start] = useTransition();
  const notify = useNotify();
  const decide = <T>(change: () => Promise<Outcome<T>>, done: string | ((result: T) => string)) =>
    start(async () => {
      const { result, error: problem } = await change();
      setError(problem);
      if (problem) return;
      notify(typeof done === "string" ? done : done(result as T));
      if (next) router.push(next, { scroll: false });
    });
  return { decide, pending, error };
}
