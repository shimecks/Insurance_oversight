import Link from "next/link";

import { LiveRefresh } from "@/components/live-refresh";
import { ResetButton } from "@/components/reset-button";
import { SwarmLanes } from "@/components/swarm-lanes";
import { SwarmStart } from "@/components/swarm-start";
import styles from "@/components/swarm.module.css";
import { getPipeline, getRunReview, getSwarm } from "@/lib/api";
import { agentErrorText, formatCost, formatNumber, formatSeconds, plural } from "@/lib/format";
import type { RunSummary } from "@/lib/types";

export const metadata = { title: "Swarm | Claims oversight" };

export default async function SwarmPage() {
  const [{ model, waiting_emails: emails, waiting_claims: waiting, current, history }, { claims }, review] = await Promise.all([
    getSwarm(),
    getPipeline(),
    getRunReview(),
  ]);
  const toReview = review.filter((item) => item.pending.length > 0).length;
  const names = Object.fromEntries(claims.map((claim) => [claim.claim_id, claim.policyholder_name]));
  const title = current.running
    ? "Agents are working through the inbox"
    : waiting
      ? `${plural(waiting, "claim")} waiting for an agent`
      : emails
        ? `${plural(emails, "email")} to match to a claim`
        : "The inbox is empty";

  return (
    <div className={styles.page}>
      {current.running && <LiveRefresh />}
      <div className="page-head">
        <div>
          <h1>{title}</h1>
          <p className="note">{plural(emails, "new email")}. One agent works on each claim, urgent claims first. Model: {model}</p>
        </div>
        {!current.running && review.length > 0 && (
          <Link href="/swarm/review" className={toReview ? "button primary" : "button"}>
            {toReview ? `Review ${plural(toReview, "email")}` : "See the emails"}
          </Link>
        )}
      </div>

      <SwarmStart running={current.running} emails={emails} claims={waiting} last={current.max_concurrency} />
      {!current.running && (emails === 0 || history.length > 0) && (
        <p className={styles.reset}>
          <span>Reset the demo to run the same claims again with different settings.</span>
          <ResetButton />
        </p>
      )}

      {current.error && (
        <p role="alert" className="error">The run stopped early. {agentErrorText(current.error)}</p>
      )}
      {current.started_at ? (
        <SwarmLanes key={current.started_at} run={current} names={names} />
      ) : (
        <div className="empty sheet">
          <h2>No run yet</h2>
          <p>Start the agents to see them work side by side, with the time and cost of each claim.</p>
        </div>
      )}
      {current.unmatched_emails > 0 && (
        <p>
          {plural(current.unmatched_emails, "email")} matched no claim.{" "}
          <Link href="/approvals">Pick the claim in Approvals</Link>
        </p>
      )}

      {history.length > 0 && <History runs={history} />}
    </div>
  );
}

function History({ runs }: { runs: RunSummary[] }) {
  const longest = Math.max(...runs.map((run) => run.seconds));
  const sorted = runs.toSorted((a, b) => a.claims - b.claims || a.max_concurrency - b.max_concurrency);
  return (
    <section aria-labelledby="history" className={styles.history}>
      <h2 id="history">Finished runs</h2>
      <div className="sheet scroll-x" tabIndex={0} role="region" aria-labelledby="history">
        <table>
          <thead>
            <tr>
              <th scope="col">Agents at once</th>
              <th scope="col" className={styles.timeColumn}>Time</th>
              <th scope="col">Claims</th>
              <th scope="col">Tokens</th>
              <th scope="col">Cost</th>
              <th scope="col">Failed</th>
            </tr>
          </thead>
          <tbody>
            {sorted.map((run) => (
              <tr key={run.started_at}>
                <th scope="row">{run.max_concurrency}</th>
                <td className={styles.timeColumn}>
                  <span className={styles.time}>
                    <span style={{ width: `${(run.seconds / longest) * 70}%` }} aria-hidden="true" />
                    {formatSeconds(run.seconds)}
                  </span>
                </td>
                <td>{run.claims}</td>
                <td>{formatNumber(run.tokens)}</td>
                <td>{formatCost(run.cost_usd)}</td>
                <td className={run.failed ? "error" : undefined}>{run.failed}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <p className="note">Runs are kept until the claims API restarts. They only compare fairly when they cover the same claims.</p>
    </section>
  );
}
