"use client";

import { setAutoSend } from "@/app/actions";

import styles from "./sent.module.css";
import { useDecision } from "./use-decision";

/** The team's off switch. Only the manager can change it. */
export function AutoSendSwitch({ enabled, canChange }: { enabled: boolean; canChange: boolean }) {
  const { decide, pending, error } = useDecision();
  const change = () =>
    decide(
      () => setAutoSend(!enabled),
      enabled ? "Automatic emails are off. Every email now waits for a handler" : "Automatic emails are on",
    );

  return (
    <div className={styles.auto}>
      <div>
        <p id="auto-send"><strong>Automatic emails are {enabled ? "on" : "off"}</strong></p>
        <p className="note">
          {enabled ? "Receipts, document reminders and follow-ups go out alone." : "Every email waits for the handler."}
        </p>
      </div>
      {canChange && (
        <button
          role="switch"
          aria-checked={enabled}
          aria-label="Automatic emails"
          className={styles.switch}
          onClick={change}
          disabled={pending}
        >
          <span />
        </button>
      )}
      {error && <p role="alert" className="error">{error}</p>}
    </div>
  );
}
