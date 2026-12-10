"use client";

import Link from "next/link";
import { type ReactNode, useState } from "react";

import { formatMoment, formatShortDay, humanize, plural } from "@/lib/format";
import type { SentEmail } from "@/lib/types";

import { Icon } from "./icons";
import { Letter } from "./letter";
import styles from "./sent.module.css";

/** `children` is the off switch, which sits above the list. */
export function SentReader({ emails, children }: { emails: SentEmail[]; children: ReactNode }) {
  const [type, setType] = useState("");
  const [openId, setOpenId] = useState<string | null>(null);
  const types = [...new Set(emails.map((email) => email.email_type))].sort();
  const shown = emails.filter((email) => !type || email.email_type === type);
  const index = Math.max(0, shown.findIndex((email) => email.email_id === openId));
  const open = shown[index];

  return (
    <div className={`panes ${styles.sent}`} data-picked={openId !== null}>
      <section aria-label="Emails" className={styles.list}>
        <div className="pane-head">
          <div>
            <h1>Sent automatically</h1>
            <p className="note">{plural(emails.length, "email")} the agent sent with no approval</p>
          </div>
          {children}
          {types.length > 1 && (
            <select aria-label="Type of email" value={type} onChange={(event) => setType(event.target.value)}>
              <option value="">All types</option>
              {types.map((one) => (
                <option key={one} value={one}>
                  {humanize(one)} ({emails.filter((email) => email.email_type === one).length})
                </option>
              ))}
            </select>
          )}
        </div>
        <ul>
          {shown.map((email) => (
            <li key={email.email_id}>
              <button
                className="pick"
                aria-current={email === open ? "true" : undefined}
                onClick={() => setOpenId(email.email_id)}
              >
                <span className="pick-top">
                  <strong className="clip">{email.policyholder_name}</strong>
                  <span className="note">{formatShortDay(email.sent_at)}</span>
                </span>
                <span className="note clip">{humanize(email.email_type)}, {email.claim_id}</span>
              </button>
            </li>
          ))}
        </ul>
      </section>

      <section aria-label="Email" className={styles.reader}>
        {open ? (
          <article className={styles.paper}>
            <header>
              <button className={`button plain ${styles.backLink}`} onClick={() => setOpenId(null)}>
                <Icon name="back" /> All emails
              </button>
              <h2>{open.subject}</h2>
              <dl>
                <div><dt>To</dt><dd>{open.policyholder_name}, {open.to_address}</dd></div>
                <div><dt>Sent</dt><dd>{formatMoment(open.sent_at)}</dd></div>
                <div><dt>Type</dt><dd>{humanize(open.email_type)}</dd></div>
                <div>
                  <dt>Claim</dt>
                  <dd>
                    <Link href={`/claims/${open.claim_id}`}>{open.claim_id}</Link>
                    {open.handler_name && `, handled by ${open.handler_name}`}
                  </dd>
                </div>
              </dl>
            </header>
            <Letter body={open.body} />
            <footer>
              <button className="button" disabled={index === 0} onClick={() => setOpenId(shown[index - 1].email_id)}>
                Newer
              </button>
              <button
                className="button"
                disabled={index === shown.length - 1}
                onClick={() => setOpenId(shown[index + 1].email_id)}
              >
                Older
              </button>
              <span className="note">{index + 1} of {shown.length}</span>
            </footer>
          </article>
        ) : (
          <div className="empty">
            <h2>No automatic emails yet</h2>
            <p>Receipts, document reminders and follow-ups appear here once the agent sends them.</p>
            <Link href="/mailbox" className="button">Write as a claimant</Link>
          </div>
        )}
      </section>
    </div>
  );
}
