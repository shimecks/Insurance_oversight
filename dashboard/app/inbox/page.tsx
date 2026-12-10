import { EmailForm } from "@/components/email-form";
import { getClaim, getInbox } from "@/lib/api";
import { formatMoment, plural } from "@/lib/format";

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
      <div className="page-head"><h1>{plural(emails.length, "email")} waiting for the agent</h1></div>
      <div className="inbox">
        <section aria-labelledby="waiting">
          <h2 id="waiting">Waiting</h2>
          {emails.length === 0 && <p>The inbox is empty. Add an email to see how the agent handles it.</p>}
          <ul>
            {emails.map((email) => (
              <li key={email.email_id}>
                <details>
                  <summary>
                    {email.subject || "No subject"}
                    <span className="note block">{email.from_address}, {formatMoment(email.sent_at)}</span>
                  </summary>
                  <p className="email-body">{email.body}</p>
                </details>
              </li>
            ))}
          </ul>
        </section>
        <section aria-labelledby="add">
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
