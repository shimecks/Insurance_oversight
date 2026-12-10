import Link from "next/link";

import { AgentPanel } from "@/components/agent-panel";
import { Composer } from "@/components/composer";
import { DraftReview } from "@/components/draft-review";
import { Icon } from "@/components/icons";
import { Letter } from "@/components/letter";
import { LiveRefresh } from "@/components/live-refresh";
import { MailboxList } from "@/components/mailbox-list";
import styles from "@/components/mailbox.module.css";
import { NewcomerForm } from "@/components/newcomer-form";
import { RetryButton } from "@/components/retry-button";
import { Elapsed, Thread } from "@/components/thread";
import { getClaim, getConversation, getMailbox, getPipeline, getTeam } from "@/lib/api";
import { agentErrorText, formatMoment } from "@/lib/format";
import { currentHandlerId } from "@/lib/role";
import type { Conversation, DocumentLine, MailboxMessage, TeamInfo } from "@/lib/types";

export const metadata = { title: "Mailbox | Claims oversight" };

export default async function MailboxPage({ searchParams }: PageProps<"/mailbox">) {
  const { claim, new: isNew } = await searchParams;
  const [all, { claims }, team, ownId] = await Promise.all([
    getMailbox(),
    getPipeline(),
    getTeam(),
    currentHandlerId(),
  ]);
  const own = new Set(claims.filter((card) => !ownId || card.handler_id === ownId).map((card) => card.claim_id));
  const entries = all.filter((entry) => own.has(entry.claim_id));

  const picked = typeof claim === "string" ? claim : null;
  const selected = isNew ? null : picked ?? entries[0]?.claim_id ?? null;
  const [conversation, detail] =
    selected && own.has(selected) ? await Promise.all([getConversation(selected), getClaim(selected)]) : [null, null];

  return (
    <div className={`panes ${styles.mailbox}`} data-picked={picked !== null || isNew !== undefined}>
      <section aria-label="Claimants" className={styles.list}>
        <MailboxList entries={entries} selected={selected} />
      </section>
      {isNew ? (
        <section aria-label="Write as a new person" className={styles.newcomer}>
          <Link href="/mailbox" className={styles.backLink}><Icon name="back" /> All claimants</Link>
          <NewcomerForm />
        </section>
      ) : conversation ? (
        <>
          <Messages
            key={conversation.claim_id}
            conversation={conversation}
            team={team}
            missing={(detail?.documents ?? []).filter(({ status }) => status === "missing" || status === "rejected")}
          />
          <aside aria-label="Agent">
            <AgentPanel conversation={conversation} timeline={detail?.timeline ?? []} manager={team.manager} />
          </aside>
        </>
      ) : (
        <div className={`empty ${styles.missing}`}>
          <h2>{selected ? "This mailbox can't be opened" : "No claimants"}</h2>
          <p>
            {selected
              ? `${selected} is closed, has no claimant, or belongs to another handler. Pick someone from the list.`
              : "Claimants appear here when they have an open claim."}
          </p>
          <Link href="/mailbox" className="button">All claimants</Link>
        </div>
      )}
      {entries.some((entry) => entry.agent === "working") && <LiveRefresh />}
    </div>
  );
}

type MessagesProps = { conversation: Conversation; team: TeamInfo; missing: DocumentLine[] };

function Messages({ conversation, team, missing }: MessagesProps) {
  const { claim_id: claimId, contact, stage, handler, agent, messages, pending } = conversation;
  const latest = [messages.length, agent, ...pending.map(({ draft }) => draft.draft_id + draft.status)].join("|");
  const tail = agent !== "idle" || pending.length > 0;

  return (
    <section aria-label={`Conversation with ${contact.name}`} className={styles.conversation}>
      <header className={styles.who}>
        <Link href="/mailbox" className={styles.backLink}><Icon name="back" /> All claimants</Link>
        <div>
          <h2>{contact.name}</h2>
          <p className="note">{contact.email}</p>
        </div>
        <p className="note">
          <Link href={`/claims/${claimId}`}>{claimId}</Link>
          <span className="block">Stage {stage.number}: {stage.label}</span>
        </p>
      </header>

      <Thread latest={latest}>
        {messages.length === 0 && <p className="note">No emails yet. Write the first one below.</p>}
        <ol>
          {messages.map((message, index) => (
            <li
              key={message.email_id}
              className={message.direction === "inbound" ? styles.inbound : styles.outbound}
              data-newest={!tail && index === messages.length - 1 ? "" : undefined}
            >
              <Message
                message={message}
                previousSubject={messages[index - 1]?.subject}
                working={agent === "working"}
              />
            </li>
          ))}
        </ol>
        {tail && (
          <div className={styles.tail} data-newest="">
            {agent === "working" && (
              <div className={styles.live} role="status">
                <p>The agent is working on this email <Elapsed /></p>
                <div className="working-bar" />
              </div>
            )}
            {agent === "failed" && (
              <div className={styles.failed} role="alert">
                <h3>The agent couldn&apos;t finish</h3>
                <p>
                  {conversation.agent_error && agentErrorText(conversation.agent_error)} The email is still waiting for
                  the agent.
                </p>
                <RetryButton claimId={claimId} />
              </div>
            )}
            {agent !== "working" &&
              pending.map((item) => (
                <DraftReview
                  key={`${item.draft.draft_id}${item.draft.status}${item.notes.length}`}
                  item={item}
                  reviewers={
                    item.draft.status === "awaiting_manager" ? [team.manager] : handler ? [handler] : team.handlers
                  }
                />
              ))}
          </div>
        )}
      </Thread>

      <Composer claimId={claimId} name={contact.name} missing={missing} />
    </section>
  );
}

const plainSubject = (subject = "") => subject.replace(/^re:\s*/i, "").trim();

type MessageProps = { message: MailboxMessage; previousSubject?: string; working: boolean };

function Message({ message, previousSubject, working }: MessageProps) {
  const isNewSubject = plainSubject(message.subject) !== plainSubject(previousSubject);
  return (
    <article className={styles.message}>
      <header>
        <strong>{message.from_name}</strong>
        {message.sent_automatically && (
          <span className={styles.auto}><Icon name="sent" size={12} /> Sent automatically</span>
        )}
        {!message.processed && !working && <span className="tag">Not read by the agent yet</span>}
        <time dateTime={message.sent_at} className="note">{formatMoment(message.sent_at)}</time>
      </header>
      {isNewSubject && message.subject && <p className={styles.subject}>{message.subject}</p>}
      <Letter body={message.body} />
    </article>
  );
}
