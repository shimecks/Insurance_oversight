import { formatMoment } from "@/lib/format";
import type { RunEmail } from "@/lib/types";

import styles from "./approvals.module.css";
import { Letter } from "./letter";

/** One email as it was sent or received. */
export function EmailCard({ email }: { email: RunEmail }) {
  return (
    <article className={styles.incoming}>
      <header>
        <strong>{email.subject || "No subject"}</strong>
        <time dateTime={email.sent_at} className="note">{formatMoment(email.sent_at)}</time>
      </header>
      <Letter body={email.body} />
    </article>
  );
}
