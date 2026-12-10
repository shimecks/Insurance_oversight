import Link from "next/link";
import { notFound } from "next/navigation";
import { Suspense } from "react";

import { AgentActivity } from "@/components/agent-activity";
import { ClaimStepPanel } from "@/components/claim-step";
import { ClaimTools } from "@/components/claim-tools";
import { DraftReview } from "@/components/draft-review";
import { EventIcon, Icon, StatusIcon, type IconName } from "@/components/icons";
import { LimitGauge } from "@/components/limit-gauge";
import { LiveRefresh } from "@/components/live-refresh";
import { RetryButton } from "@/components/retry-button";
import { StageTrack } from "@/components/stage-track";
import { ViewAs } from "@/components/view-as";
import { getClaim, getHandlers, getPipeline, getSimulator, getTeam } from "@/lib/api";
import {
  agentErrorText,
  APPEAL_LABEL,
  DECISION_LABEL,
  deadlineText,
  formatDateOnly,
  formatDay,
  formatDollars,
  formatMoment,
  humanize,
  STATUS_LABEL,
  STEP_TITLE,
  WAITING_LABEL,
} from "@/lib/format";
import { currentUser } from "@/lib/role";
import type { ClaimDetail, DocumentLine, DraftToApprove, HandlerRow, Person, StageInfo, TeamInfo } from "@/lib/types";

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
  const [claim, simulator, { stages }, user, team, handlers] = await Promise.all([
    getClaim(id),
    getSimulator(),
    getPipeline(),
    currentUser(),
    getTeam(),
    getHandlers(),
  ]);
  if (!claim) notFound();
  const { card } = claim;

  if (!user.isManager && card.handler_id && card.handler_id !== user.user_id) {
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
  const findings = recorded(claim.findings);

  return (
    <div className={styles.claim}>
      {claim.agent === "working" && <LiveRefresh />}
      <div className="page-head">
        <div>
          <h1>{card.policyholder_name}</h1>
          <p className="note">{card.claim_id}</p>
        </div>
        {!claim.closed_at && (
          <div className="row">
            {user.isManager && (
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
          {card.reasons.filter((reason) => reason !== STATUS_LABEL[card.status]).map((reason) => <p key={reason}>{reason}</p>)}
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
        <div className={styles.side}>
          {!claim.closed_at && <NextStep claim={claim} user={user} team={team} stages={stages} handlers={handlers} />}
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
        </div>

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
          <section aria-labelledby="findings">
            <h2 id="findings">Findings</h2>
            {findings.length === 0 && <p>Nothing has been recorded yet.</p>}
            <dl className={styles.facts}>
              {findings.map(([term, value]) => (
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
            {claim.agent === "working" ? (
              <p className="note">This appears when the agent has finished.</p>
            ) : (
              /* Langfuse is slow. A new key shows the fallback again, so saving a step never waits for it. */
              <Suspense key={claim.timeline.length} fallback={<><p className="note">Loading agent activity. This can take a few seconds.</p><div className="working-bar" /></>}>
                <AgentActivity claimId={card.claim_id} />
              </Suspense>
            )}
          </section>
        </div>
      </div>
    </div>
  );
}

/** Only what has been recorded, in the order it happens. */
function recorded(found: ClaimDetail["findings"]): [string, string][] {
  const yesNo = (value: boolean | null) => (value === null ? null : value ? "Yes" : "No");
  const dollars = (value: number | null) => (value === null ? null : formatDollars(value));
  const rows: [string, string | null][] = [
    ["Policy active", yesNo(found.policy_active_on_loss_date)],
    ["Loss covered", yesNo(found.coverage_confirmed)],
    ["Liability", found.liability_finding],
    ["Recommended", dollars(found.recommended_amount)],
    ["Decision", found.decision && DECISION_LABEL[found.decision]],
    ["Appeal", found.appeal_outcome && APPEAL_LABEL[found.appeal_outcome]],
    ["Approved", dollars(found.approved_amount)],
    ["Reason", found.decision_reason],
  ];
  return rows.filter((row): row is [string, string] => row[1] !== null);
}

type StepProps = {
  claim: ClaimDetail;
  user: Person & { isManager: boolean };
  team: TeamInfo;
  stages: StageInfo[];
  handlers: HandlerRow[];
};

/** What the claim needs now: a step, an email to approve, or only time. */
function NextStep({ claim, user, team, stages, handlers }: StepProps) {
  const { card, step, pending, agent } = claim;
  const here = `/claims/${card.claim_id}`;
  const handler = team.handlers.find((person) => person.user_id === card.handler_id);
  const isTheirs = (owner: "handler" | "manager") => user.isManager === (owner === "manager");
  const someoneElse = (owner: "handler" | "manager") => {
    const person = owner === "manager" ? team.manager : handler;
    return (
      <div className="row">
        <span>This is waiting for {person?.name ?? "a handler"}.</span>
        {person && <ViewAs person={person} isManager={owner === "manager"} returnTo={here} />}
      </div>
    );
  };

  const review = (item: DraftToApprove) => {
    const owner = item.draft.status === "awaiting_manager" ? "manager" : "handler";
    return isTheirs(owner) ? (
      <DraftReview key={item.draft.draft_id + item.draft.status + item.notes.length} item={item} reviewers={[user]} />
    ) : (
      <div key={item.draft.draft_id} className={styles.other}>
        <h3>Email to approve: {item.draft.subject}</h3>
        {someoneElse(owner)}
      </div>
    );
  };
  const panel = step && (step.ready && !isTheirs(step.owner) ? (
    <div className={styles.other}>
      <h3>{STEP_TITLE[step.kind]}</h3>
      {someoneElse(step.owner)}
    </div>
  ) : (
    <ClaimStepPanel
      key={JSON.stringify([step.kind, step.suggestion, step.manager_note])}
      step={step}
      userId={user.user_id}
      stages={stages}
      handlers={handlers}
      recommendedAmount={claim.findings.recommended_amount}
      working={agent === "working"}
    />
  ));

  return (
    <section aria-labelledby="next" className={styles.next}>
      <h2 id="next">Next step</h2>
      {agent === "working" && (
        <div role="status" className={styles.working}>
          <p>The agent is working on this claim</p>
          <div className="working-bar" />
        </div>
      )}
      {agent === "failed" && (
        <div role="alert" className="row">
          <p className="error">The agent couldn&apos;t finish. {claim.agent_error && agentErrorText(claim.agent_error)}</p>
          <RetryButton claimId={card.claim_id} />
        </div>
      )}
      {pending.filter(({ draft }) => draft.is_letter).map(review)}
      {step?.ready && panel}
      {pending.filter(({ draft }) => !draft.is_letter).map(review)}
      {!step?.ready && panel}
      {!step && pending.length === 0 && <p>Nothing is needed from a person now.</p>}
      {card.handler_id && (
        <ClaimTools
          claimId={card.claim_id}
          userId={user.user_id}
          isManager={user.isManager}
          handlerId={card.handler_id}
          contacts={claim.contacts}
          handlers={handlers}
        />
      )}
    </section>
  );
}
