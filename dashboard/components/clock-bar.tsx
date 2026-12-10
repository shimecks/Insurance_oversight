"use client";

import { useActionState } from "react";

import { moveClock, type UpdateState } from "@/app/actions";
import { formatLongDay } from "@/lib/format";

import { Changes } from "./changes";

const START: UpdateState = { result: null, error: null };

/** `handlerId` limits the summary to one handler's claims. */
export function ClockBar({ now, handlerId }: { now: string; handlerId: string | null }) {
  const [state, action, pending] = useActionState(moveClock, START);
  const changes = state.result?.changes.filter((change) => !handlerId || change.handler_id === handlerId);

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
        {!pending && changes && <Changes key={state.result?.now} changes={changes} />}
      </div>
    </section>
  );
}
