"use client";

import Link from "next/link";
import { useActionState } from "react";

import { moveClock, type ClockState } from "@/app/actions";
import { formatDay, formatLongDay, plural, STATUS_LABEL } from "@/lib/format";
import type { Change } from "@/lib/types";

const START: ClockState = { result: null, error: null };

function summarize(changes: Change[]): string {
  const count = (status: string) => changes.filter((change) => change.status === status).length;
  const parts = [
    count("due_soon") && `${count("due_soon")} now due soon`,
    count("stale") && `${count("stale")} went stale`,
    count("escalated") && `${count("escalated")} escalated`,
  ].filter(Boolean);
  return parts.length ? parts.join(", ") : "No claim changed status";
}

/** `handlerName` limits the summary to one handler's claims. */
export function ClockBar({ now, handlerName }: { now: string; handlerName: string | null }) {
  const [state, action, pending] = useActionState(moveClock, START);
  const changes = state.result?.changes.filter((c) => !handlerName || c.handler_name === handlerName);

  return (
    <section className="clock" aria-label="Simulated clock">
      <form action={action} className="clock-controls">
        <p className="clock-date">
          <span className="visually-hidden">Simulated date: </span>
          <time dateTime={now}>{formatLongDay(now)}</time>
        </p>
        <button name="step" value="1" disabled={pending}>Advance 1 day</button>
        <button name="step" value="7" disabled={pending}>Advance 1 week</button>
        <button name="step" value="reset" className="quiet" disabled={pending}>Reset demo</button>
      </form>
      <div role="status" className="clock-result">
        {pending && <p>Updating claims…</p>}
        {!pending && state.error && <p className="error">{state.error}</p>}
        {!pending && changes && changes.length === 0 && <p>{summarize(changes)}</p>}
        {!pending && changes && changes.length > 0 && (
          <details key={state.result?.now}>
            <summary>{summarize(changes)}</summary>
            <ul>
              {changes.map((change) => (
                <li key={`${change.claim_id}-${change.status}-${change.occurred_at}`}>
                  <span className={`status ${change.status}`}>{STATUS_LABEL[change.status]}</span>
                  <Link href={`/claims/${change.claim_id}`}>{change.policyholder_name}</Link>
                  <span>
                    {formatDay(change.occurred_at)}. {change.reason}
                  </span>
                </li>
              ))}
            </ul>
            <p className="note">{plural(changes.length, "change")} in this step</p>
          </details>
        )}
      </div>
    </section>
  );
}
