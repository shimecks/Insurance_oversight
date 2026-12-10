import Link from "next/link";
import { redirect } from "next/navigation";

import styles from "@/components/approvals.module.css";
import { DraftReview } from "@/components/draft-review";
import { EmailCard } from "@/components/email-card";
import { Icon } from "@/components/icons";
import { getRunReview, getTeam } from "@/lib/api";
import { agentErrorText, plural } from "@/lib/format";
import type { ReviewItem, TeamInfo } from "@/lib/types";

export const metadata = { title: "Review the run | Claims oversight" };

const hrefTo = (item: ReviewItem) => `/swarm/review?claim=${item.claim_id}`;
const isWaiting = (item: ReviewItem) => item.pending.length > 0;

function stateOf(item: ReviewItem): string {
  if (isWaiting(item)) return item.pending[0].draft.status === "awaiting_manager" ? "Needs the manager" : "Needs approval";
  if (item.error) return "Failed";
  return item.sent.length ? "Sent" : "No reply needed";
}

/**
 * Every claim the latest run worked on, one after the other.
 * `?after=` opens the next claim that still needs a person, so a decision can lead straight to it.
 */
export default async function ReviewPage({ searchParams }: PageProps<"/swarm/review">) {
  const { claim, after } = await searchParams;
  const [items, team] = await Promise.all([getRunReview(), getTeam()]);
  const waiting = items.filter(isWaiting);

  if (typeof after === "string") {
    const place = items.findIndex((item) => item.claim_id === after);
    // Wraps around. The claim itself comes last, because it may now need the manager.
    const next = [...items.slice(place + 1), ...items.slice(0, place + 1)].find(isWaiting);
    redirect(next ? hrefTo(next) : "/swarm/review?claim=done");
  }
  if (items.length === 0) {
    return (
      <div className="empty sheet">
        <h1>No run to review</h1>
        <p>Start the agents first. The emails they write appear here.</p>
        <Link href="/swarm" className="button primary">Open the swarm</Link>
      </div>
    );
  }

  const picked = items.find((item) => item.claim_id === claim);
  const shown = picked ?? waiting[0];
  return (
    <div className={`panes ${styles.approvals}`} data-picked={claim !== undefined}>
      <section aria-label="Claims in the run" className={styles.list}>
        <div className="pane-head">
          <div>
            <h1>Review the run</h1>
            <p className="note">
              {waiting.length ? `${plural(waiting.length, "claim")} of ${items.length} still to approve` : "Nothing left to approve"}
            </p>
          </div>
        </div>
        <ul>
          {items.map((item) => (
            <li key={item.claim_id}>
              <Link href={hrefTo(item)} scroll={false} className="pick" aria-current={item === shown ? "true" : undefined}>
                <span className="pick-top">
                  <strong className="clip">{item.policyholder_name}</strong>
                  <span className={isWaiting(item) ? styles.needs : "note"}>{stateOf(item)}</span>
                </span>
                <span className="note clip">{(item.pending[0]?.draft ?? item.sent.at(-1) ?? item.received[0])?.subject}</span>
              </Link>
            </li>
          ))}
        </ul>
      </section>
      <section aria-label="Emails" className={styles.review}>
        <Link href="/swarm/review" className={styles.backLink}><Icon name="back" /> All claims in the run</Link>
        {shown ? <Emails item={shown} team={team} hasMore={waiting.some((item) => item !== shown)} /> : <Finished />}
      </section>
    </div>
  );
}

function Finished() {
  return (
    <div className="empty">
      <h2>All done</h2>
      <p>No email from this run needs approval.</p>
      <div className="row">
        <Link href="/approvals" className="button primary">Open Approvals</Link>
        <Link href="/swarm" className="button">Back to the swarm</Link>
      </div>
    </div>
  );
}

function Emails({ item, team, hasMore }: { item: ReviewItem; team: TeamInfo; hasMore: boolean }) {
  const next = `/swarm/review?after=${item.claim_id}`;
  return (
    <>
      <header className={styles.subject}>
        <h2>{item.policyholder_name}</h2>
        <Link href={`/claims/${item.claim_id}`}>{item.claim_id}</Link>
        <span className="note">Stage {item.stage.number}: {item.stage.label}</span>
      </header>
      <div className={styles.compare}>
        <div className={styles.answers}>
          <h3>{item.received.length > 1 ? "The emails we received" : "The email we received"}</h3>
          {item.received.map((email) => <EmailCard key={email.email_id} email={email} />)}
        </div>
        <div className={styles.answers}>
          {item.pending.map((waiting) => (
            <DraftReview
              key={waiting.draft.draft_id + waiting.draft.status + waiting.notes.length}
              item={waiting}
              reviewers={
                waiting.draft.status === "awaiting_manager" ? [team.manager] : item.handler ? [item.handler] : team.handlers
              }
              next={next}
            />
          ))}
          {item.sent.length > 0 && <h3>{item.sent.length > 1 ? "Emails sent" : "Email sent"}</h3>}
          {item.sent.map((email) => <EmailCard key={email.email_id} email={email} />)}
          {item.error && <p className="error">The agent couldn&apos;t finish. {agentErrorText(item.error)}</p>}
          {!isWaiting(item) && !item.error && item.sent.length === 0 && <p>The agent found nothing to answer.</p>}
          {!isWaiting(item) && (
            <div><Link href={next} className="button primary">{hasMore ? "Next claim" : "Finish"}</Link></div>
          )}
        </div>
      </div>
    </>
  );
}
