import Link from "next/link";
import { notFound } from "next/navigation";
import { Suspense } from "react";

import { AgentActivity } from "@/components/agent-activity";
import { EventIcon, Icon, StatusIcon, type IconName } from "@/components/icons";
import { LimitGauge } from "@/components/limit-gauge";
import { StageTrack } from "@/components/stage-track";
import { getClaim, getPipeline, getSimulator } from "@/lib/api";
import {
  deadlineText,
  formatDateOnly,
  formatDay,
  formatMoment,
  humanize,
  STATUS_LABEL,
  WAITING_LABEL,
} from "@/lib/format";
import { currentHandlerId } from "@/lib/role";
import type { DocumentLine } from "@/lib/types";

import styles from "./claim.module.css";

const DOCUMENT_ICON: Record<DocumentLine["status"], IconName> = {
  verified: "check",
  pending: "clock",
  rejected: "cross",
  missing: "alert",
};

export async function generateMetadata({ params }: PageProps<"/claims/[id]">) {
  return { title: `${(await params).id} | Claims oversight` };
}

export default async function ClaimPage({ params }: PageProps<"/claims/[id]">) {
  const { id } = await params;
  const [claim, simulator, { stages }, ownId] = await Promise.all([
    getClaim(id),
    getSimulator(),
    getPipeline(),
    currentHandlerId(),
  ]);
  if (!claim) notFound();
  const { card } = claim;

  if (ownId && card.handler_id !== ownId) {
    return (
      <div className="message">
        <h1>This claim belongs to another handler</h1>
        <p>Handlers see only their own claims. Switch to the manager view to open it.</p>
        <Link href="/" className="button">Open the pipeline</Link>
      </div>
    );
  }

  const verb = (at: string, past: string, future: string) => (new Date(at) <= new Date(simulator.now) ? past : future);
  const facts: [string, string][] = [
    ["Stage", `${card.stage.number}. ${card.stage.label}, since ${formatDay(claim.stage_entered_at)}`],
    ["Handler", card.handler_name ?? "Not assigned yet"],
    ["Waiting on", humanize(WAITING_LABEL[card.waiting_on])],
    ["Policy", claim.policy_number ?? "Not known yet"],
    ["Loss date", claim.loss_date ? formatDateOnly(claim.loss_date) : "Not known yet"],
    ["Circumstances", claim.circumstances.map(humanize).join(", ") || "None recorded"],
  ];

  return (
    <div className={styles.claim}>
      <div className="page-head">
        <div>
          <h1>{card.policyholder_name}</h1>
          <p className="note">{card.claim_id}</p>
        </div>
        {!claim.closed_at && (
          <div className="row">
            {!ownId && (
              <Link href={`/inbox?claim=${card.claim_id}`} className="button">Add an email to the inbox</Link>
            )}
            <Link href={`/mailbox?claim=${card.claim_id}`} className="button">
              <Icon name="mailbox" /> Open the mailbox
            </Link>
          </div>
        )}
      </div>

      <StageTrack stages={stages} current={card.stage.key} />

      <section className={`${styles.verdict} ${card.status}`} aria-labelledby="why">
        <div>
          <h2 id="why">
            {claim.closed_at ? (
              `Closed ${formatDay(claim.closed_at)}`
            ) : (
              <><StatusIcon status={card.status} size={20} /> {STATUS_LABEL[card.status]}</>
            )}
          </h2>
          {card.reasons.map((reason) => <p key={reason}>{reason}</p>)}
        </div>
        <div className={styles.clock}>
          <LimitGauge card={card} large />
          <ul>
            {card.limit_business_days !== null && <li>Clock running since {formatDay(claim.clock_started_at)}</li>}
            {card.stale_at && <li>{verb(card.stale_at, "Limit passed", "Limit passes")} {formatMoment(card.stale_at)}</li>}
            {card.escalates_at && <li>{verb(card.escalates_at, "Manager alert was due", "Manager alert due")} {formatMoment(card.escalates_at)}</li>}
            {card.deadlines.map((deadline) => (
              <li key={deadline.kind}>{deadlineText(deadline)} ({formatDateOnly(deadline.due_on)})</li>
            ))}
          </ul>
        </div>
      </section>

      <div className={styles.columns}>
        <section aria-labelledby="timeline">
          <h2 id="timeline">Timeline</h2>
          {claim.timeline.length === 0 && <p>Nothing has been recorded on this claim yet.</p>}
          <ol className={styles.timeline}>
            {claim.timeline.map((event) => (
              <li key={event.key} className={event.kind === "alert" ? styles.alert : undefined}>
                <span className={styles.icon}><EventIcon kind={event.kind} /></span>
                <div>
                  <p>{event.summary}</p>
                  <p className="note">{humanize(event.kind)}, {event.actor}</p>
                </div>
                <time dateTime={event.occurred_at} className="note">{formatMoment(event.occurred_at)}</time>
              </li>
            ))}
          </ol>
        </section>

        <div className={styles.side}>
          <section aria-labelledby="brief">
            <h2 id="brief">Summary</h2>
            <p>{claim.brief ?? "No summary has been written for this claim yet."}</p>
          </section>
          <section aria-labelledby="open-items">
            <h2 id="open-items">Promises and questions still open</h2>
            {claim.open_items.length === 0 && <p>Nothing is open.</p>}
            <ul className={styles.items}>
              {claim.open_items.map((item) => (
                <li key={item.item_id}>
                  <p>{item.text}</p>
                  <p className="note">
                    {item.kind === "promise" ? "Promised by" : "To be answered by"} the {WAITING_LABEL[item.owed_by]},
                    open since {formatDay(item.opened_at)}
                  </p>
                </li>
              ))}
            </ul>
          </section>
          <section aria-labelledby="facts">
            <h2 id="facts">Details</h2>
            <dl className={styles.facts}>
              {facts.map(([term, value]) => (
                <div key={term}><dt>{term}</dt><dd>{value}</dd></div>
              ))}
            </dl>
          </section>
          <section aria-labelledby="documents">
            <h2 id="documents">Documents</h2>
            <ul className={styles.documents}>
              {claim.documents.map((document) => (
                <li key={document.type}>
                  <span>
                    {document.name}
                    {!document.required && <span className="note"> (not required)</span>}
                    {document.reason && <span className="note block">{document.reason}</span>}
                  </span>
                  <span className={styles[document.status]}>
                    <Icon name={DOCUMENT_ICON[document.status]} size={14} /> {humanize(document.status)}
                  </span>
                </li>
              ))}
            </ul>
          </section>
          <section aria-labelledby="activity">
            <h2 id="activity">Agent activity</h2>
            <Suspense fallback={<><p className="note">Loading agent activity. This can take a few seconds.</p><div className="working-bar" /></>}>
              <AgentActivity claimId={card.claim_id} />
            </Suspense>
          </section>
        </div>
      </div>
    </div>
  );
}
