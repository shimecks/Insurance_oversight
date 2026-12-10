import { firstName, humanize, WAITING_LABEL } from "@/lib/format";
import type { Conversation, DraftToApprove, Person, TimelineEntry } from "@/lib/types";

import { EventIcon, Icon, type IconName } from "./icons";
import styles from "./mailbox.module.css";

type Props = { conversation: Conversation; timeline: TimelineEntry[]; manager: Person };

/** What the agent made of the claimant's latest email. Everything here comes from the claim's record. */
export function AgentPanel({ conversation, timeline, manager }: Props) {
  const { agent, messages, pending, contact } = conversation;
  const latest = messages.findLast((message) => message.direction === "inbound");
  const received = timeline.findIndex((event) => event.key === `${latest?.email_id}:received`);
  const since = received < 0 ? [] : timeline.slice(0, received).reverse(); // oldest first
  const reading = latest?.reading;
  const working = agent === "working";
  const unread = latest && !latest.processed;

  return (
    <>
      <div className="pane-head">
        <div>
          <h2>Agent</h2>
          <p className="note">
            {working
              ? `Working on ${firstName(contact.name)}'s email`
              : agent === "failed"
                ? "Stopped before it finished"
                : unread
                  ? "Has not read the latest email"
                  : "Asleep until the next email"}
          </p>
        </div>
        {working && <div className="working-bar" />}
      </div>

      <section className={styles.panel}>
        <h3>What it understood</h3>
        {reading ? (
          <>
            <p>{reading.summary}</p>
            <dl>
              <div>
                <dt>Sensitive topics</dt>
                <dd>
                  {reading.sensitive_topics.length
                    ? reading.sensitive_topics.map((topic) => <span key={topic} className="tag">{humanize(topic)}</span>)
                    : "None"}
                </dd>
              </div>
              <div><dt>Acts next</dt><dd>{humanize(WAITING_LABEL[reading.next_actor])}</dd></div>
              {reading.unsure && <div><dt>Confidence</dt><dd>The agent was unsure</dd></div>}
              {reading.is_automated && <div><dt>Sender</dt><dd>Looks like an automatic email</dd></div>}
            </dl>
          </>
        ) : (
          <p className="note">
            {working
              ? "Nothing yet. This can take 20 seconds."
              : unread
                ? "The email is in the inbox. Send another message to wake the agent, or start the agents on the Swarm page."
                : "There is no reading for this email."}
          </p>
        )}
      </section>

      <section className={styles.panel}>
        <h3>What happened next</h3>
        {since.length ? (
          <ol className={styles.steps}>
            {since.map((event) => (
              <li key={event.key}>
                <EventIcon kind={event.kind} />
                <span>{event.kind === "email_sent" ? `Sent: ${event.summary}` : event.summary}</span>
                <span className="note">{humanize(event.actor)}</span>
              </li>
            ))}
          </ol>
        ) : (
          <p className="note">Nothing has been recorded since the latest email.</p>
        )}
      </section>

      <section className={styles.panel}>
        <h3>Who has to approve</h3>
        {!working && pending.length ? (
          pending.map((item) => <ApprovalPath key={item.draft.draft_id} item={item} manager={manager} />)
        ) : (
          <p className="note">{working ? "Not known yet." : "Nothing is waiting for approval."}</p>
        )}
      </section>
    </>
  );
}

function ApprovalPath({ item, manager }: { item: DraftToApprove; manager: Person }) {
  const { status, route } = item.draft;
  const handlerDone = status === "awaiting_manager";
  const steps: { who: string; state: string; icon: IconName; now: boolean }[] = [
    {
      who: item.handler_name ?? "Any handler on the team",
      state: handlerDone ? "Approved" : "Waiting",
      icon: handlerDone ? "check" : "clock",
      now: !handlerDone,
    },
  ];
  if (route === "handler_then_manager") {
    steps.push({
      who: `${manager.name}, manager`,
      state: handlerDone ? "Waiting" : "After the handler",
      icon: handlerDone ? "clock" : "person",
      now: handlerDone,
    });
  }
  steps.push({ who: `Email to ${item.policyholder_name}`, state: "Not sent", icon: "sent", now: false });
  return (
    <ol className={styles.path}>
      {steps.map((step) => (
        <li key={step.who} aria-current={step.now ? "step" : undefined}>
          <Icon name={step.icon} size={14} /> <span>{step.who}</span> <span>{step.state}</span>
        </li>
      ))}
    </ol>
  );
}
