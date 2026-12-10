"use client";

import { useId, useState } from "react";

import { decideDocument } from "@/app/actions";
import { formatMoment, formatPercent, humanize } from "@/lib/format";
import type { ClaimDocument } from "@/lib/types";

import styles from "./approvals.module.css";
import { Icon } from "./icons";
import { useDecision } from "./use-decision";

function show(value: unknown): string {
  if (value === null || value === undefined || value === "") return "Not found";
  if (typeof value === "boolean") return value ? "Yes" : "No";
  if (typeof value === "number") return value.toLocaleString("en-US");
  if (Array.isArray(value)) return value.map(show).join(", ");
  return typeof value === "object" ? JSON.stringify(value) : String(value);
}

type Props = { document: ClaimDocument; userId: string; next?: string };

export function DocumentReview({ document, userId, next }: Props) {
  const { decide, pending, error } = useDecision(next);
  const [rejecting, setRejecting] = useState(false);
  const [reason, setReason] = useState("");
  const id = useId();
  const name = humanize(document.type);
  // The API's reason names the fields it is about.
  const named = new Set(document.verification_reason?.match(/\w+/g));

  const answer = (verified: boolean) =>
    decide(
      () =>
        decideDocument(document.claim_id, document.document_id, {
          user_id: userId,
          verified,
          ...(verified ? {} : { reason: reason.trim() }),
        }),
      `${name} ${verified ? "verified" : "rejected"}`,
    );

  return (
    <article className={styles.card}>
      <header className={styles.cardHead}>
        <h3>{name}</h3>
        <p className="note">{document.source_file}, received {formatMoment(document.received_at)}</p>
      </header>
      {document.verification_reason && (
        <p className={styles.reason}><Icon name="alert" /> {humanize(document.verification_reason)}</p>
      )}
      <div>
        <table className={styles.fields}>
          <thead>
            <tr><th scope="col">Field</th><th scope="col">Read from the document</th><th scope="col">Confidence</th></tr>
          </thead>
          <tbody>
            {Object.entries(document.fields).map(([field, { value, confidence }]) => (
              <tr key={field} className={named.has(field) ? styles.flagged : undefined}>
                <th scope="row">{humanize(field)}</th>
                <td>{show(value)}</td>
                <td>
                  <span className={styles.confidence}>
                    <span className={styles.meter} aria-hidden="true">
                      <span style={{ width: `${confidence * 100}%` }} />
                    </span>
                    <span>{formatPercent(confidence)}</span>
                  </span>
                </td>
              </tr>
            ))}
          </tbody>
        </table>
        {document.text && (
          <details>
            <summary>Full text of the document</summary>
            <pre className={styles.text}>{document.text}</pre>
          </details>
        )}
      </div>
      <div className={styles.actions}>
        {rejecting && (
          <div className="field">
            <label htmlFor={id}>Why is it rejected? The claimant will be asked for a new copy.</label>
            <textarea
              id={id}
              rows={2}
              maxLength={1000}
              value={reason}
              onChange={(event) => setReason(event.target.value)}
              autoFocus
            />
          </div>
        )}
        <div className="row">
          {rejecting ? (
            <>
              <button className="button danger" onClick={() => answer(false)} disabled={pending || !reason.trim()}>
                {pending ? "Saving…" : "Reject document"}
              </button>
              <button className="button plain" onClick={() => setRejecting(false)} disabled={pending}>Cancel</button>
            </>
          ) : (
            <>
              <button className="button primary" onClick={() => answer(true)} disabled={pending}>
                {pending ? "Saving…" : "Verify"}
              </button>
              <button className="button danger" onClick={() => setRejecting(true)} disabled={pending}>Reject</button>
            </>
          )}
        </div>
        {error && <p role="alert" className="error">{error}</p>}
      </div>
    </article>
  );
}
