"use client";

import { useRouter } from "next/navigation";
import { useEffect, useTransition } from "react";

/** Redraw the page about once a second. Render it only while work is in progress. */
export function LiveRefresh() {
  const router = useRouter();
  const [pending, start] = useTransition();

  useEffect(() => {
    if (pending) return; // wait for the last redraw, so a slow API isn't flooded
    const timer = setTimeout(() => start(() => router.refresh()), 1000);
    return () => clearTimeout(timer);
  }, [pending, router]);

  return null;
}
