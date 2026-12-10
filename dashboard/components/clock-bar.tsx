"use client";

import { useActionState } from "react";

import { moveClock, type UpdateState } from "@/app/actions";
import { formatLongDay, plural } from "@/lib/format";

import { Changes } from "./changes";
import { Icon } from "./icons";
import { ResetButton } from "./reset-button";
import styles from "./shell.module.css";

const START: UpdateState = { result: null, error: null };

/** `handlerId` limits the summary to one handler's claims. */
export function ClockBar({ now, handlerId }: { now: string; handlerId: string | null }) {
  const [state, action, pending] = useActionState(moveClock, START);
  const result = state.result?.now === now ? state.result : null; // a reset makes the last result out of date
  const changes = result?.changes.filter((change) => !handlerId || change.handler_id === handlerId);
  const followUps = result?.follow_ups_sent
    ? `${plural(result.follow_ups_sent, "follow-up")} sent${handlerId ? " across the team" : ""}`
    : undefined;

  return (
    <section className={styles.clock} aria-label="Simulated clock">
      <p className={styles.date} title="The demo runs on a simulated date">
        <Icon name="clock" />
        <span className="visually-hidden">Simulated date: </span>
        <time dateTime={now}>{formatLongDay(now)}</time>
      </p>
      <form action={action} className={styles.steps}>
        <button name="step" value="1" className="button" disabled={pending}>Advance 1 day</button>
        <button name="step" value="7" className="button" aria-label="Advance 1 week" disabled={pending}>1 week</button>
      </form>
      <ResetButton />
      <div role="status" className={styles.result}>
        {pending && <p>Updating claims…</p>}
        {!pending && state.error && <p className="error">{state.error}</p>}
        {!pending && changes && <Changes key={now} changes={changes} also={followUps} />}
      </div>
    </section>
  );
}
