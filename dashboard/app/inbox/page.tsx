import Link from "next/link";

import { EmailForm } from "@/components/email-form";
import { getClaim, getInbox } from "@/lib/api";
import { formatMoment, plural } from "@/lib/format";

import styles from "./inbox.module.css";

export const metadata = { title: "Inbox | Claims oversight" };

export default async function InboxPage({ searchParams }: PageProps<"/inbox">) {
  const { claim: claimId } = await searchParams;
  const [emails, claim] = await Promise.all([
    getInbox(),
    typeof claimId === "string" ? getClaim(claimId) : null,
  ]);
  const claimant = claim?.contacts.find((contact) => contact.party === "claimant");

  return (
    <>
      <div className="page-head">
        <h1>{plural(emails.length, "email")} waiting for the agent</h1>
        {emails.length > 0 && <Link href="/swarm" className="button primary">Start the agents</Link>}
      </div>
      <div className={styles.layout}>
        <section aria-label="Waiting" className="sheet">
          {emails.length === 0 && (
            <div className="empty">
              <h2>The inbox is empty</h2>
              <p>Add an email to see how the agent handles it.</p>
            </div>
          )}
          <ul>
            {emails.map((email) => (
              <li key={email.email_id} className={styles.email}>
                <details>
                  <summary>
                    <strong>{email.subject || "No subject"}</strong>
                    <span className="note">{formatMoment(email.sent_at)}</span>
                    <span className="note">{email.from_address}</span>
                  </summary>
                  <p className="letter">{email.body}</p>
                </details>
              </li>
            ))}
          </ul>
        </section>
        <section aria-labelledby="add" className={styles.add}>
          <h2 id="add">Add an email</h2>
          <p className="note">
            It arrives at the simulated time. The agent finds the claim by the claim ID in the subject or message, so
            leave the ID out to test an email that can&apos;t be matched.
          </p>
          <EmailForm
            key={claim?.card.claim_id}
            from={claimant?.email ?? ""}
            subject={claim ? `[${claim.card.claim_id}] ` : ""}
          />
        </section>
      </div>
    </>
  );
}
