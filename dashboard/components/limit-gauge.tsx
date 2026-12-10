import { clockText } from "@/lib/format";
import type { ClaimCard } from "@/lib/types";

import styles from "./limit-gauge.module.css";

const LIMIT_AT = 2 / 3; // where the limit tick sits, so there is room to show how far past it a claim is

/** Time used against the stage's limit. The tick is the limit. Nothing is drawn for stages with no clock. */
export function LimitGauge({ card, large = false }: { card: ClaimCard; large?: boolean }) {
  const { business_days_used: used, limit_business_days: limit } = card;
  if (used === null || !limit) return null;
  const share = Math.min((used / limit) * LIMIT_AT, 1);
  return (
    <span className={`${styles.gauge} ${large ? styles.large : ""}`}>
      <span className={styles.track} aria-hidden="true">
        <span className={styles.fill} style={{ width: `${share * 100}%` }} />
        <span className={styles.tick} style={{ left: `${LIMIT_AT * 100}%` }} />
      </span>
      <span>{clockText(card)}</span>
    </span>
  );
}
