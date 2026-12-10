import Link from "next/link";

import { clockText, deadlineText, STATUS_LABEL, urgency, WAITING_LABEL } from "@/lib/format";
import type { ClaimCard } from "@/lib/types";

export function ClaimTile({ card, showHandler }: { card: ClaimCard; showHandler: boolean }) {
  const clock = clockText(card);
  const deadline = card.deadlines[0];
  return (
    <Link href={`/claims/${card.claim_id}`} className={`tile ${card.status}`} title={card.reasons.join(" ")}>
      <span className="tile-status">{STATUS_LABEL[card.status]}</span>
      <strong>{card.policyholder_name}</strong>
      <span className="tile-id">{card.claim_id}</span>
      {clock && (
        <>
          <span className="meter" aria-hidden="true">
            <span style={{ width: `${Math.min(urgency(card), 1) * 100}%` }} />
          </span>
          <span>{clock}</span>
        </>
      )}
      {deadline && <span>{deadlineText(deadline)}</span>}
      <span>Waiting on {WAITING_LABEL[card.waiting_on]}</span>
      {showHandler && <span>{card.handler_name ?? "No handler yet"}</span>}
    </Link>
  );
}
