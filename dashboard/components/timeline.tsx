"use client";

import { useEffect, useId, useRef, useState } from "react";

import { formatMoment, humanize } from "@/lib/format";
import type { TimelineEntry } from "@/lib/types";

import { EventPanel } from "./event-panel";
import { EventIcon, Icon } from "./icons";
import styles from "./timeline.module.css";

/** A claim's history. Opening an event shows the email behind it, and what the agent read and answered. */
export function Timeline({ claimId, events }: { claimId: string; events: TimelineEntry[] }) {
  const [open, setOpen] = useState<TimelineEntry | null>(null);
  return (
    <>
      <ol className={styles.timeline}>
        {events.map((event) => (
          <li key={event.key} className={event.kind === "alert" ? styles.alert : undefined}>
            <button type="button" className={styles.event} aria-haspopup="dialog" onClick={() => setOpen(event)}>
              <span className={styles.icon}><EventIcon kind={event.kind} /></span>
              <span className={styles.what}>
                <span className={styles.summary}>{event.summary}</span>
                <span className="note block">{humanize(event.kind)}, {event.actor}</span>
              </span>
              <time dateTime={event.occurred_at} className="note">{formatMoment(event.occurred_at)}</time>
            </button>
          </li>
        ))}
      </ol>
      {open && <EventDialog key={open.key} claimId={claimId} event={open} onClose={() => setOpen(null)} />}
    </>
  );
}

type DialogProps = { claimId: string; event: TimelineEntry; onClose: () => void };

/** A native dialog: Escape closes it, the keyboard stays inside, and focus goes back to the event afterwards. */
function EventDialog({ claimId, event, onClose }: DialogProps) {
  const dialog = useRef<HTMLDialogElement>(null);
  const title = useId();
  useEffect(() => {
    if (!dialog.current?.open) dialog.current?.showModal();
  }, []);

  return (
    <dialog
      ref={dialog}
      className={styles.dialog}
      aria-labelledby={title}
      onClose={onClose}
      onClick={(click) => { if (click.target === click.currentTarget) click.currentTarget.close(); }}
    >
      <div className={styles.sheet}>
        <header className={styles.head}>
          <div>
            <h2 id={title}>{event.summary}</h2>
            <p className="note">{humanize(event.kind)}, {event.actor}, {formatMoment(event.occurred_at)}</p>
          </div>
          <button type="button" className="button" onClick={() => dialog.current?.close()}>
            <Icon name="cross" size={14} /> Close
          </button>
        </header>
        <EventPanel claimId={claimId} eventKey={event.key} />
      </div>
    </dialog>
  );
}
