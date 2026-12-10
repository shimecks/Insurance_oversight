"use client";

import { useId, useState } from "react";

import { fileEmail } from "@/app/actions";
import { formatMoment } from "@/lib/format";
import type { InboxEmail } from "@/lib/types";

import styles from "./approvals.module.css";
import { Letter } from "./letter";
import { useDecision } from "./use-decision";

type ClaimChoice = { id: string; name: string; sameAddress: boolean };

/** An email the agent couldn't match to a claim. Filing it wakes that claim's agent. */
export function UnmatchedReview({ email, claims }: { email: InboxEmail; claims: ClaimChoice[] }) {
  const { decide, pending, error } = useDecision();
  const likely = claims.filter((claim) => claim.sameAddress);
  const others = claims.filter((claim) => !claim.sameAddress).sort((a, b) => a.name.localeCompare(b.name));
  const [claimId, setClaimId] = useState(likely.length === 1 ? likely[0].id : "");
  const id = useId();
  const options = (choices: ClaimChoice[]) =>
    choices.map((claim) => <option key={claim.id} value={claim.id}>{claim.name}, {claim.id}</option>);
  const name = claims.find((claim) => claim.id === claimId)?.name;

  return (
    <article className={styles.card}>
      <header className={styles.cardHead}>
        <h3>{email.subject || "No subject"}</h3>
        <p className="note">{email.from_address}, {formatMoment(email.sent_at)}</p>
      </header>
      <div><Letter body={email.body} /></div>
      <div className={styles.actions}>
        <div className="field">
          <label htmlFor={id}>Which claim is this about?</label>
          <select id={id} value={claimId} onChange={(event) => setClaimId(event.target.value)}>
            <option value="">Pick a claim</option>
            {likely.length > 0 && <optgroup label="Same email address">{options(likely)}</optgroup>}
            <optgroup label={likely.length ? "Other claims" : "Open claims"}>{options(others)}</optgroup>
          </select>
        </div>
        <div className="row">
          <button
            className="button primary"
            onClick={() => decide(() => fileEmail(email.email_id, claimId), `Filed under ${name}. The agent is reading it`)}
            disabled={pending || !claimId}
          >
            {pending ? "Filing…" : "File under this claim"}
          </button>
        </div>
        {error && <p role="alert" className="error">{error}</p>}
      </div>
    </article>
  );
}
