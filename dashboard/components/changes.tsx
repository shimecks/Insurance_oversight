import Link from "next/link";

import { formatDay, STATUS_LABEL } from "@/lib/format";
import type { Change, ClaimStatus } from "@/lib/types";

import styles from "./changes.module.css";
import { StatusIcon } from "./icons";

const VERB: [ClaimStatus, string][] = [
  ["escalated", "escalated"],
  ["stale", "went stale"],
  ["due_soon", "now due soon"],
];

function summarize(changes: Change[]): string[] {
  return VERB.flatMap(([status, verb]) => {
    const count = changes.filter((change) => change.status === status).length;
    return count ? `${count} ${verb}` : [];
  });
}

/** What the last clock move or limit change did to the claims. `also` is anything else to mention. */
export function Changes({ changes, also }: { changes: Change[]; also?: string }) {
  if (changes.length === 0) return <p>{["No claim got worse", also].filter(Boolean).join(", ")}</p>;
  return (
    <details>
      <summary>{[...summarize(changes), also].filter(Boolean).join(", ")}</summary>
      <ul className={styles.changes}>
        {changes.map((change) => (
          <li key={`${change.claim_id}-${change.status}`}>
            <span className={`status ${change.status}`}>
              <StatusIcon status={change.status} /> {STATUS_LABEL[change.status]}
            </span>
            <Link href={`/claims/${change.claim_id}`}>{change.policyholder_name}</Link>
            <span className="note">{formatDay(change.occurred_at)}. {change.reason}</span>
          </li>
        ))}
      </ul>
    </details>
  );
}
