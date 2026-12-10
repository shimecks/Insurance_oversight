import Link from "next/link";

import { formatDay, STATUS_LABEL } from "@/lib/format";
import type { Change, ClaimStatus } from "@/lib/types";

const VERB: [ClaimStatus, string][] = [
  ["escalated", "escalated"],
  ["stale", "went stale"],
  ["due_soon", "now due soon"],
];

function summarize(changes: Change[]): string {
  const parts = VERB.map(([status, verb]) => {
    const count = changes.filter((change) => change.status === status).length;
    return count ? `${count} ${verb}` : "";
  });
  return parts.filter(Boolean).join(", ");
}

/** What the last clock move or limit change did to the claims. */
export function Changes({ changes }: { changes: Change[] }) {
  if (changes.length === 0) return <p>No claim got worse</p>;
  return (
    <details className="changes">
      <summary>{summarize(changes)}</summary>
      <ul>
        {changes.map((change) => (
          <li key={`${change.claim_id}-${change.status}`}>
            <span className={`status ${change.status}`}>{STATUS_LABEL[change.status]}</span>
            <Link href={`/claims/${change.claim_id}`}>{change.policyholder_name}</Link>
            <span>{formatDay(change.occurred_at)}. {change.reason}</span>
          </li>
        ))}
      </ul>
    </details>
  );
}
