import Link from "next/link";
import type { ReactNode } from "react";

import styles from "@/components/approvals.module.css";
import { ClaimStepPanel } from "@/components/claim-step";
import { DocumentReview } from "@/components/document-review";
import { DraftReview } from "@/components/draft-review";
import { EmailCard } from "@/components/email-card";
import { Icon } from "@/components/icons";
import { MoveReview } from "@/components/move-review";
import { UnmatchedReview } from "@/components/unmatched-review";
import { getHandlers, getMailbox, getPipeline, getQueue, getUnmatched } from "@/lib/api";
import { formatShortDay, humanize, STEP_TITLE } from "@/lib/format";
import { currentUser } from "@/lib/role";

export const metadata = { title: "Approvals | Claims oversight" };

type Item = { id: string; title: string; detail: string; at: string; claimId: string | null; review: (next: string) => ReactNode };

export default async function ApprovalsPage({ searchParams }: PageProps<"/approvals">) {
  const { item: wanted } = await searchParams;
  const user = await currentUser();
  const [queue, unmatched, { stages, claims }, handlers] = await Promise.all([
    getQueue(user.user_id),
    getUnmatched(),
    getPipeline(),
    getHandlers(),
  ]);
  const mailbox = unmatched.length ? await getMailbox() : [];
  const stage = (key: string) => stages.find((one) => one.key === key);
  const own = claims.filter((claim) => user.isManager || claim.handler_id === user.user_id);

  const groups: { title: string; items: Item[] }[] = [
    {
      title: user.isManager ? "Emails for second approval" : "Emails",
      items: queue.drafts.map((item) => ({
        id: item.draft.draft_id,
        title: item.policyholder_name,
        detail: item.draft.subject,
        at: item.draft.created_at,
        claimId: item.draft.claim_id,
        review: (next) => (
          <div className={styles.compare}>
            <div className={styles.answers}>
              <h3>{item.answers.length ? (item.answers.length > 1 ? "The emails it answers" : "The email it answers") : "Not a reply to an email"}</h3>
              {item.answers.map((email) => <EmailCard key={email.email_id} email={email} />)}
            </div>
            <DraftReview key={item.draft.draft_id + item.notes.length} item={item} reviewers={[user]} next={next} />
          </div>
        ),
      })),
    },
    {
      title: "Claim steps",
      items: queue.steps.map((step) => ({
        id: `${step.claim_id}:${step.kind}`,
        title: step.policyholder_name,
        detail: STEP_TITLE[step.kind],
        at: step.since,
        claimId: step.claim_id,
        review: (next) => (
          <ClaimStepPanel
            key={step.claim_id + step.kind}
            step={step}
            userId={user.user_id}
            stages={stages}
            handlers={handlers}
            next={next}
          />
        ),
      })),
    },
    {
      title: "Stage moves",
      items: queue.moves.map((move) => ({
        id: move.proposal_key,
        title: move.policyholder_name,
        detail: `Move to ${stage(move.to_stage)?.label ?? humanize(move.to_stage)}`,
        at: move.proposed_at,
        claimId: move.claim_id,
        review: (next) => (
          <MoveReview
            key={move.proposal_key}
            move={move}
            from={stage(move.from_stage)}
            to={stage(move.to_stage)}
            userId={user.user_id}
            next={next}
          />
        ),
      })),
    },
    {
      title: "Documents to check",
      items: queue.documents.map(({ document, policyholder_name }) => ({
        id: document.document_id,
        title: policyholder_name,
        detail: humanize(document.type),
        at: document.received_at,
        claimId: document.claim_id,
        review: (next) => (
          <DocumentReview key={document.document_id} document={document} userId={user.user_id} next={next} />
        ),
      })),
    },
    {
      title: "Emails with no claim",
      items: unmatched.map((email) => ({
        id: email.email_id,
        title: email.subject || "No subject",
        detail: email.from_address,
        at: email.sent_at,
        claimId: null,
        review: (next) => (
          <UnmatchedReview
            key={email.email_id}
            email={email}
            userId={user.user_id}
            next={next}
            claims={own.map((claim) => ({
              id: claim.claim_id,
              name: claim.policyholder_name,
              sameAddress: mailbox.some(
                (entry) =>
                  entry.claim_id === claim.claim_id && entry.address.toLowerCase() === email.from_address.toLowerCase(),
              ),
            }))}
          />
        ),
      })),
    },
  ];
  const filled = groups.filter((group) => group.items.length > 0);
  const items = filled.flatMap((group) => group.items);

  if (items.length === 0) {
    return (
      <>
        <div className="page-head"><h1>Approvals</h1></div>
        <div className="empty sheet">
          <h2>{user.isManager ? "Nothing needs your second approval" : `Nothing is waiting for ${user.name}`}</h2>
          <p>
            {user.isManager
              ? "New claims to assign, appeals to decide and emails that need a second approval appear here. To see a handler's queue, change View as."
              : "Drafted emails, claim steps, stage moves and documents to check appear here."}
          </p>
          <Link href="/mailbox" className="button">Write as a claimant</Link>
        </div>
      </>
    );
  }

  const picked = items.find((item) => item.id === wanted);
  const shown = picked ?? items[0];
  const following = items[(items.indexOf(shown) + 1) % items.length];
  const next = following === shown ? "/approvals" : itemHref(following);
  return (
    <div className={`panes ${styles.approvals}`} data-picked={picked !== undefined}>
      <section aria-label="Waiting" className={styles.list}>
        <div className="pane-head">
          <div>
            <h1>Approvals</h1>
            <p className="note">
              {items.length} waiting for {user.isManager ? "you" : user.name}
            </p>
          </div>
        </div>
        {filled.map((group) => (
          <section key={group.title} aria-label={group.title}>
            <h2 className={styles.group}>{group.title} <span className="count">{group.items.length}</span></h2>
            <ul>
              {group.items.map((item) => (
                <li key={item.id}>
                  <Link
                    href={itemHref(item)}
                    scroll={false}
                    className="pick"
                    aria-current={item === shown ? "true" : undefined}
                  >
                    <span className="pick-top">
                      <strong className="clip">{item.title}</strong>
                      <span className="note">{formatShortDay(item.at)}</span>
                    </span>
                    {item.claimId && <span className="note block">{item.claimId}</span>}
                    <span className="note clip">{item.detail}</span>
                  </Link>
                </li>
              ))}
            </ul>
          </section>
        ))}
      </section>
      <section aria-label="Review" className={styles.review}>
        <Link href="/approvals" className={styles.backLink}><Icon name="back" /> All approvals</Link>
        {shown.claimId && (
          <header className={styles.subject}>
            <div>
              <h2>{shown.title}</h2>
              <Link href={`/claims/${shown.claimId}`}>{shown.claimId}</Link>
            </div>
          </header>
        )}
        {shown.review(next)}
      </section>
    </div>
  );
}

const itemHref = (item: Item) => `/approvals?item=${encodeURIComponent(item.id)}`;
