import Link from "next/link";

import { deadlineText, STATUS_LABEL, WAITING_LABEL } from "@/lib/format";
import type { ClaimCard } from "@/lib/types";

import styles from "./board.module.css";
import { StatusIcon } from "./icons";
import { LimitGauge } from "./limit-gauge";

export function ClaimTile({ card, showHandler }: { card: ClaimCard; showHandler: boolean }) {
  const deadline = card.deadlines[0];
  return (
    <Link href={`/claims/${card.claim_id}`} className={`${styles.tile} ${card.status}`} title={card.reasons.join(" ")}>
      <span className={styles.state}><StatusIcon status={card.status} size={12} /> {STATUS_LABEL[card.status]}</span>
      <strong>{card.policyholder_name}</strong>
      <span>{card.claim_id}</span>
      <LimitGauge card={card} />
      {deadline && <span>{deadlineText(deadline)}</span>}
      <span>Waiting on {WAITING_LABEL[card.waiting_on]}</span>
      {showHandler && <span className={styles.handler}>{card.handler_name ?? "No handler yet"}</span>}
    </Link>
  );
}
