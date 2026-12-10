"use client";

import Link from "next/link";
import { useState } from "react";

import { formatShortDay, plural } from "@/lib/format";
import type { MailboxEntry } from "@/lib/types";

import { Icon } from "./icons";
import styles from "./mailbox.module.css";

export function MailboxList({ entries, selected }: { entries: MailboxEntry[]; selected: string | null }) {
  const [search, setSearch] = useState("");
  const words = search.trim().toLowerCase();
  const found = entries.filter((entry) =>
    [entry.name, entry.address, entry.claim_id, entry.last_subject].some((text) => text?.toLowerCase().includes(words)),
  );

  return (
    <>
      <div className="pane-head">
        <div className={styles.headRow}>
          <div>
            <h1>Demo mailbox</h1>
            <p className="note">See what the agent does.</p>
          </div>
          <Link href="/mailbox?new=1" className="button">New person</Link>
        </div>
        <div className={styles.search}>
          <Icon name="search" />
          <input
            type="search"
            aria-label="Search claimants"
            placeholder="Name, email or claim ID"
            value={search}
            onChange={(event) => setSearch(event.target.value)}
          />
        </div>
      </div>
      {found.length === 0 && (
        <p className={`note ${styles.none}`}>
          {entries.length ? "No claimant matches that." : "There are no open claims to write about."}
        </p>
      )}
      <ul>
        {found.map((entry) => (
          <li key={entry.claim_id}>
            <Link
              href={`/mailbox?claim=${entry.claim_id}`}
              scroll={false}
              className="pick"
              aria-current={entry.claim_id === selected ? "true" : undefined}
            >
              <span className="pick-top">
                <strong className="clip">{entry.name}</strong>
                {entry.last_at && <span className="note">{formatShortDay(entry.last_at)}</span>}
              </span>
              <span className="note clip">{entry.last_text ?? "No emails yet"}</span>
              <span className={styles.marks}>
                <span className="count">{entry.claim_id}</span>
                {entry.agent === "working" && <span className={styles.working}>Agent working</span>}
                {entry.agent === "failed" && <span className="error">Agent failed</span>}
                {entry.agent !== "working" && entry.drafts_waiting > 0 && (
                  <span className={styles.waiting}>
                    <Icon name="person" size={12} /> {plural(entry.drafts_waiting, "draft")} to approve
                  </span>
                )}
                {entry.agent === "idle" && entry.unread_by_agent > 0 && (
                  <span className={styles.unread}><Icon name="inbox" size={12} /> {entry.unread_by_agent} unread</span>
                )}
              </span>
            </Link>
          </li>
        ))}
      </ul>
    </>
  );
}
