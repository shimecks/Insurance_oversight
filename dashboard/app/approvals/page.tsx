import Link from "next/link";
import type { ReactNode } from "react";

import styles from "@/components/approvals.module.css";
import { DocumentReview } from "@/components/document-review";
import { DraftReview } from "@/components/draft-review";
import { Icon } from "@/components/icons";
import { Letter } from "@/components/letter";
import { MoveReview } from "@/components/move-review";
import { UnmatchedReview } from "@/components/unmatched-review";
import { getMailbox, getPipeline, getQueue, getUnmatched } from "@/lib/api";
import { formatMoment, formatShortDay, humanize } from "@/lib/format";
import { currentUser } from "@/lib/role";
import type { Email } from "@/lib/types";

export const metadata = { title: "Approvals | Claims oversight" };

type Item = { id: string; title: string; detail: string; at: string; claimId: string | null; review: () => ReactNode };

export default async function ApprovalsPage({ searchParams }: PageProps<"/approvals">) {
  const { item: wanted } = await searchParams;
  const user = await currentUser();
  const [queue, unmatched, { stages, claims }] = await Promise.all([
    getQueue(user.user_id),
    getUnmatched(),
    getPipeline(),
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
        review: () => (
          <div className={styles.compare}>
            <div className={styles.answers}>
              <h3>{item.answers.length ? (item.answers.length > 1 ? "The emails it answers" : "The email it answers") : "Not a reply to an email"}</h3>
              {item.answers.map((email) => <Incoming key={email.email_id} email={email} />)}
            </div>
            <DraftReview key={item.draft.draft_id + item.notes.length} item={item} reviewers={[user]} />
          </div>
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
        review: () => (
          <MoveReview
            key={move.proposal_key}
            move={move}
            from={stage(move.from_stage)}
            to={stage(move.to_stage)}
            userId={user.user_id}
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
        review: () => <DocumentReview key={document.document_id} document={document} userId={user.user_id} />,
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
        review: () => (
          <UnmatchedReview
            key={email.email_id}
            email={email}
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
              ? "Denials, partial approvals and appeal replies appear here after the handler approves them. To see a handler's queue, change View as."
              : "Drafted replies, stage moves and documents to check appear here."}
          </p>
          <Link href="/mailbox" className="button">Write as a claimant</Link>
        </div>
      </>
    );
  }

  const picked = items.find((item) => item.id === wanted);
  const shown = picked ?? items[0];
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
                    href={`/approvals?item=${encodeURIComponent(item.id)}`}
                    scroll={false}
                    className="pick"
                    aria-current={item === shown ? "true" : undefined}
                  >
                    <span className="pick-top">
                      <strong className="clip">{item.title}</strong>
                      <span className="note">{formatShortDay(item.at)}</span>
                    </span>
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
            <h2>{shown.title}</h2>
            <Link href={`/claims/${shown.claimId}`}>{shown.claimId}</Link>
          </header>
        )}
        {shown.review()}
      </section>
    </div>
  );
}

function Incoming({ email }: { email: Email }) {
  return (
    <article className={styles.incoming}>
      <header>
        <strong>{email.subject || "No subject"}</strong>
        <time dateTime={email.sent_at} className="note">{formatMoment(email.sent_at)}</time>
      </header>
      <Letter body={email.body} />
    </article>
  );
}
