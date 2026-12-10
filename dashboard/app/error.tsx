"use client";

import { useRouter } from "next/navigation";
import { startTransition, useEffect, useEffectEvent } from "react";

const RETRY_MS = 5000;

export default function ErrorPage({ retry }: { error: unknown; retry: () => void }) {
  const router = useRouter();
  const tryAgain = () =>
    startTransition(() => {
      router.refresh(); // the top bar is outside this boundary, and it dropped its controls too
      retry();
    });
  const onTick = useEffectEvent(tryAgain);
  useEffect(() => {
    const timer = setInterval(onTick, RETRY_MS);
    return () => clearInterval(timer);
  }, []);

  return (
    <div className="message">
      <h1>Claims couldn&apos;t be loaded</h1>
      <p>
        The dashboard can&apos;t get an answer from the claims API. Check that it is running. This page tries again every
        few seconds.
      </p>
      <button className="button primary" onClick={tryAgain}>Try again now</button>
    </div>
  );
}
