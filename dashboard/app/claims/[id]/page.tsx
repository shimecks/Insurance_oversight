import Link from "next/link";
import { notFound } from "next/navigation";
import { Suspense } from "react";

import { AgentActivity } from "@/components/agent-activity";
import { getClaim, getSimulator } from "@/lib/api";
import {
  clockText,
  deadlineText,
  formatDateOnly,
  formatDay,
  formatMoment,
  humanize,
  STATUS_LABEL,
  WAITING_LABEL,
} from "@/lib/format";
import { currentHandlerId } from "@/lib/role";

export async function generateMetadata({ params }: PageProps<"/claims/[id]">) {
  return { title: `${(await params).id} | Claims oversight` };
}

export default async function ClaimPage({ params }: PageProps<"/claims/[id]">) {
  const { id } = await params;
  const [claim, simulator, ownId] = await Promise.all([getClaim(id), getSimulator(), currentHandlerId()]);
  if (!claim) notFound();
  const { card } = claim;

  if (ownId && card.handler_id !== ownId) {
    return (
      <div className="message">
        <h1>This claim belongs to another handler</h1>
        <p>Handlers see only their own claims. Switch to the manager view to open it.</p>
        <Link href="/">Open the pipeline</Link>
      </div>
    );
  }

  const verb = (at: string, past: string, future: string) => (new Date(at) <= new Date(simulator.now) ? past : future);
  const clock = clockText(card);
  const facts: [string, string][] = [
    ["Stage", `${card.stage.number}. ${card.stage.label}, since ${formatDay(claim.stage_entered_at)}`],
    ["Handler", card.handler_name ?? "Not assigned yet"],
    ["Waiting on", humanize(WAITING_LABEL[card.waiting_on])],
    ["Policy", claim.policy_number ?? "Not known yet"],
    ["Loss date", claim.loss_date ? formatDateOnly(claim.loss_date) : "Not known yet"],
    ["Circumstances", claim.circumstances.map(humanize).join(", ") || "None recorded"],
  ];

  return (
    <div className="claim">
      <div className="claim-head">
        <h1>{card.policyholder_name}</h1>
        <p>{card.claim_id}</p>
        {!ownId && !claim.closed_at && <Link href={`/inbox?claim=${card.claim_id}`}>Add an email from the claimant</Link>}
      </div>

      <section className={`verdict ${card.status}`} aria-labelledby="why">
        <h2 id="why">{claim.closed_at ? `Closed ${formatDay(claim.closed_at)}` : STATUS_LABEL[card.status]}</h2>
        {card.reasons.map((reason) => <p key={reason}>{reason}</p>)}
        <ul>
          {clock && <li>Clock: {clock} used, running since {formatDay(claim.clock_started_at)}</li>}
          {card.stale_at && <li>{verb(card.stale_at, "Limit passed", "Limit passes")} {formatMoment(card.stale_at)}</li>}
          {card.escalates_at && <li>{verb(card.escalates_at, "Manager alert was due", "Manager alert due")} {formatMoment(card.escalates_at)}</li>}
          {card.deadlines.map((deadline) => (
            <li key={deadline.kind}>{deadlineText(deadline)} ({formatDateOnly(deadline.due_on)})</li>
          ))}
        </ul>
      </section>

      <div className="claim-columns">
        <section aria-labelledby="timeline">
          <h2 id="timeline">Timeline</h2>
          {claim.timeline.length === 0 && <p>Nothing has been recorded on this claim yet.</p>}
          <ol className="timeline">
            {claim.timeline.map((event) => (
              <li key={event.key} className={`event-${event.kind}`}>
                <time dateTime={event.occurred_at}>{formatMoment(event.occurred_at)}</time>
                <div>
                  <p>{event.summary}</p>
                  <p className="note">{humanize(event.kind)}, {event.actor}</p>
                </div>
              </li>
            ))}
          </ol>
        </section>

        <div className="claim-side">
          <section aria-labelledby="brief">
            <h2 id="brief">Summary</h2>
            <p>{claim.brief ?? "No summary has been written for this claim yet."}</p>
          </section>
          <section aria-labelledby="facts">
            <h2 id="facts">Details</h2>
            <dl>
              {facts.map(([term, value]) => (
                <div key={term}><dt>{term}</dt><dd>{value}</dd></div>
              ))}
            </dl>
          </section>
          <section aria-labelledby="documents">
            <h2 id="documents">Documents</h2>
            <ul className="documents">
              {claim.documents.map((document) => (
                <li key={document.type}>
                  <span>
                    {document.name}
                    {!document.required && <span className="note"> (not required)</span>}
                    {document.reason && <span className="note block">{document.reason}</span>}
                  </span>
                  <span className={`document-status ${document.status}`}>{humanize(document.status)}</span>
                </li>
              ))}
            </ul>
          </section>
          <section aria-labelledby="activity">
            <h2 id="activity">Agent activity</h2>
            <Suspense fallback={<p>Loading agent activity…</p>}>
              <AgentActivity claimId={card.claim_id} />
            </Suspense>
          </section>
        </div>
      </div>
    </div>
  );
}
