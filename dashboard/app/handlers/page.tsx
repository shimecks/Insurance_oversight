import Link from "next/link";

import { getHandlers } from "@/lib/api";
import { STATUS_LABEL, STATUSES } from "@/lib/format";

export const metadata = { title: "Handlers | Claims oversight" };

export default async function HandlersPage() {
  const handlers = await getHandlers();
  return (
    <>
      <div className="page-head">
        <h1>Handlers</h1>
      </div>
      <div className="table-scroll" tabIndex={0} role="region" aria-label="Handler workload">
        <table>
          <thead>
            <tr>
              <th scope="col">Handler</th>
              <th scope="col">Open claims</th>
              {STATUSES.map((status) => <th scope="col" key={status}>{STATUS_LABEL[status]}</th>)}
              <th scope="col">Average response</th>
              <th scope="col">Unanswered emails</th>
            </tr>
          </thead>
          <tbody>
            {handlers.map((handler) => (
              <tr key={handler.user_id}>
                <th scope="row"><Link href={`/?handler=${handler.user_id}`}>{handler.name}</Link></th>
                <td>{handler.open_claims}</td>
                {STATUSES.map((status) => (
                  <td key={status}>
                    {handler.by_status[status] ? (
                      <Link
                        className={`status ${status}`}
                        href={`/?handler=${handler.user_id}&status=${status}`}
                        aria-label={`${handler.by_status[status]} ${STATUS_LABEL[status].toLowerCase()} for ${handler.name}`}
                      >
                        {handler.by_status[status]}
                      </Link>
                    ) : (
                      0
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
      <p className="note">
        Average response is in business days, from an email that needs the handler to their next approved email or note.
        Unanswered emails are not in the average.
      </p>
    </>
  );
}
