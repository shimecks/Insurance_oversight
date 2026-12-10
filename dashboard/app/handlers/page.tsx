import Link from "next/link";

import { StatusIcon } from "@/components/icons";
import { getHandlers } from "@/lib/api";
import { plural, STATUS_LABEL, STATUSES } from "@/lib/format";

import styles from "./handlers.module.css";

export const metadata = { title: "Handlers | Claims oversight" };

export default async function HandlersPage() {
  const handlers = await getHandlers();
  const most = Math.max(1, ...handlers.map((handler) => handler.open_claims));
  return (
    <>
      <div className="page-head"><h1>Handlers</h1></div>
      <div className="sheet scroll-x" tabIndex={0} role="region" aria-label="Handler workload">
        <table className={styles.table}>
          <thead>
            <tr>
              <th scope="col">Handler</th>
              <th scope="col" className={styles.wide}>Open claims</th>
              {STATUSES.map((status) => (
                <th scope="col" key={status}>
                  <span className={styles.key}>
                    <span className={`${styles.swatch} ${styles[status]}`} aria-hidden="true" /> {STATUS_LABEL[status]}
                  </span>
                </th>
              ))}
              <th scope="col">Average response</th>
              <th scope="col">Unanswered emails</th>
            </tr>
          </thead>
          <tbody>
            {handlers.map((handler) => (
              <tr key={handler.user_id}>
                <th scope="row"><Link href={`/?handler=${handler.user_id}`}>{handler.name}</Link></th>
                <td className={styles.wide}>
                  <span className={styles.load}>
                    <span className={styles.bar} style={{ width: `${(handler.open_claims / most) * 100}%` }} aria-hidden="true">
                      {STATUSES.filter((status) => handler.by_status[status]).map((status) => (
                        <span
                          key={status}
                          className={styles[status]}
                          style={{ flexGrow: handler.by_status[status] }}
                          title={`${STATUS_LABEL[status]}: ${plural(handler.by_status[status], "claim")}`}
                        />
                      ))}
                    </span>
                    <b>{handler.open_claims}</b>
                  </span>
                </td>
                {STATUSES.map((status) => (
                  <td key={status}>
                    {handler.by_status[status] ? (
                      <Link
                        className={`status ${status}`}
                        href={`/?handler=${handler.user_id}&status=${status}`}
                        aria-label={`${handler.by_status[status]} ${STATUS_LABEL[status].toLowerCase()} for ${handler.name}`}
                      >
                        <StatusIcon status={status} /> {handler.by_status[status]}
                      </Link>
                    ) : (
                      <span className="count">0</span>
                    )}
                  </td>
                ))}
                <td>
                  {handler.average_response_business_days === null
                    ? "No replies yet"
                    : `${handler.average_response_business_days.toFixed(1)} days`}
                </td>
                <td>{handler.unanswered_emails}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <p className={`note ${styles.foot}`}>
        Average response is in business days, from an email that needs the handler to their next approved email or note.
        Unanswered emails are not in the average.
      </p>
    </>
  );
}
