"use client";

import { type ReactNode, useEffect, useRef, useState } from "react";

import styles from "./mailbox.module.css";

/** Keeps the newest message in view. `latest` changes whenever something is added at the end. */
export function Thread({ latest, children }: { latest: string; children: ReactNode }) {
  const box = useRef<HTMLDivElement>(null);
  useEffect(() => {
    const last = box.current?.querySelector<HTMLElement>("[data-newest]");
    if (!box.current || !last) return;
    // A letter taller than the pane starts at its top. Anything shorter sits at the bottom.
    const fits = last.offsetHeight < box.current.clientHeight;
    box.current.scrollTop = fits ? box.current.scrollHeight : last.offsetTop - 16;
  }, [latest]);
  return <div ref={box} className={styles.thread} tabIndex={0} role="region" aria-label="Messages">{children}</div>;
}

/** Counts up while the agent works, so a 20 second wait doesn't look stuck. */
export function Elapsed() {
  const [seconds, setSeconds] = useState(0);
  useEffect(() => {
    const timer = setInterval(() => setSeconds((value) => value + 1), 1000);
    return () => clearInterval(timer);
  }, []);
  return <span className="count" aria-hidden="true">{seconds}s</span>;
}
