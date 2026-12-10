"use client";

import { useRouter } from "next/navigation";
import { startTransition } from "react";

export default function ErrorPage({ reset }: { error: Error; reset: () => void }) {
  const router = useRouter();
  const retry = () =>
    startTransition(() => {
      router.refresh();
      reset();
    });
  return (
    <div className="message">
      <h1>Claims couldn&apos;t be loaded</h1>
      <p>The dashboard can&apos;t get an answer from the claims API. Check that it is running, then try again.</p>
      <button onClick={retry}>Try again</button>
    </div>
  );
}
